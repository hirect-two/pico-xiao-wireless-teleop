# Copy of groot-hirect/wireless_teleop/pico/main.py.
# On the Pico this file must be named main.py. It imports wifi_config.py.
# It joins Wi-Fi and sends UDP only. It does not start the robot.
# MicroPython for Raspberry Pi Pico 2 W.
# Reads every Dynamixel in one sync-read and sends each sample to the DGX over UDP.
# USB printing is throttled so it does not slow that loop. The DGX prints every sample.

import time

import network
import socket
import wifi_config
from machine import Pin
from machine import UART

BAUD_SLOW = 57600
BAUD_FAST = 1000000
BAUD_FAST_CODE = 3  # Dynamixel protocol 2.0 baud register: 3 = 1 Mbps
TX_PIN = 0
RX_PIN = 1
SCAN_MAX_ID = 32

PRESENT_POSITION_ADDR = 132
PRESENT_POSITION_LEN = 4
PING = 0x01
READ = 0x02
WRITE = 0x03
REBOOT = 0x08
SYNC_READ = 0x82
STATUS = 0x55
BROADCAST = 0xFE


def crc16(data):
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x8005) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def build_packet(servo_id, instruction, params=b""):
    body = bytes([0xFF, 0xFF, 0xFD, 0x00, servo_id & 0xFF])
    length = len(params) + 3
    body += bytes([length & 0xFF, (length >> 8) & 0xFF, instruction]) + bytes(params)
    crc = crc16(body)
    return body + bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def _i32(raw):
    value = raw[0] | (raw[1] << 8) | (raw[2] << 16) | (raw[3] << 24)
    if value & 0x80000000:
        value -= 0x100000000
    return value


def parse_statuses(buf):
    found = []
    i = 0
    n = len(buf)
    while i + 10 <= n:
        if buf[i] != 0xFF or buf[i + 1] != 0xFF or buf[i + 2] != 0xFD or buf[i + 3] != 0x00:
            i += 1
            continue
        length = buf[i + 5] | (buf[i + 6] << 8)
        if length < 3 or length > 64:
            i += 1
            continue
        total = 7 + length
        if i + total > n:
            break
        pkt = buf[i : i + total]
        got = pkt[-2] | (pkt[-1] << 8)
        if crc16(pkt[:-2]) != got:
            i += 1
            continue
        if pkt[7] == STATUS:
            found.append((pkt[4], pkt[8], pkt[9:-2]))
        i += total
    return found


def open_uart(baud):
    return UART(
        0,
        baudrate=baud,
        tx=Pin(TX_PIN),
        rx=Pin(RX_PIN),
        bits=8,
        parity=None,
        stop=1,
        timeout=2,
        rxbuf=1024,
        txbuf=128,
    )


def rx_for(uart, packet, wait_ms, ready):
    while uart.any():
        uart.read()
    uart.write(packet)
    deadline = time.ticks_add(time.ticks_ms(), wait_ms)
    buf = b""
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        waiting = uart.any()
        if waiting:
            chunk = uart.read(waiting)
            if chunk:
                buf += chunk
        elif buf and ready(buf):
            return buf
        else:
            time.sleep_us(40)
    return buf


def ping(uart, servo_id, wait_ms=8):
    packet = build_packet(servo_id, PING)

    def ready(buf, sid=servo_id):
        for found_id, err, _params in parse_statuses(buf):
            if found_id == sid and (err & 0x7F) == 0:
                return True
        return False

    buf = rx_for(uart, packet, wait_ms, ready)
    return ready(buf)


def read_position(uart, servo_id):
    params = bytes(
        [
            PRESENT_POSITION_ADDR & 0xFF,
            (PRESENT_POSITION_ADDR >> 8) & 0xFF,
            PRESENT_POSITION_LEN & 0xFF,
            0,
        ]
    )
    packet = build_packet(servo_id, READ, params)

    def ready(buf, sid=servo_id):
        for found_id, err, got in parse_statuses(buf):
            if found_id == sid and (err & 0x7F) == 0 and len(got) >= 4:
                return True
        return False

    buf = rx_for(uart, packet, 8, ready)
    for found_id, err, got in parse_statuses(buf):
        if found_id == servo_id and (err & 0x7F) == 0 and len(got) >= 4:
            return _i32(got)
    return None


