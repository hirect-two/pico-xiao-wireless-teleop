# Wireless teleop (Pico + XIAO)

Wireless links for robot recording and teleop:

- **Raspberry Pi Pico 2 W** reads an exoskeleton’s Dynamixels and sends joint samples over **Wi-Fi UDP** to a robot PC (Jetson / Orin / DGX).
- **Seeed XIAO ESP32C6** sends record-control buttons (and joystick) over **BLE** (and also Wi-Fi UDP) to the same PC.

This repo is the board firmware and desk/robot listeners. Full arm control and episode recording live in the robot repo (`groot-hirect`); use `--wireless` there to consume the Pico joint stream.

## Layout

| Path | Role |
| --- | --- |
| `record/` | Bundle to copy to the robot PC: Pico exo sender, XIAO button firmware, listeners, `wifi_leader.py`. |
| `pico_groot_teleop/` | Same Pico joint path as in `record/` (Pico-only copy). |
| `xiao/` | XIAO onboard code and a desk listener (`listen_xiao_buttons.py`). |
| `pico/` | Older Pico **buttons/joystick** Wi-Fi and BLE link tests (not Dynamixels). |
| `orin/` | Jetson receivers for those Pico button/joystick tests. |
| `firmware/` | MicroPython images for flashing boards. |
| `info.md` | Lab SSID, machine IPs, board MAC/IP table. |
| `START_HERE.md` | Step-by-step for the Pico button Wi-Fi/BLE desk test. |
| `plan.md` | Notes for wiring XIAO buttons into recording on the robot PC. |

## What runs where

```text
Exoskeleton Dynamixels --UART--> Pico 2 W --Wi-Fi UDP :8765--> robot PC (wifi_leader / direct_teleop --wireless)
Buttons / joystick ------------> XIAO C6  --BLE (XIAO-C6)----> robot PC (listen / record session keys)
                                      \--Wi-Fi UDP :5005----> optional desk listeners
```

The Pico only joins Wi-Fi and streams joints. It does not start the robot or open a teleop session.

## 1. Pico exoskeleton joints (main path)

Files (same content in both places):

- `record/pico_onboard_code.py` → copy to the Pico as `main.py`
- `record/wifi_config.py` → copy next to `main.py` on the Pico
- `record/watch_joint_stream.py` → print joints on the PC (UDP `8765`)
- `record/wifi_leader.py` → module the robot stack imports for `--wireless`

### Flash MicroPython (Pico 2 W)

Bootloader drive is named `RP2350`.

1. Use a Pico 2 W UF2 from [MicroPython RPI_PICO2_W](https://micropython.org/download/RPI_PICO2_W/) (or `firmware/` if present).
2. Copy the UF2 onto `RP2350`. The board reboots as a serial port (usually `/dev/ttyACM0`).

```bash
python3 -m pip install --user mpremote
```

### Configure and upload

Edit `wifi_config.py` before upload:

- `WIFI_SSID` / `WIFI_PASSWORD` — 2.4 GHz SSID the robot PC’s LAN uses
- `DGX_IP` — robot PC address that should receive joints
- `DGX_PORT` — `8765`

```bash
mpremote connect /dev/ttyACM0 cp record/wifi_config.py :wifi_config.py
mpremote connect /dev/ttyACM0 cp record/pico_onboard_code.py :main.py
mpremote connect /dev/ttyACM0 reset
```

UART0: **GP0 TX**, **GP1 RX**, shared GND to the Dynamixel adapter. Do not feed adapter 5 V into the Pico.

### Watch the stream (robot PC)

```bash
python3 record/watch_joint_stream.py
```

Do not run this at the same time as `direct_teleop.py --wireless` (same UDP port).

On the robot PC (groot-hirect), a dry check of leader angles without moving arms:

```bash
python direct_teleop.py --wireless --dry-run
```

## 2. XIAO record buttons

Files:

- `record/xiao_onboard_code.py` (also under `xiao/`) → board `main.py`
- `record/listen_xiao_buttons.py` (also under `xiao/`) → PC listener

BLE name: `XIAO-C6`. Packet (little-endian `<BBBBBBHH`): magic `0xA6`, then `r`, `s`, `d`, `q`, `jb`, `jx`, `jy`. Buttons are `1` while held. Notify characteristic `8c3a0012-7b2e-4d1a-9f30-6a1b2c3d4e11`. Same packet is also sent on UDP port `5005`.

Intended record edges (see `plan.md`): `r` start, `s` stop+save, `d` discard, `q` quit. `jb` is in the packet but unused for now.

### Listen on a PC

```bash
python3 record/listen_xiao_buttons.py ble    # needs bleak
python3 record/listen_xiao_buttons.py wifi   # UDP 5005
```

For recording on the robot PC, prefer **BLE only** and do not bind UDP `5005` there.

## 3. Desk test: Pico buttons / joystick (optional)

Older link quality test (not the exoskeleton):

| Side | Files |
| --- | --- |
| Pico | `pico/send_buttons_joystick_over_wifi.py`, `pico/send_buttons_joystick_over_ble.py` |
| Orin | `orin/listen_pico_buttons_wifi.py`, `orin/listen_pico_buttons_ble.py` |

Wi-Fi uses UDP `5005` to `ORIN_IP`. BLE advertises as `Pico2W`. Follow `START_HERE.md` for the full walkthrough.

Pins for that test: buttons GP2–GP7, joystick click GP8 (to GND), axes GP26/GP27, joystick power from Pico **3.3 V** only.

## Network notes

- Pico 2 W Wi-Fi is **2.4 GHz only**. The SSID must offer 2.4 GHz.
- Robot PC and Pico must be on the same LAN. If UDP never arrives, check `DGX_IP` / `ORIN_IP` and turn off router **client/AP isolation**.
- Lab host and board addresses: `info.md`. Do not commit real Wi-Fi passwords if you publish this repo; keep them in local config or device flash only.

## Related docs

- `info.md` — machines, board MACs/IPs, which zip to take to the robot PC
- `START_HERE.md` — Pico button Wi-Fi/BLE desk test steps
- `plan.md` — how XIAO buttons should drive `record_episodes_3cam.py` session keys
