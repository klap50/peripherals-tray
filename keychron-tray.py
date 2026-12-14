#!/usr/bin/env python3
"""Indicador de periféricos: Keychron + Logitech mouse + Logitech headset.

Dibuja cubos en la barra superior (uno por equipo), coloreados según
la batería, y muestra batería, modo de conexión e intensidad de señal.
Estilo hacker, porque sí.
"""
import gi
import glob
import json
import os
import re
import struct
import subprocess
import zlib

gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Gtk", "3.0")

from gi.repository import AyatanaAppIndicator3 as ai
from gi.repository import Gtk, GLib

POLL = 30
SIZE = 48
CUBE = 16
CUBE_GAP = 3
CUBE_RADIUS = 4

ICON_ROOT = os.path.expanduser("~/.local/share/icons/keychron-tray")
INDEX_THEME = os.path.join(ICON_ROOT, "index.theme")
ICON_SUBDIR = os.path.join(ICON_ROOT, f"{SIZE}x{SIZE}", "status")

COLORES = {
    "green": (76, 175, 80),
    "yellow": (241, 196, 15),
    "orange": (230, 126, 34),
    "red": (231, 76, 60),
    "gray": (140, 140, 140),
    # Versiones más claras para estado "cargando".
    "green-charging": (150, 230, 150),
    "yellow-charging": (255, 236, 120),
    "orange-charging": (255, 180, 110),
    "red-charging": (255, 140, 140),
    "gray-charging": (185, 185, 185),
}

GLIFOS = re.compile(
    "[\ue000-\uf8ff\U000f0000-\U000ffffd\ufe0e\ufe0f\u200d\ufe0f]"
)

ESTADOS = {
    "full": "LLENA",
    "charging": "CARGANDO",
    "discharging": "DESCARGA",
}


def limpiar(texto):
    """Saca glifos decorativos y espacios repetidos."""
    if not texto:
        return ""
    texto = GLIFOS.sub("", str(texto))
    return re.sub(r"\s+", " ", texto).strip()


def color_for(b, cargando=False):
    if b is None:
        base = "gray"
    elif b >= 80:
        base = "green"
    elif b >= 59:
        base = "yellow"
    elif b >= 39:
        base = "orange"
    else:
        base = "red"
    if cargando:
        return f"{base}-charging"
    return base


def barra(pct, ancho=10):
    """Barra de batería tipo hacker."""
    if pct is None:
        return "\u2591" * ancho
    llenos = max(0, min(ancho, round(pct * ancho / 100)))
    return "\u2588" * llenos + "\u2591" * (ancho - llenos)


def signal_pct(senal):
    """Devuelve 0-100 desde '100%', '-52 dBm' o None si es cable."""
    senal = limpiar(senal)
    if not senal:
        return None
    bajo = senal.lower()
    if "wired" in bajo or "usb" in bajo:
        return None
    m = re.search(r"(-?\d+)\s*%", senal)
    if m:
        return max(0, min(100, int(m.group(1))))
    m = re.search(r"(-?\d+)\s*dbm", bajo)
    if m:
        dbm = int(m.group(1))
        if dbm >= -50:
            return 100
        if dbm >= -60:
            return 75
        if dbm >= -70:
            return 50
        return 25
    return None


def signal_bars(pct):
    """Cuatro barras de intensidad."""
    if pct is None:
        return "n/a"
    llenas = max(1, min(4, round(pct / 25)))
    return "\u2582\u2584\u2586\u2588"[:llenas] + "\u2581" * (4 - llenas)


