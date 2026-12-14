# Standby. Not used for data collection. The XIAO already sends the buttons.
# Pico 2 W over Bluetooth LE. Advertises as "Pico2W", notifies real button
# and joystick packets at 50 Hz, and measures round-trip time from the PC write.
# Does not join Wi-Fi. Run this or the Wi-Fi sender, not both.

import struct
import time

import bluetooth

try:
    from micropython import const
except ImportError:
    def const(value):
        return value

SEND_HZ = 50
# GP2..GP7 tactile buttons, GP8 joystick click, all to GND.
# Joystick VRx = GP26, VRy = GP27. Power the joystick from Pico 3.3 V only.
BUTTON_PINS = (2, 3, 4, 5, 6, 7)
JOY_BUTTON_PIN = 8

DEVICE_NAME = "Pico2W"
SVC_UUID = bluetooth.UUID("8c3a0001-7b2e-4d1a-9f30-6a1b2c3d4e01")
CTRL_UUID = bluetooth.UUID("8c3a0002-7b2e-4d1a-9f30-6a1b2c3d4e01")
ECHO_UUID = bluetooth.UUID("8c3a0003-7b2e-4d1a-9f30-6a1b2c3d4e01")

# magic, ver, type, seq, t_us, last_rtt_us, buttons, ax0, ax1
PACKET_FMT = "<HBBIIIHhh"
PACKET_SIZE = struct.calcsize(PACKET_FMT)
MAGIC = 0x5032
VERSION = 1
TYPE_CONTROL = 1
TYPE_ECHO = 2
RTT_UNKNOWN = 0xFFFFFFFF
ECHO_TIMEOUT_MS = 500
STATS_MS = 1000
AXIS_DEADZONE = 1500

_IRQ_CENTRAL_CONNECT = const(1)
_IRQ_CENTRAL_DISCONNECT = const(2)
_IRQ_GATTS_WRITE = const(3)
_IRQ_MTU_EXCHANGED = const(21)

# Advertising: flags, complete name, preferred connection interval.
# Interval units are 1.25 ms. 6 = 7.5 ms, 16 = 20 ms.
ADV = (
    bytes([0x02, 0x01, 0x06])
    + bytes([len(DEVICE_NAME) + 1, 0x09])
    + DEVICE_NAME.encode()
    + bytes([0x05, 0x12, 0x06, 0x00, 0x10, 0x00])
)

conn_handle = None
connected = 0
notify_en = 0
mtu = 23
echo_ready = 0
need_adv = 0
warned_mtu = 0
echo_buf = bytearray(PACKET_SIZE)

_pins_ready = False
_buttons = None
_axes_adc = None


def setup_inputs():
    global _pins_ready, _buttons, _axes_adc
    if _pins_ready:
        return
    from machine import ADC, Pin

    _buttons = [Pin(pin, Pin.IN, Pin.PULL_UP) for pin in BUTTON_PINS]
    _buttons.append(Pin(JOY_BUTTON_PIN, Pin.IN, Pin.PULL_UP))
    _axes_adc = [ADC(Pin(26)), ADC(Pin(27))]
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
    axes = [read_axis(adc) for adc in _axes_adc]
    return buttons, (axes[0], axes[1])


def advertise(ble):
    ble.gap_advertise(100_000, ADV)


def on_irq(event, data):
    global conn_handle, connected, notify_en, mtu, echo_ready, need_adv, warned_mtu
    if event == _IRQ_CENTRAL_CONNECT:
        conn_handle, _, _ = data
        connected = 1
        notify_en = 0
    elif event == _IRQ_CENTRAL_DISCONNECT:
        connected = 0
        notify_en = 0
        conn_handle = None
        mtu = 23
        need_adv = 1
        warned_mtu = 0
    elif event == _IRQ_MTU_EXCHANGED:
        _conn, new_mtu = data
        mtu = new_mtu
    elif event == _IRQ_GATTS_WRITE:
        _conn, value_handle = data
        if value_handle == echo_handle:
            value = ble.gatts_read(value_handle)
            if len(value) >= PACKET_SIZE:
                echo_buf[:] = value[:PACKET_SIZE]
                echo_ready = 1
        else:
            raw = ble.gatts_read(value_handle)
            notify_en = 1 if raw and (raw[0] & 1) else 0


ble = bluetooth.BLE()
ble.active(True)
ble.config(gap_name=DEVICE_NAME)
try:
    ble.config(mtu=185)
except Exception as exc:
    print("mtu config skipped:", exc)
((ctrl_handle, echo_handle),) = ble.gatts_register_services(
    (
        (
            SVC_UUID,
            (
                (CTRL_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_NOTIFY),
                (ECHO_UUID, bluetooth.FLAG_WRITE | bluetooth.FLAG_WRITE_NO_RESPONSE),
            ),
        ),
    )
)
ble.gatts_set_buffer(ctrl_handle, 64)
ble.gatts_set_buffer(echo_handle, 64)
ble.irq(on_irq)
advertise(ble)
print("ble advertising as", DEVICE_NAME)
print("inputs: buttons GP2-GP8, joystick GP26 GP27")


def main():
    global echo_ready, need_adv, warned_mtu
    period_ms = max(1, 1000 // SEND_HZ)
    next_send = time.ticks_ms()
    next_stats = time.ticks_add(next_send, STATS_MS)
    seq = 0
    last_rtt_us = RTT_UNKNOWN
    inflight = {}
    sent = echoes = lost = skipped = 0
    rtt_min = rtt_max = rtt_sum = 0
    rtt_n = 0

    while True:
        now_ms = time.ticks_ms()
        if need_adv:
            need_adv = 0
            advertise(ble)

        if echo_ready:
            echo_ready = 0
            magic, ver, ptype, eseq, et_us, _rtt, _btn, _a0, _a1 = struct.unpack(
                PACKET_FMT, echo_buf
            )
            if magic == MAGIC and ver == VERSION and ptype == TYPE_ECHO and eseq in inflight:
                del inflight[eseq]
                rtt = time.ticks_diff(time.ticks_us(), et_us)
                if rtt >= 0:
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

        if not connected:
            if time.ticks_diff(now_ms, next_stats) >= 0:
                print("waiting for Orin  connected=0")
                next_stats = time.ticks_add(now_ms, STATS_MS)
            time.sleep_ms(20)
            continue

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
            )
            try:
                ble.gatts_notify(conn_handle, ctrl_handle, packet)
                inflight[seq] = now_ms
                sent += 1
                seq = (seq + 1) & 0xFFFFFFFF
            except OSError:
                skipped += 1
            next_send = time.ticks_add(next_send, period_ms)
            if time.ticks_diff(time.ticks_ms(), next_send) > period_ms:
                next_send = time.ticks_ms()

        if time.ticks_diff(now_ms, next_stats) >= 0:
            if rtt_n:
                mean = rtt_sum / rtt_n / 1000.0
                print(
                    "sent=%d echo=%d lost=%d skip=%d rtt_ms min=%.2f mean=%.2f max=%.2f"
                    % (sent, echoes, lost, skipped, rtt_min / 1000.0, mean, rtt_max / 1000.0)
                )
            else:
                print("sent=%d echo=%d lost=%d skip=%d rtt_ms none" % (sent, echoes, lost, skipped))
            sent = echoes = lost = skipped = 0
            rtt_min = rtt_max = rtt_sum = 0
            rtt_n = 0
            next_stats = time.ticks_add(now_ms, STATS_MS)


main()
