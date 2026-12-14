#!/usr/bin/env python3
"""Copy of groot-hirect/wireless_teleop/pico/dgx_wifi_receiver.py.

Prints the Pico joint stream on your PC. It does not record.

    python3 watch_joint_stream.py
"""

from __future__ import annotations

import socket
import time

PORT = 8765


def _decode(frame: bytes) -> tuple[int, list[tuple[int, int]]] | None:
    if len(frame) < 4 or frame[0] != 0xA5:
        return None
    count = frame[3]
    need = 4 + count * 5
    if count > 32 or len(frame) < need:
        return None
    seq = frame[1] | (frame[2] << 8)
    pairs = []
    index = 4
    for _ in range(count):
        sid = frame[index]
        raw = (
            frame[index + 1]
            | (frame[index + 2] << 8)
            | (frame[index + 3] << 16)
            | (frame[index + 4] << 24)
        )
        if raw & 0x80000000:
            raw -= 0x100000000
        pairs.append((sid, raw))
        index += 5
    return seq, pairs


def main() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", PORT))
    sock.settimeout(1.0)
    print(f"Listening on UDP {PORT}. Move the leader. Ctrl+C to stop.")
    window_t = time.monotonic()
    window_n = 0
    hz = 0.0
    seen_from = None
    try:
        while True:
            try:
                data, addr = sock.recvfrom(512)
            except socket.timeout:
                continue
            if seen_from != addr[0]:
                seen_from = addr[0]
                print(f"\nPackets from {addr[0]}")
            decoded = _decode(data)
            if decoded is None:
                continue
            seq, pairs = decoded
            window_n += 1
            now = time.monotonic()
            span = now - window_t
            if span >= 0.25:
                hz = window_n / span
                window_t = now
                window_n = 0
            shown = " ".join(f"{sid}:{pos}" for sid, pos in pairs)
            print(f"\r{hz:6.1f} Hz  seq {seq:5d}  {shown}    ", end="", flush=True)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        sock.close()


if __name__ == "__main__":
    main()
