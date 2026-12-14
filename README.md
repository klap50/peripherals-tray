# peripherals-tray

Tiny Linux system tray indicator for wireless peripherals, with a hacker-style battery cube per device.

It shows **Keychron keyboards** (via [keychron-battery](https://github.com/dolfbarr/keychron-battery)), **Logitech HID++ mice** (via the kernel `power_supply` / `hidpp_battery` driver), and **Logitech G933/G633/G935 headsets** (via [HeadsetControl](https://github.com/Sapd/HeadsetControl)).

![tray concept](https://img.shields.io/badge/tray-K100%20M95%20H100%E2%9A%A1-2ea44f)

## What it shows

- One cube per device, colored by battery level:
  - green: 80-100%
  - yellow: 59-79%
  - orange: 39-58%
  - red: 0-38%
  - gray: no data / offline
- Charging devices use a lighter cube color and a `⚡` label.
- Tooltip with device name, link mode, signal, and a battery bar:

```text
▶ Keychron K10 HE
  LINK 2.4G   SENAL ▂▄▆█ 100%
  BAT  ██████████ 100% USO 3h 40m
▶ G502 LIGHTSPEED Wireless Gaming Mouse
  LINK 2.4G   SENAL n/a
  BAT  ██████████ 95% DESCARGA
▶ Logitech G633/G635/G733/G933/G935
  LINK OFF   SENAL n/a
  BAT  ░░░░░░░░░░ ? OFFLINE
```

## Dependencies

- Python 3 + PyGObject (`gi`)
- GTK3 + AyatanaAppIndicator3 (`gir1.2-ayatanaappindicator3-0.1` on Debian/Ubuntu/Pop!_OS)
- [`keychron-battery`](https://github.com/dolfbarr/keychron-battery) in `$PATH` for Keychron battery/link status
- [`HeadsetControl`](https://github.com/Sapd/HeadsetControl) in `$PATH` for Logitech G933/G633/G935 battery status
- Linux `hidpp` kernel driver for Logitech mice (already in the kernel; exposes `/sys/class/power_supply/hidpp_battery_*`)

## Install

```bash
# script
install -Dm755 keychron-tray.py ~/.local/bin/keychron-tray.py

# systemd user units
install -Dm644 systemd/keychron-battery.service ~/.config/systemd/user/keychron-battery.service
install -Dm644 systemd/keychron-tray.service ~/.config/systemd/user/keychron-tray.service

systemctl --user daemon-reload
systemctl --user enable --now keychron-battery.service keychron-tray.service
```

## Notes

- The Keychron battery reading is most useful over the 2.4 GHz dongle/Bluetooth; over USB it usually reports charging/static.
- Logitech mouse signal strength is not exposed by the kernel power_supply interface, so it shows `SIG n/a`.
- The headset cube goes gray when the headset is off/unreachable.
- HeadsetControl also gives basic G933 controls:

```bash
headsetcontrol -b      # battery
headsetcontrol -l 1    # lights on
headsetcontrol -l 0    # lights off
headsetcontrol -s 64   # sidetone
```

## Files

- `keychron-tray.py` — tray indicator (Ayatana/GTK)
- `systemd/keychron-battery.service` — runs `keychron-battery --daemon`
- `systemd/keychron-tray.service` — runs the tray

## License

MIT
