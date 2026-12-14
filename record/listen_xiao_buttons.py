#!/usr/bin/env python3
"""Receive XIAO ESP32C6 controls on any PC.

    python3 listen_xiao_buttons.py wifi
    python3 listen_xiao_buttons.py ble

Each PC that runs this gets the same stream. Ctrl-C stops only this PC.
Wi-Fi uses the standard library. Bluetooth needs bleak.
"""

import argparse
import asyncio
import socket
import struct
import sys

PORT = 5005
DEVICE_NAME = "XIAO-C6"
CTRL_UUID = "8c3a0012-7b2e-4d1a-9f30-6a1b2c3d4e11"
PACKET_FMT = "<BBBBBBHH"
PACKET_SIZE = struct.calcsize(PACKET_FMT)
MAGIC = 0xA6


def line_from(data):
    if len(data) < PACKET_SIZE:
        return ""
    magic, r, s, d, q, jb, jx, jy = struct.unpack(PACKET_FMT, data[:PACKET_SIZE])
    if magic != MAGIC:
        return ""
    return "r=%d s=%d d=%d q=%d jx=%d jy=%d jb=%d" % (r, s, d, q, jx, jy, jb)


def show(text):
    sys.stdout.write("\r" + text + "   ")
    sys.stdout.flush()


def wifi_loop():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    except OSError:
        pass
    sock.bind(("", PORT))
    print("wifi listening on 0.0.0.0:%d" % PORT, flush=True)
    try:
        while True:
            data, _addr = sock.recvfrom(64)
            text = line_from(data)
            if text:
                show(text)
    finally:
        sock.close()


async def ble_loop():
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError:
        print("Bluetooth needs bleak on this PC:", file=sys.stderr)
        print("  python3 -m venv .venv && .venv/bin/pip install bleak", file=sys.stderr)
        print("  .venv/bin/python listen_xiao_buttons.py ble", file=sys.stderr)
        sys.exit(1)

    print("scanning for %s" % DEVICE_NAME, flush=True)

    def match(_device, adv):
        return adv is not None and adv.local_name == DEVICE_NAME

    device = await BleakScanner.find_device_by_filter(match, timeout=30.0)
    if device is None:
        print("%s not found" % DEVICE_NAME, flush=True)
        return

    latest = {"text": ""}
    changed = asyncio.Event()

    def on_notify(_sender, data):
        text = line_from(data)
        if text:
            latest["text"] = text
            changed.set()

    print("connecting to %s" % device.address, flush=True)
    async with BleakClient(device, timeout=20.0) as client:
        print("connected", flush=True)
        await client.start_notify(CTRL_UUID, on_notify)
        while client.is_connected:
            try:
                await asyncio.wait_for(changed.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            changed.clear()
            show(latest["text"])


def main():
    parser = argparse.ArgumentParser(description="Receive XIAO-C6 controls")
    parser.add_argument("mode", choices=("wifi", "ble"))
    args = parser.parse_args()
    try:
        if args.mode == "wifi":
            wifi_loop()
        else:
            asyncio.run(ble_loop())
    except KeyboardInterrupt:
        pass
    print("\nstopped", flush=True)


if __name__ == "__main__":
    main()
