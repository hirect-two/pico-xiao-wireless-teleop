#!/usr/bin/env python3
"""Copy of groot-hirect/wifi_leader.py.

direct_teleop.py and the recorder import this module by the name wifi_leader.
Run those from the groot-hirect repo. This file is the UDP listener they use.
Pico exoskeleton leader over UDP.

One datagram per sample:

    0xA5 | seq_lo | seq_hi | count | {motor_id, int32_le position} * count

Positions are the same raw encoder units the USB Dynamixel path used.
"""

from __future__ import annotations

import socket
import threading
import time
from typing import Iterable

MAGIC = 0xA5
DEFAULT_BIND = "0.0.0.0"
DEFAULT_PORT = 8765
MAX_MOTORS = 32


def decode_leader_datagram(frame: bytes) -> tuple[int, dict[int, int]] | None:
    if len(frame) < 4 or frame[0] != MAGIC:
        return None
    count = frame[3]
    need = 4 + count * 5
    if count > MAX_MOTORS or len(frame) < need:
        return None
    seq = frame[1] | (frame[2] << 8)
    positions: dict[int, int] = {}
    index = 4
    for _ in range(count):
        motor_id = frame[index]
        raw = (
            frame[index + 1]
            | (frame[index + 2] << 8)
            | (frame[index + 3] << 16)
            | (frame[index + 4] << 24)
        )
        if raw & 0x80000000:
            raw -= 0x100000000
        positions[int(motor_id)] = int(raw)
        index += 5
    return seq, positions


class WifiLeader:
    """Background UDP listener that keeps the latest motor positions."""

    def __init__(self, bind: str = DEFAULT_BIND, port: int = DEFAULT_PORT) -> None:
        self.bind = bind
        self.port = int(port)
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._positions: dict[int, int] = {}
        self._seq = -1
        self._source: str | None = None
        self._packets = 0

    def start(self) -> None:
        if self._thread is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.bind, self.port))
        sock.settimeout(0.25)
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wifi-leader", daemon=True)
        self._thread.start()
        print(f"[wifi_leader] Listening on UDP {self.bind}:{self.port}", flush=True)

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=1.5)
        self._thread = None
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def wait_ready(self, motor_ids: Iterable[int], *, timeout_s: float = 15.0) -> None:
        wanted = [int(mid) for mid in motor_ids]
        deadline = time.monotonic() + max(0.1, float(timeout_s))
        while time.monotonic() < deadline:
            have = self.seen_ids()
            missing = [mid for mid in wanted if mid not in have]
            if not missing:
                src = self.source or "?"
                print(
                    f"[wifi_leader] Ready from {src}: ids={wanted} seq={self.seq}",
                    flush=True,
                )
                return
            time.sleep(0.05)
        have = sorted(self.seen_ids())
        missing = [mid for mid in wanted if mid not in self.seen_ids()]
        raise TimeoutError(
            f"UDP leader on port {self.port} did not send ids {missing}. "
            f"Seen so far: {have}. Is the Pico streaming?"
        )

    def positions(self, motor_ids: Iterable[int]) -> list[float]:
        wanted = [int(mid) for mid in motor_ids]
        with self._lock:
            cache = dict(self._positions)
        missing = [mid for mid in wanted if mid not in cache]
        if missing:
            raise RuntimeError(f"UDP leader missing motor id(s) {missing}")
        return [float(cache[mid]) for mid in wanted]

    def seen_ids(self) -> set[int]:
        with self._lock:
            return set(self._positions.keys())

    @property
    def seq(self) -> int:
        with self._lock:
            return int(self._seq)

    @property
    def source(self) -> str | None:
        with self._lock:
            return self._source

    @property
    def packets(self) -> int:
        with self._lock:
            return int(self._packets)

    def _run(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                continue
            decoded = decode_leader_datagram(data)
            if decoded is None:
                continue
            seq, positions = decoded
            with self._lock:
                self._positions.update(positions)
                self._seq = seq
                self._source = addr[0]
                self._packets += 1
