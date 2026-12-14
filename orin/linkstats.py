"""One-second loss, jitter, and RTT summary used by both receivers."""

import time

SEQ_MOD = 0x100000000
RTT_UNKNOWN = 0xFFFFFFFF


def seq_delta(new, prev):
    """Forward distance new-prev on a uint32 counter. Negative means reorder."""
    delta = (new - prev) & 0xFFFFFFFF
    if delta >= 0x80000000:
        return delta - SEQ_MOD
    return delta


def percentile(samples, pct):
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1))))
    return ordered[idx]


class LinkStats:
    def __init__(self):
        self.prev_seq = None
        self.prev_rx = None
        self.window_start = time.monotonic()
        self._clear()

    def _clear(self):
        self.rx = 0
        self.lost = 0
        self.dup = 0
        self.reorder = 0
        self.iat_samples = []
        self.rtt_samples = []
        self.last_buttons = 0
        self.last_axes = (0, 0, 0, 0)

    def push(self, seq, last_rtt, buttons, axes, now):
        gap = 0
        if self.prev_seq is not None:
            delta = seq_delta(seq, self.prev_seq)
            if delta == 0:
                self.dup += 1
            elif delta < 0:
                self.reorder += 1
            elif delta > 1:
                gap = delta - 1
                self.lost += gap
        if self.prev_seq is None or seq_delta(seq, self.prev_seq) > 0:
            self.prev_seq = seq

        iat_us = ""
        if self.prev_rx is not None:
            iat = (now - self.prev_rx) * 1e6
            self.iat_samples.append(iat)
            iat_us = int(iat)
        self.prev_rx = now
        self.rx += 1
        if last_rtt != RTT_UNKNOWN and last_rtt < 2_000_000:
            self.rtt_samples.append(last_rtt)
        self.last_buttons = buttons
        self.last_axes = axes
        return gap, iat_us

    def take_line(self, now):
        elapsed = now - self.window_start
        pps = self.rx / elapsed if elapsed else 0.0
        delivered = self.rx + self.lost
        loss_pct = (100.0 * self.lost / delivered) if delivered else 0.0
        if self.iat_samples:
            iat_mean = sum(self.iat_samples) / len(self.iat_samples) / 1000.0
            jitter = sum(abs(v / 1000.0 - iat_mean) for v in self.iat_samples) / len(self.iat_samples)
        else:
            iat_mean = 0.0
            jitter = 0.0
        if self.rtt_samples:
            rtt_ms = [v / 1000.0 for v in self.rtt_samples]
            rtt_line = "rtt_ms min=%.2f mean=%.2f p95=%.2f max=%.2f" % (
                min(rtt_ms),
                sum(rtt_ms) / len(rtt_ms),
                percentile(rtt_ms, 95),
                max(rtt_ms),
            )
        else:
            rtt_line = "rtt_ms none"
        line = (
            "pps=%.1f loss=%.2f%% lost=%d dup=%d reorder=%d iat_ms mean=%.2f jitter=%.2f %s buttons=0x%04x axes=%s"
            % (
                pps,
                loss_pct,
                self.lost,
                self.dup,
                self.reorder,
                iat_mean,
                jitter,
                rtt_line,
                self.last_buttons,
                self.last_axes,
            )
        )
        self._clear()
        self.prev_rx = None
        self.window_start = now
        return line
