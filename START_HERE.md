# Do this next

The Pico is already running MicroPython. USB ID `2e8a:0005` means that. The earlier `mpremote` errors happened because the board was still in the bootloader (`2e8a:000f`), so `/dev/ttyACM0` did not exist yet.

There are two computers:

| Machine | How you can tell | What it does |
| --- | --- | --- |
| This desktop | Prompt says `anishpal-H610M-K-DDR4` | Pico is plugged in here. Edit and upload code here. |
| Jetson AGX Orin | Different machine, the robot computer | Stays on the router Wi-Fi. Runs the receiver. |

`ORIN_IP` is the Jetson’s address. An address printed on this desktop is the wrong one.

## 1. Get the Jetson address

On the **Jetson** (keyboard and monitor on the Orin, or an SSH session that is already the Orin), run:

```bash
ip -4 addr
```

A typical answer looks like this:

```text
1: lo: <LOOPBACK,UP,LOWER_UP>
    inet 127.0.0.1/8 scope host lo

2: wlP1p1s0: <BROADCAST,MULTICAST,UP,LOWER_UP>
    inet 192.168.1.42/24 brd 192.168.1.255 scope global dynamic wlP1p1s0
```

Use the Wi-Fi line. Its name starts with `wl` or `wlan`. In the example, `ORIN_IP` is `192.168.1.42`.

Rules:

- Take the number **before the slash**. `192.168.1.42/24` means the IP is `192.168.1.42`.
- Never use `127.0.0.1`. That is the `lo` line, and it is only “this machine.”
- Ignore `docker0`, `l4tbr0`, and `usb0`.
- A name starting with `en` or `eth` is a cable, not Wi-Fi. Use it only if the Orin has no `wl` / `wlan` line.

Write that IP down. You need it in the next step.

## 2. Edit the Pico Wi-Fi settings

On this desktop, open:

`/home/anishpal/Projects/Pico_bt/pico/send_buttons_joystick_over_wifi.py`

Change only these lines:

```python
WIFI_SSID = "YOUR_WIFI"
WIFI_PASSWORD = "YOUR_PASSWORD"
WIFI_COUNTRY = "IN"
ORIN_IP = "192.168.1.50"
```

- `WIFI_SSID` is the Wi-Fi name the Orin is already joined to. Same spelling, same capitals.
- `WIFI_PASSWORD` is that network’s password.
- Leave `WIFI_COUNTRY` as `IN`.
- `ORIN_IP` is the address from step 1, with quotes, and without `/24`.

The file reads the real buttons and joystick. There is no dummy mode.

Save the file.

## 3. Upload it to the Pico

The Pico stays plugged into this desktop. In a terminal on this desktop:

Run this one command, wait until it returns, then run the next. Pasting them together makes `reset` drop the USB port while `mpremote` is still closing it, which prints `device disconnected` and `OSError: [Errno 5]`. The copy still succeeds when the `cp` line appears.

```bash
cd /home/anishpal/Projects/Pico_bt
mpremote connect /dev/ttyACM0 cp pico/send_buttons_joystick_over_wifi.py :main.py
```

Wait two seconds. `main.py` is now on the Pico. You do not copy it again before opening the log.

Open the log with this command alone. The terminal is supposed to stay inside that session. The line `Use Ctrl-] or Ctrl-x to exit` means “press that later, when you want to leave.” Do not press it yet.

```bash
mpremote connect /dev/ttyACM0
```

You want:

```text
connecting to <your ssid>
pico ip 192.168.x.x
inputs: buttons GP2-GP8, joystick GP26 GP27
sending 50 Hz to <ORIN_IP>:5005
```

`Ctrl-]` closes that view and leaves the program running. If you only see `>>>`, press `Ctrl-D` so `main.py` starts.

`sent=50 echo=0` at this moment is normal if the Jetson receiver is not running yet.

## 4. Start the receiver on the Jetson

Copy the receiver from this desktop to the Jetson. Replace `ORIN_USER` and `ORIN_IP`:

```bash
scp -r /home/anishpal/Projects/Pico_bt/orin ORIN_USER@ORIN_IP:~/pico-link
```

Then on the Jetson:

```bash
cd ~/pico-link
python3 listen_pico_buttons_wifi.py --log wifi.csv
```

It should print `wifi listening on 0.0.0.0:5005`, then once a second a line with `pps`, `loss`, `rtt_ms`, `buttons`, and `axes`.

Healthy traffic looks like `pps` near `50` and `loss` near `0.00%`. Press a button or move the joystick and `buttons` / `axes` should change.

If the Orin says `pps=0.0` and the Pico says `echo=0`:

- `ORIN_IP` in `send_buttons_joystick_over_wifi.py` does not match step 1. Fix it, then repeat step 3.
- Or the router has client isolation turned on. Turn that off in the router admin page so two Wi-Fi devices can talk to each other.

## 5. Bluetooth LE, after Wi-Fi works

On the Jetson, stop the receiver with `Ctrl-C`. Leave the Orin joined to the router.

On this desktop:

```bash
cd /home/anishpal/Projects/Pico_bt
mpremote connect /dev/ttyACM0 cp pico/send_buttons_joystick_over_ble.py :main.py
mpremote connect /dev/ttyACM0 reset
mpremote connect /dev/ttyACM0
```

You want `ble advertising as Pico2W`. `Ctrl-]` to detach.

On the Jetson, in `~/pico-link`:

```bash
sudo rfkill unblock bluetooth
sudo systemctl enable --now bluetooth
python3 -m pip install --user -r requirements.txt
python3 listen_pico_buttons_ble.py --log ble.csv
```

Same style of summary line as Wi-Fi. Copy `pico/send_buttons_joystick_over_wifi.py` again, the same way as step 3, when you want Wi-Fi back.

## If the Pico drive named RP2350 comes back

That means it was put in the bootloader again (BOOTSEL held while plugging in). MicroPython is gone until the firmware file is copied back:

```bash
cp /home/anishpal/Projects/Pico_bt/firmware/RPI_PICO2_W-latest.uf2 /media/anishpal/RP2350/
```

The drive disappears on its own when the copy finishes. Then `/dev/ttyACM0` returns.
