# Standby. Not used for data collection. The XIAO already sends the buttons.
# Pico 2 W: read the real buttons and joystick, send them over Wi-Fi UDP,
# and measure round-trip time from the PC echo.
# USB serial is only for logs and power.

import network
import socket
import struct
import time

# --- edit these ---
WIFI_SSID = "Robotics"
WIFI_PASSWORD = "HirecT@1958"
WIFI_COUNTRY = "IN"  # regulatory country, e.g. IN, US, GB
ORIN_IP = "192.168.1.237"
ORIN_PORT = 5005
SEND_HZ = 50
# GP2..GP7 tactile buttons, GP8 joystick click, all to GND.
# Joystick VRx = GP26, VRy = GP27. Power the joystick from Pico 3.3 V only.
BUTTON_PINS = (2, 3, 4, 5, 6, 7, 8)
AXIS_PINS = (26, 27)
# --- end edit ---

# magic, ver, type, seq, t_us, last_rtt_us, buttons, ax0, ax1, ax2, ax3
PACKET_FMT = "<HBBIIIHhhhh"
PACKET_SIZE = struct.calcsize(PACKET_FMT)
MAGIC = 0x5032
VERSION = 1
TYPE_CONTROL = 1
TYPE_ECHO = 2
RTT_UNKNOWN = 0xFFFFFFFF
ECHO_TIMEOUT_MS = 200
STATS_MS = 1000
AXIS_DEADZONE = 1500

_pins_ready = False
_buttons = None
_axes = None


def wifi_connect():
    wlan = network.WLAN(network.STA_IF)
    radio_up = False
    for attempt in range(3):
        try:
            wlan.active(False)
        except OSError:
            pass
        time.sleep_ms(200)
        try:
            wlan.active(True)
            radio_up = True
            break
        except OSError as exc:
            print("radio start failed", attempt + 1, exc)
            time.sleep_ms(500)
    if not radio_up:
        print("Wi-Fi radio did not start.")
        print("Unplug the Pico for 10 seconds, then plug it back in.")
        print("A Pico 2 with no metal radio shield cannot do Wi-Fi.")
        raise RuntimeError("CYW43 did not start")
    # Less latency and fewer dropped beacons than default power-save.
    try:
        pm_none = getattr(network.WLAN, "PM_NONE")
        wlan.config(pm=pm_none)
    except Exception as exc:
        print("power-save left at default:", exc)
    if WIFI_COUNTRY:
        try:
            network.country(WIFI_COUNTRY)
        except Exception as exc:
            print("country not set:", exc)
    if not wlan.isconnected():
        print("connecting to", WIFI_SSID)
        try:
            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
        except OSError as exc:
            print("radio refused the join", exc)
            print("Unplug the Pico for 10 seconds, then plug it back in.")
            raise
        deadline = time.ticks_add(time.ticks_ms(), 20000)
        while not wlan.isconnected():
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                raise RuntimeError("Wi-Fi join failed")
            time.sleep_ms(200)
    ip, mask, gw, dns = wlan.ifconfig()
    print("pico ip", ip, "gw", gw, "dns", dns)
    return wlan


def setup_inputs():
    global _pins_ready, _buttons, _axes
    if _pins_ready:
        return
    from machine import ADC, Pin

    # Active-low to GND. Internal pull-up, so open = released.
    _buttons = [Pin(pin, Pin.IN, Pin.PULL_UP) for pin in BUTTON_PINS]
    _axes = [ADC(Pin(pin)) for pin in AXIS_PINS]
    _pins_ready = True


def read_axis(adc):
    centered = adc.read_u16() - 32768
    if -AXIS_DEADZONE < centered < AXIS_DEADZONE:
        return 0
    if centered > 32767:
        return 32767
    if centered < -32768:
        return -32768
    return centered


def read_inputs():
    setup_inputs()
    buttons = 0
    for bit, pin in enumerate(_buttons):
        if pin.value() == 0:
            buttons |= 1 << bit
    axes = [read_axis(adc) for adc in _axes]
    while len(axes) < 4:
        axes.append(0)
    return buttons, tuple(axes)


def open_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    return sock


def main():
    wifi_connect()
    setup_inputs()
    sock = open_socket()
    dest = (ORIN_IP, ORIN_PORT)
    print("sending %d Hz to %s:%d" % (SEND_HZ, ORIN_IP, ORIN_PORT))
    print("inputs: buttons GP2-GP8, joystick GP26 GP27")

    period_ms = max(1, 1000 // SEND_HZ)
    next_send = time.ticks_ms()
    next_stats = time.ticks_add(next_send, STATS_MS)
    seq = 0
    last_rtt_us = RTT_UNKNOWN
    # seq -> send time in ticks_ms, for echo timeout
    inflight = {}

    sent = echoes = lost = 0
    rtt_min = rtt_max = rtt_sum = 0
    rtt_n = 0

    while True:
        now_ms = time.ticks_ms()

        if time.ticks_diff(now_ms, next_send) >= 0:
            buttons, axes = read_inputs()
            t_us = time.ticks_us() & 0xFFFFFFFF
            packet = struct.pack(
                PACKET_FMT,
                MAGIC,
                VERSION,
                TYPE_CONTROL,
                seq,
                t_us,
                last_rtt_us,
                buttons,
                axes[0],
                axes[1],
                axes[2],
                axes[3],
            )
            try:
                sock.sendto(packet, dest)
                inflight[seq] = now_ms
                sent += 1
                seq = (seq + 1) & 0xFFFFFFFF
            except OSError as exc:
                print("send failed", exc)
            next_send = time.ticks_add(next_send, period_ms)
            # If the loop stalls, don't try to burst a backlog.
            if time.ticks_diff(time.ticks_ms(), next_send) > period_ms:
                next_send = time.ticks_ms()

        while True:
            try:
                data, _addr = sock.recvfrom(64)
            except OSError:
                break
            if len(data) < PACKET_SIZE:
                continue
            magic, ver, ptype, eseq, et_us, _rtt, _btn, _a0, _a1, _a2, _a3 = struct.unpack(
                PACKET_FMT, data[:PACKET_SIZE]
            )
            if magic != MAGIC or ver != VERSION or ptype != TYPE_ECHO:
                continue
            sent_ms = inflight.pop(eseq, None)
            if sent_ms is None:
                continue
            rtt = time.ticks_diff(time.ticks_us(), et_us)
            if rtt < 0:
                continue
            last_rtt_us = rtt & 0xFFFFFFFF
            echoes += 1
            rtt_n += 1
            rtt_sum += rtt
            if rtt_n == 1 or rtt < rtt_min:
                rtt_min = rtt
            if rtt > rtt_max:
                rtt_max = rtt

        expired = [s for s, t0 in inflight.items() if time.ticks_diff(now_ms, t0) > ECHO_TIMEOUT_MS]
        for s in expired:
            del inflight[s]
            lost += 1

        if time.ticks_diff(now_ms, next_stats) >= 0:
            if rtt_n:
                mean = rtt_sum / rtt_n / 1000.0
                print(
                    "sent=%d echo=%d lost=%d rtt_ms min=%.2f mean=%.2f max=%.2f"
                    % (sent, echoes, lost, rtt_min / 1000.0, mean, rtt_max / 1000.0)
                )
            else:
                print("sent=%d echo=%d lost=%d rtt_ms none" % (sent, echoes, lost))
            sent = echoes = lost = 0
            rtt_min = rtt_max = rtt_sum = 0
            rtt_n = 0
            next_stats = time.ticks_add(now_ms, STATS_MS)


main()