def sync_read(uart, ids, baud):
    params = bytes(
        [
            PRESENT_POSITION_ADDR & 0xFF,
            (PRESENT_POSITION_ADDR >> 8) & 0xFF,
            PRESENT_POSITION_LEN & 0xFF,
            0,
        ]
    ) + bytes(ids)
    packet = build_packet(BROADCAST, SYNC_READ, params)
    need = len(ids)
    # 1 Mbps status frames are short; 57600 needs several milliseconds each.
    per_motor = 1 if baud >= 500000 else 5
    wait_ms = (6 if baud >= 500000 else 12) + need * per_motor
    while uart.any():
        uart.read()
    uart.write(packet)
    deadline = time.ticks_add(time.ticks_ms(), wait_ms)
    buf = b""
    quiet = 0
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        waiting = uart.any()
        if waiting:
            chunk = uart.read(waiting)
            if chunk:
                buf += chunk
            quiet = 0
            continue
        quiet += 100
        if quiet < 700 or not buf:
            time.sleep_us(100)
            continue
        ok = 0
        for _sid, err, got in parse_statuses(buf):
            if (err & 0x7F) == 0 and len(got) >= 4:
                ok += 1
        if ok >= need:
            break
        quiet = 0
        time.sleep_us(100)
    found = {}
    for sid, err, got in parse_statuses(buf):
        if (err & 0x7F) == 0 and len(got) >= 4:
            found[sid] = _i32(got)
    if not found:
        return None
    return [found.get(sid) for sid in ids]


def scan(uart, baud, verbose=True):
    found = []
    wait_ms = 4 if baud >= 500000 else 8
    if verbose:
        print("Scanning Dynamixel IDs 1..%s at %s baud" % (SCAN_MAX_ID, baud))
    for servo_id in range(1, SCAN_MAX_ID + 1):
        if ping(uart, servo_id, wait_ms):
            found.append(servo_id)
            if verbose:
                print("  found id %s" % servo_id)
    if verbose and not found:
        print("No motors. Check jumper A, GND, TX/RX, servo power, and baud.")
    return found


def _write8(uart, servo_id, addr, value):
    params = bytes([addr & 0xFF, (addr >> 8) & 0xFF, value & 0xFF])
    packet = build_packet(servo_id, WRITE, params)

    def ready(buf, sid=servo_id):
        for found_id, _err, _params in parse_statuses(buf):
            if found_id == sid:
                return True
        return False

    buf = rx_for(uart, packet, 25, ready)
    for found_id, err, _params in parse_statuses(buf):
        if found_id == servo_id and (err & 0x7F) == 0:
            return True
    return False


def _set_bus_baud(uart, ids, code):
    ok = 0
    for servo_id in ids:
        _write8(uart, servo_id, 64, 0)  # torque off so the EEPROM baud write is accepted
        if _write8(uart, servo_id, 8, code):
            ok += 1
        uart.write(build_packet(servo_id, REBOOT))
        time.sleep_ms(3)
    return ok


def open_bus():
    """Prefer 1 Mbps. If the motors are still at 57600, switch them and reboot."""
    uart = open_uart(BAUD_FAST)
    ids = scan(uart, BAUD_FAST, verbose=False)
    if len(ids) >= 1:
        print("Bus already 1 Mbps. Found %s motors." % len(ids))
        for servo_id in ids:
            print("  found id %s" % servo_id)
        return uart, ids, BAUD_FAST

    uart.deinit()
    uart = open_uart(BAUD_SLOW)
    ids = scan(uart, BAUD_SLOW, verbose=True)
    if not ids:
        return uart, ids, BAUD_SLOW

    print("Switching %s motors from 57600 to 1 Mbps." % len(ids))
    written = _set_bus_baud(uart, ids, BAUD_FAST_CODE)
    print("Baud writes accepted: %s/%s. Waiting for reboot." % (written, len(ids)))
    time.sleep_ms(900)
    uart.deinit()
    uart = open_uart(BAUD_FAST)
    fast_ids = scan(uart, BAUD_FAST, verbose=True)
    if len(fast_ids) >= max(1, len(ids) - 2):
        print("Bus is 1 Mbps.")
        return uart, fast_ids, BAUD_FAST

    print("1 Mbps scan found %s motors. Falling back to 57600." % len(fast_ids))
    uart.deinit()
    uart = open_uart(BAUD_SLOW)
    ids = scan(uart, BAUD_SLOW, verbose=False)
    return uart, ids, BAUD_SLOW


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("Joining Wi-Fi", wifi_config.WIFI_SSID)
        wlan.connect(wifi_config.WIFI_SSID, wifi_config.WIFI_PASSWORD)
        deadline = time.ticks_add(time.ticks_ms(), 15000)
        while not wlan.isconnected() and time.ticks_diff(deadline, time.ticks_ms()) > 0:
            time.sleep_ms(200)
    if wlan.isconnected():
        ip, _mask, gw, _dns = wlan.ifconfig()
        print("Wi-Fi", ip, "gw", gw)
        print("Sending UDP to", wifi_config.DGX_IP, wifi_config.DGX_PORT)
    else:
        print("Wi-Fi failed, status", wlan.status())
    return wlan


