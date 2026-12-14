"""26-byte control packet shared by the Wi-Fi and Bluetooth LE receivers."""

import struct

# magic, ver, type, seq, t_us, last_rtt_us, buttons, ax0, ax1, ax2, ax3
PACKET_FMT = "<HBBIIIHhhhh"
PACKET_SIZE = struct.calcsize(PACKET_FMT)
MAGIC = 0x5032
VERSION = 1
TYPE_CONTROL = 1
TYPE_ECHO = 2
RTT_UNKNOWN = 0xFFFFFFFF


def parse(data):
    if len(data) < PACKET_SIZE:
        return None
    return struct.unpack(PACKET_FMT, data[:PACKET_SIZE])


def make_echo(seq, t_us, last_rtt, buttons, a0, a1, a2, a3):
    return struct.pack(
        PACKET_FMT,
        MAGIC,
        VERSION,
        TYPE_ECHO,
        seq,
        t_us,
        last_rtt,
        buttons,
        a0,
        a1,
        a2,
        a3,
    )
