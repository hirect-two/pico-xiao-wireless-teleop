# Seeed XIAO ESP32C6. This is the button remote used while recording.
# Copy this file onto the board as main.py.
# Runs on power-up. Sends r, s, d, q, raw joystick, and JB on Wi-Fi
# and Bluetooth at the same time. Every PC running xiao/listen_xiao_buttons.py receives it.
# Ctrl-C on a PC drops only that PC.

import network
import socket
import struct
import time

import bluetooth

try:
    from micropython import const
except ImportError:
    def const(value):
        return value

from machine import ADC, Pin

WIFI_SSID = "Robotics"
WIFI_PASSWORD = "HirecT@1958"
PORT = 5005
SEND_HZ = 100
DEVICE_NAME = "XIAO-C6"

# magic, r, s, d, q, jb, jx, jy
PACKET_FMT = "<BBBBBBHH"
MAGIC = 0xA6

SVC_UUID = bluetooth.UUID("8c3a0011-7b2e-4d1a-9f30-6a1b2c3d4e11")
CTRL_UUID = bluetooth.UUID("8c3a0012-7b2e-4d1a-9f30-6a1b2c3d4e11")

_IRQ_CENTRAL_CONNECT = const(1)
_IRQ_CENTRAL_DISCONNECT = const(2)
_FLAG_READ = const(0x0002)
_FLAG_NOTIFY = const(0x0010)

# flags, complete name, preferred connection interval 7.5–15 ms
ADV = (
    bytes([0x02, 0x01, 0x06])
    + bytes([len(DEVICE_NAME) + 1, 0x09])
    + DEVICE_NAME.encode()
    + bytes([0x05, 0x12, 0x06, 0x00, 0x0C, 0x00])
)

# Onboard ceramic antenna. These GPIOs are not on the header.
Pin(3, Pin.OUT, value=0)
Pin(14, Pin.OUT, value=0)

# Pressed = pin shorted to GND.
BUTTONS = (
    Pin(21, Pin.IN, Pin.PULL_UP),  # D3 R
    Pin(22, Pin.IN, Pin.PULL_UP),  # D4 S
    Pin(23, Pin.IN, Pin.PULL_UP),  # D5 D
    Pin(16, Pin.IN, Pin.PULL_UP),  # D6 Q
    Pin(17, Pin.IN, Pin.PULL_UP),  # D7 JB
)


def open_axis(gpio):
    adc = ADC(Pin(gpio))
    adc.atten(ADC.ATTN_11DB)
    return adc


JX = open_axis(0)  # D0
JY = open_axis(1)  # D1

conns = []
value_handle = None
ble = None


def advertise():
    try:
        ble.gap_advertise(30_000, ADV)
    except OSError as exc:
        print("advertise failed", exc)


def on_irq(event, data):
    if event == _IRQ_CENTRAL_CONNECT:
        conn_handle, _addr_type, _addr = data
        if conn_handle not in conns:
            conns.append(conn_handle)
        advertise()
    elif event == _IRQ_CENTRAL_DISCONNECT:
        conn_handle, _addr_type, _addr = data
        try:
            conns.remove(conn_handle)
        except ValueError:
            pass
        advertise()


def ble_start():
    global ble, value_handle
    ble = bluetooth.BLE()
    ble.active(True)
    try:
        ble.config(gap_name=DEVICE_NAME, mtu=185)
    except Exception as exc:
        print("ble config:", exc)
    ble.irq(on_irq)
    ((value_handle,),) = ble.gatts_register_services(
        ((SVC_UUID, ((CTRL_UUID, _FLAG_READ | _FLAG_NOTIFY),)),)
    )
    advertise()
    print("ble advertising", DEVICE_NAME)


def wifi_start():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    try:
        wlan.config(pm=network.WLAN.PM_NONE)
    except Exception as exc:
        print("power-save left on:", exc)
    try:
        wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    except OSError as exc:
        print("wifi connect:", exc)
    return wlan


def broadcast_of(ip, mask):
    ipb = [int(part) for part in ip.split(".")]
    mb = [int(part) for part in mask.split(".")]
    return ".".join(str(ipb[i] | (mb[i] ^ 255)) for i in range(4))


def pressed(pin):
    return 1 if pin.value() == 0 else 0


def packet():
    r, s, d, q, jb = BUTTONS
    return struct.pack(
        PACKET_FMT,
        MAGIC,
        pressed(r),
        pressed(s),
        pressed(d),
        pressed(q),
        pressed(jb),
        JX.read_u16(),
        JY.read_u16(),
    )


def notify_all(payload):
    stale = []
    for conn in conns:
        try:
            ble.gatts_notify(conn, value_handle, payload)
        except OSError:
            stale.append(conn)
    for conn in stale:
        try:
            conns.remove(conn)
        except ValueError:
            pass


def main():
    ble_start()
    wlan = wifi_start()
    sock = None
    dest = None
    shown_ip = ""
    next_send = time.ticks_ms()
    next_wifi = time.ticks_ms()
    period = max(1, 1000 // SEND_HZ)

    while True:
        now = time.ticks_ms()
        if not wlan.isconnected():
            sock = None
            if time.ticks_diff(now, next_wifi) >= 0:
                try:
                    if wlan.status() != network.STAT_CONNECTING:
                        wlan.connect(WIFI_SSID, WIFI_PASSWORD)
                except OSError as exc:
                    print("wifi retry:", exc)
                next_wifi = time.ticks_add(now, 5000)
        elif sock is None:
            ip, mask, _gw, _dns = wlan.ifconfig()
            if ip and ip != "0.0.0.0":
                dest = (broadcast_of(ip, mask), PORT)
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                if ip != shown_ip:
                    print("wifi", ip, "broadcast", dest[0])
                    shown_ip = ip
            else:
                sock = None

        if time.ticks_diff(now, next_send) >= 0:
            payload = packet()
            if sock is not None:
                try:
                    sock.sendto(payload, dest)
                except OSError as exc:
                    print("send failed", exc)
                    sock = None
            notify_all(payload)
            next_send = time.ticks_add(next_send, period)
            if time.ticks_diff(time.ticks_ms(), next_send) > period:
                next_send = time.ticks_ms()
        else:
            time.sleep_ms(1)


main()