class UdpLink:
    def __init__(self, host, port):
        self.addr = socket.getaddrinfo(host, port)[0][-1]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, payload):
        try:
            self.sock.sendto(payload, self.addr)
            return True
        except OSError as exc:
            print("UDP send failed", exc)
            return False


def pack_sample(seq, ids, values):
    count = len(ids)
    out = bytearray(4 + count * 5)
    out[0] = 0xA5
    out[1] = seq & 0xFF
    out[2] = (seq >> 8) & 0xFF
    out[3] = count
    index = 4
    for sid, value in zip(ids, values):
        if value is None:
            value = 0
        raw = value & 0xFFFFFFFF
        out[index] = sid & 0xFF
        out[index + 1] = raw & 0xFF
        out[index + 2] = (raw >> 8) & 0xFF
        out[index + 3] = (raw >> 16) & 0xFF
        out[index + 4] = (raw >> 24) & 0xFF
        index += 5
    return out


def ensure_link(wlan, link, next_join):
    now = time.ticks_ms()
    if wlan.isconnected():
        if link is None:
            link = UdpLink(wifi_config.DGX_IP, wifi_config.DGX_PORT)
            print("Wi-Fi", wlan.ifconfig()[0], "sending to", wifi_config.DGX_IP, wifi_config.DGX_PORT)
        return link, next_join
    if link is not None:
        try:
            link.sock.close()
        except OSError:
            pass
        link = None
    if time.ticks_diff(now, next_join) >= 0:
        print("Joining Wi-Fi", wifi_config.WIFI_SSID)
        try:
            wlan.connect(wifi_config.WIFI_SSID, wifi_config.WIFI_PASSWORD)
        except OSError as exc:
            print("Wi-Fi join error", exc)
        next_join = time.ticks_add(now, 5000)
    return link, next_join


def main():
    print("Pico leader fast: one sync-read, then UDP")
    print("UART0 TX GP%s  RX GP%s" % (TX_PIN, RX_PIN))
    wlan = connect_wifi()
    uart, ids, baud = open_bus()
    link = None
    next_join = time.ticks_ms()
    use_sync = True
    sync_misses = 0
    seq = 0
    next_scan = time.ticks_ms()
    window_t = time.ticks_ms()
    window_n = 0
    while True:
        link, next_join = ensure_link(wlan, link, next_join)
        now = time.ticks_ms()
        if not ids:
            if time.ticks_diff(now, next_scan) >= 0:
                ids = scan(uart, baud, verbose=False)
                next_scan = time.ticks_add(time.ticks_ms(), 2000)
                use_sync = True
                sync_misses = 0
            time.sleep_ms(50)
            continue
        if use_sync:
            values = sync_read(uart, ids, baud)
            if values is None:
                sync_misses += 1
                values = [read_position(uart, sid) for sid in ids]
                if sync_misses >= 3:
                    use_sync = False
                    print("Sync read failed. Using per-motor reads.")
            else:
                sync_misses = 0
        else:
            values = [read_position(uart, sid) for sid in ids]
        seq = (seq + 1) & 0xFFFF
        if link is not None:
            link.send(pack_sample(seq, ids, values))
        window_n += 1
        now = time.ticks_ms()
        span = time.ticks_diff(now, window_t)
        if span >= 500:
            hz = window_n * 1000.0 / span
            head = ",".join("?" if v is None else str(v) for v in values[:4])
            print("%.1f Hz seq %s n %s sync %s q %s" % (hz, seq, len(ids), int(use_sync), head))
            window_t = now
            window_n = 0


try:
    main()
except KeyboardInterrupt:
    print("stopped")
