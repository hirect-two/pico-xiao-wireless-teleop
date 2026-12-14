#!/usr/bin/env python3
"""Wi-Fi UDP peer for the Pico 2 W.

The Orin stays joined to the router. The Pico joins that same network and
sends here. Each packet is echoed so the Pico can measure round-trip time.
"""

import argparse
import csv
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from linkstats import LinkStats
from protocol import MAGIC, PACKET_SIZE, TYPE_CONTROL, VERSION, make_echo, parse

# Bit 0 = GP2 ... bit 5 = GP7, bit 6 = joystick click GP8.
BUTTON_NAMES = ("B1", "B2", "B3", "B4", "B5", "B6", "JOY")


def button_line(mask, ax0, ax1):
    parts = []
    for bit, name in enumerate(BUTTON_NAMES):
        state = "PRESSED" if mask & (1 << bit) else "released"
        parts.append("%s %s" % (name, state))
    return "  ".join(parts) + "  ax=%d,%d" % (ax0, ax1)


def main():
    parser = argparse.ArgumentParser(description="Pico 2 W Wi-Fi UDP latency/reliability receiver")
    parser.add_argument("--bind", default="0.0.0.0", help="local address to listen on")
    parser.add_argument("--port", type=int, default=5005)
    parser.add_argument("--log", default="", help="optional CSV path")
    parser.add_argument("--stats-sec", type=float, default=1.0)
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 256 * 1024)
    except OSError:
        pass
    sock.bind((args.bind, args.port))
    sock.settimeout(0.05)
    print("wifi listening on %s:%d" % (args.bind, args.port), flush=True)

    log_file = None
    writer = None
    if args.log:
        log_file = open(args.log, "w", newline="")
        writer = csv.writer(log_file)
        writer.writerow(
            ["host_time", "seq", "gap", "rtt_us", "buttons", "ax0", "ax1", "ax2", "ax3", "iat_us"]
        )

    stats = LinkStats()
    last_buttons = None
    last_live = 0.0
    try:
        while True:
            try:
                data, addr = sock.recvfrom(256)
            except socket.timeout:
                data = None

            now = time.monotonic()
            if data is not None and len(data) >= PACKET_SIZE:
                fields = parse(data)
                magic, ver, ptype, seq, t_us, last_rtt, buttons, a0, a1, a2, a3 = fields
                if magic == MAGIC and ver == VERSION and ptype == TYPE_CONTROL:
                    sock.sendto(make_echo(seq, t_us, last_rtt, buttons, a0, a1, a2, a3), addr)
                    gap, iat_us = stats.push(seq, last_rtt, buttons, (a0, a1, a2, a3), now)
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
                                a2,
                                a3,
                                iat_us,
                            ]
                        )

            if now - stats.window_start >= args.stats_sec:
                print(stats.take_line(now), flush=True)
    except KeyboardInterrupt:
        print("\nstopped", flush=True)
    finally:
        sock.close()
        if log_file:
            log_file.close()


if __name__ == "__main__":
    try:
        main()
    except OSError as exc:
        print("socket error: %s" % exc, file=sys.stderr)
        sys.exit(1)
