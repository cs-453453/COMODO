"""NXT Bluetooth Classic direct-command framing."""
import struct

OUTPUT_ACK = b"\x02\x04\x00"


def output_command(port, power):
    if port not in (0, 1, 2) or not -100 <= power <= 100:
        raise ValueError("NXT motor command out of range")
    # A finite rotation limits motion if the Bluetooth link disappears.
    payload = struct.pack("<BBBbBBBBI", 0, 4, port, power, 3 if power else 2,
                          0, 0, 0x20 if power else 0, 90 if power else 0)
    return struct.pack("<H", len(payload)) + payload
