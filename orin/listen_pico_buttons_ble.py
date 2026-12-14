#!/usr/bin/env python3
"""Bluetooth LE central for the Pico 2 W.

The Orin's Wi-Fi client connection to the router is left alone. This uses
the Orin's Bluetooth radio only. The Pico notifies a 26-byte control packet;
this program writes the echo back so the Pico can measure round-trip time.
"""

import argparse
import asyncio
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import struct

from linkstats import LinkStats

# magic, ver, type, seq, t_us, last_rtt_us, buttons, ax0, ax1
BLE_FMT = "<HBBIIIHhh"
BLE_SIZE = struct.calcsize(BLE_FMT)
# Bit 0 = GP2 ... bit 5 = GP7, bit 6 = joystick click GP8.
BUTTON_NAMES = ("B1", "B2", "B3", "B4", "B5", "B6", "JOY")
MAGIC = 0x5032
VERSION = 1
TYPE_CONTROL = 1
TYPE_ECHO = 2

DEVICE_NAME = "Pico2W"
CTRL_UUID = "8c3a0002-7b2e-4d1a-9f30-6a1b2c3d4e01"
ECHO_UUID = "8c3a0003-7b2e-4d1a-9f30-6a1b2c3d4e01"


def button_line(mask, ax0, ax1):
    parts = []
    for bit, name in enumerate(BUTTON_NAMES):
        state = "PRESSED" if mask & (1 << bit) else "released"
        parts.append("%s %s" % (name, state))
    return "  ".join(parts) + "  ax=%d,%d" % (ax0, ax1)


def open_log(path):
    if not path:
        return None, None
    log_file = open(path, "w", newline="")
    writer = csv.writer(log_file)
    writer.writerow(
        ["host_time", "seq", "gap", "rtt_us", "buttons", "ax0", "ax1", "ax2", "ax3", "iat_us"]
    )
    return log_file, writer


async def run_link(device, stats, writer, stats_sec):
    from bleak import BleakClient

    queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def on_notify(_sender, data):
        loop.call_soon_threadsafe(queue.put_nowait, (time.monotonic(), bytes(data)))

    print("connecting to %s" % device.address, flush=True)
    async with BleakClient(device, timeout=20) as client:
        backend = getattr(client, "_backend", None)
        acquire = getattr(backend, "_acquire_mtu", None)
        if acquire is not None:
            try:
                await acquire()
            except Exception as exc:
                print("mtu request skipped: %s" % exc, flush=True)
        print("connected mtu=%s" % client.mtu_size, flush=True)
        await client.start_notify(CTRL_UUID, on_notify)
        last_buttons = None
        last_live = 0.0
        while client.is_connected:
            try:
                arrived, data = await asyncio.wait_for(queue.get(), timeout=0.2)
            except asyncio.TimeoutError:
                arrived, data = None, None
            now = arrived if arrived is not None else time.monotonic()
            if data is not None and len(data) >= BLE_SIZE:
                magic, ver, ptype, seq, t_us, last_rtt, buttons, a0, a1 = struct.unpack(
                    BLE_FMT, data[:BLE_SIZE]
                )
                if magic == MAGIC and ver == VERSION and ptype == TYPE_CONTROL:
                    echo = struct.pack(
                        BLE_FMT,
                        MAGIC,
                        VERSION,
                        TYPE_ECHO,
                        seq,
                        t_us,
                        last_rtt,
                        buttons,
                        a0,
                        a1,
                    )
                    await client.write_gatt_char(ECHO_UUID, echo, response=False)
                    gap, iat_us = stats.push(seq, last_rtt, buttons, (a0, a1, 0, 0), now)
                    if buttons != last_buttons or (now - last_live) >= 0.1:
                        print(button_line(buttons, a0, a1), flush=True)
                        last_buttons = buttons
                        last_live = now
                    if writer:
                        writer.writerow(
                            [
                                "%.6f" % time.time(),
                                seq,
                                gap,
                                "" if last_rtt == 0xFFFFFFFF else last_rtt,
                                buttons,
                                a0,
                                a1,
                                0,
                                0,
                                iat_us,
                            ]
                        )
            if now - stats.window_start >= stats_sec:
                print(stats.take_line(now), flush=True)
    print("disconnected", flush=True)


async def main_async(args):
    from bleak import BleakScanner

    log_file, writer = open_log(args.log)
    stats = LinkStats()
    try:
        while True:
            print("scanning for %s" % DEVICE_NAME, flush=True)
            device = await BleakScanner.find_device_by_name(DEVICE_NAME, timeout=8)
            if device is None:
                continue
            try:
                await run_link(device, stats, writer, args.stats_sec)
            except Exception as exc:
                print("link error: %s" % exc, flush=True)
                await asyncio.sleep(1)
    finally:
        if log_file:
            log_file.close()


def main():
    parser = argparse.ArgumentParser(description="Pico 2 W Bluetooth LE latency/reliability receiver")
    parser.add_argument("--log", default="", help="optional CSV path")
    parser.add_argument("--stats-sec", type=float, default=1.0)
    args = parser.parse_args()
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\nstopped", flush=True)


if __name__ == "__main__":
    main()