def leer_keychron():
    """Lee el teclado vía keychron-battery (dongle 2.4G, BT o USB)."""
    try:
        out = subprocess.run(
            ["keychron-battery", "--json"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        devs = json.loads(out)
        if not devs:
            return None
        kb = next((d for d in devs if d.get("kind") == "keyboard"), devs[0])
        bateria = kb.get("battery")
        if not isinstance(bateria, int):
            bateria = None
        return {
            "id": "K",
            "nombre": limpiar(kb.get("name")) or "Keychron",
            "bateria": bateria,
            "cargando": bool(kb.get("charging", False)),
            "senal": kb.get("signal"),
            "modo": limpiar(kb.get("type")) or "?",
            "desde": limpiar(kb.get("since_charge")),
            "estimado": bool(kb.get("estimated", False)),
            "estado": "Charging" if kb.get("charging") else "Discharging",
        }
    except Exception:
        return None


def leer_logitech_mouse():
    """Lee el mouse por /sys/class/power_supply (driver hidpp del kernel)."""
    candidatos = []
    for ruta in glob.glob("/sys/class/power_supply/hidpp_battery_*"):
        try:
            with open(os.path.join(ruta, "capacity")) as f:
                bateria = int(f.read().strip())
        except (OSError, ValueError):
            continue
        nombre = ""
        try:
            with open(os.path.join(ruta, "model_name")) as f:
                nombre = f.read().strip()
        except OSError:
            pass
        estado = ""
        try:
            with open(os.path.join(ruta, "status")) as f:
                estado = f.read().strip()
        except OSError:
            pass
        candidatos.append({
            "id": "M",
            "nombre": limpiar(nombre) or "Logitech Mouse",
            "bateria": max(0, min(100, bateria)),
            "cargando": estado.lower() == "charging",
            "estado": estado or "?",
            "senal": None,
            "modo": "2.4G",
            "desde": "",
            "estimado": False,
        })
    if not candidatos:
        return None
    return next(
        (c for c in candidatos if "logitech" in c["nombre"].lower()),
        candidatos[0],
    )


def leer_logitech_headset():
    """Lee el G933 (u otros Logitech compatibles) vía headsetcontrol."""
    try:
        proc = subprocess.run(
            ["headsetcontrol", "--output", "json"],
            capture_output=True, text=True, timeout=8,
        )
        data = json.loads(proc.stdout or "{}")
    except Exception:
        return None

    dispositivos = data.get("devices") or []
    # Preferimos el G933/G633 family si hay varios.
    elegido = None
    for d in dispositivos:
        pid = str(d.get("product", "")).lower()
        nombre = str(d.get("device", ""))
        if "0a5b" in pid or "g933" in nombre.lower() or "g633" in nombre.lower():
            elegido = d
            break
    if elegido is None and dispositivos:
        elegido = dispositivos[0]
    if elegido is None:
        return None

    nombre = str(elegido.get("device") or "Logitech Headset")
    battery = elegido.get("battery") or {}
    status = str(battery.get("status") or "")
    level = battery.get("level")
    disponible = status == "BATTERY_AVAILABLE" and isinstance(level, int)
    cargando = status == "BATTERY_CHARGING"
    return {
        "id": "H",
        "nombre": limpiar(nombre) or "Logitech Headset",
        "bateria": max(0, min(100, int(level))) if disponible or (cargando and isinstance(level, int)) else None,
        "cargando": cargando,
        "estado": "OFFLINE" if not (disponible or cargando) else status.replace("BATTERY_", ""),
        "senal": None,
        "modo": "2.4G" if (disponible or cargando) else "OFF",
        "desde": "",
        "estimado": False,
    }


def leer_dispositivos():
    dispositivos = []
    for lector in (leer_keychron, leer_logitech_mouse, leer_logitech_headset):
        d = lector()
        if d:
            dispositivos.append(d)
    return dispositivos


def png_chunk(tag, data):
    return (
        struct.pack(">I", len(data)) + tag + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def png_bytes(w, h, pixels):
    raw = b""
    for y in range(h):
        raw += b"\x00" + bytes(pixels[y * w * 4:(y + 1) * w * 4])
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + png_chunk(b"IDAT", zlib.compress(raw, 9))
        + png_chunk(b"IEND", b"")
    )


def clamp(v):
    return max(0, min(255, v))


def render_cubo(w, h, radius, color):
    r, g, b = color
    px = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            dx = max(radius - x, 0, x - (w - 1 - radius))
            dy = max(radius - y, 0, y - (h - 1 - radius))
            inside = (dx * dx + dy * dy) <= radius * radius

            br, bg, bb = r, g, b
            if y < h // 2:
                br = clamp(int(r * 1.12)); bg = clamp(int(g * 1.12)); bb = clamp(int(b * 1.12))
            else:
                br = clamp(int(r * 0.82)); bg = clamp(int(g * 0.82)); bb = clamp(int(b * 0.82))
            near_edge = x == 0 or y == 0 or x == w - 1 or y == h - 1
            if near_edge:
                br = clamp(int(br * 0.65)); bg = clamp(int(bg * 0.65)); bb = clamp(int(bb * 0.65))

            i = (y * w + x) * 4
            if inside:
                px[i:i + 4] = bytes((br, bg, bb, 255))
            else:
                px[i + 3] = 0
    return px


def render_cubos(w, h, colores_rgb):
    """Renderiza 1..N cubos alineados."""
    if not colores_rgb:
        colores_rgb = [COLORES["gray"]]
    n = len(colores_rgb)
    total = n * CUBE + (n - 1) * CUBE_GAP
    px = bytearray(w * h * 4)
    y0 = (h - CUBE) // 2
    x0 = (w - total) // 2
    for idx, color in enumerate(colores_rgb):
        ox = x0 + idx * (CUBE + CUBE_GAP)
        cubo = render_cubo(CUBE, CUBE, CUBE_RADIUS, color)
        for y in range(CUBE):
            for x in range(CUBE):
                si = (y * CUBE + x) * 4
                if cubo[si + 3] == 0:
                    continue
                di = ((y0 + y) * w + ox + x) * 4
                px[di:di + 4] = cubo[si:si + 4]
    return px


def generar_iconos():
    os.makedirs(ICON_SUBDIR, exist_ok=True)
    if not os.path.exists(INDEX_THEME):
        with open(INDEX_THEME, "w") as f:
            f.write(f"[Icon Theme]\nName=Keychron Tray\nDirectories={SIZE}x{SIZE}/status\n"
                    f"\n[{SIZE}x{SIZE}/status]\nSize={SIZE}\nType=Fixed\n")
    for name, color in COLORES.items():
        path = os.path.join(ICON_SUBDIR, f"keychron-{name}.png")
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            with open(path, "wb") as f:
                f.write(png_bytes(SIZE, SIZE, render_cubo(SIZE, SIZE, 10, color)))
    return ICON_ROOT


def icono_combinado(colores):
    """Genera y devuelve el nombre de un icono de N cubos."""
    if not colores:
        return "keychron-gray"
    if len(colores) == 1:
        return f"keychron-{colores[0]}"
    nombre = "duo-" + "_".join(colores)
    path = os.path.join(ICON_SUBDIR, f"{nombre}.png")
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        rgb = [COLORES[c] for c in colores]
        with open(path, "wb") as f:
            f.write(png_bytes(SIZE, SIZE, render_cubos(SIZE, SIZE, rgb)))
    return nombre


def etiqueta(dispositivos):
    if not dispositivos:
        return "?"
    partes = []
    for d in dispositivos:
        pref = d.get("id", "?")
        bat = d.get("bateria")
        txt = "?" if bat is None else str(bat)
        partes.append(f"{pref}{txt}" + ("\u26a1" if d.get("cargando") else ""))
    return " ".join(partes)


def tooltip(dispositivos):
    if not dispositivos:
        return "\u25b6 Sin periféricos detectados"
    lineas = []
    for d in dispositivos:
        sig = signal_pct(d.get("senal"))
        if limpiar(d.get("modo")).lower() in ("usb", "wired"):
            sig_txt = "WIRED"
        elif sig is None:
            sig_txt = "n/a"
        else:
            sig_txt = f"{signal_bars(sig)} {sig}%"
        if d.get("cargando"):
            estado = "\u26a1 CARGANDO"
        else:
            desde = d.get("desde")
            estado = f"USO {desde}" if desde else ESTADOS.get(
                str(d.get("estado", "")).lower(), str(d.get("estado", ""))
            )
        bat = d.get("bateria")
        bat_txt = "?" if bat is None else f"{bat}%"
        lineas += [
            f"\u25b6 {d['nombre']}",
            f"  LINK {d.get('modo', '?')}   SENAL {sig_txt}",
            f"  BAT  {barra(bat)} {bat_txt} {estado}".rstrip(),
        ]
    return "\n".join(lineas)


def linea_menu(d):
    if not d:
        return "sin datos"
    pct = "?" if d.get("bateria") is None else f"{d['bateria']}%"
    extra = "\u26a1" if d.get("cargando") else ""
    sig = signal_pct(d.get("senal"))
    senal = f"SIG {sig}%" if sig is not None else "SIG n/a"
    return f"{d['nombre']} \u00b7 {pct}{extra} \u00b7 {d.get('modo', '?')} \u00b7 {senal}"


def update(ind, menu_items, menu):
    dispositivos = leer_dispositivos()
    colores = [color_for(d.get("bateria"), d.get("cargando")) for d in dispositivos]
    icon = icono_combinado(colores)
    ind.set_icon_full(icon, "Bateria de periféricos")
    ind.set_label(etiqueta(dispositivos), "")
    ind.set_title(tooltip(dispositivos))

    # Reconstruir menú si cambió la cantidad de dispositivos.
    if len(menu_items) != len(dispositivos):
        for child in menu.get_children():
            menu.remove(child)
        menu_items.clear()
        for d in dispositivos:
            item = Gtk.MenuItem(label=linea_menu(d))
            item.set_sensitive(False)
            menu.append(item)
            menu_items.append(item)
        if not dispositivos:
            item = Gtk.MenuItem(label="Sin periféricos detectados")
            item.set_sensitive(False)
            menu.append(item)
            menu_items.append(item)
        menu.append(Gtk.SeparatorMenuItem())
        refresh = Gtk.MenuItem(label="Refrescar ahora")
        refresh.connect("activate", lambda w: update(ind, menu_items, menu))
        menu.append(refresh)
        quit_item = Gtk.MenuItem(label="Salir")
        quit_item.connect("activate", lambda w: Gtk.main_quit())
        menu.append(quit_item)
        menu.show_all()
    else:
        for item, d in zip(menu_items, dispositivos):
            item.set_label(linea_menu(d))
    return True


def main():
    generar_iconos()

    ind = ai.Indicator.new(
        "peripherals-tray", "keychron-green", ai.IndicatorCategory.HARDWARE
    )
    ind.set_icon_theme_path(ICON_ROOT)
    ind.set_status(ai.IndicatorStatus.ACTIVE)

    menu = Gtk.Menu()
    menu_items = []
    ind.set_menu(menu)

    update(ind, menu_items, menu)
    GLib.timeout_add_seconds(POLL, update, ind, menu_items, menu)
    Gtk.main()


if __name__ == "__main__":
    import sys
    if "--once" in sys.argv:
        dispositivos = leer_dispositivos()
        print(json.dumps(dispositivos, ensure_ascii=False, indent=2))
        print(etiqueta(dispositivos))
        print(tooltip(dispositivos))
    else:
        main()
