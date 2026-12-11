"""Small LWP3 City Hub profile for two basic motor outputs."""
import struct

NAME = "COMODO"
SERVICE = "00001623-1212-efde-1623-785feabcd123"
CHARACTERISTIC = "00001624-1212-efde-1623-785feabcd123"
ADVERTISING = bytes.fromhex("00 41 06 00 01 00")


def frame(kind, payload):
    return bytes((3 + len(payload), 0, kind)) + payload


class Hub:
    def __init__(self, motor, name=NAME):
        self.motor = motor
        self.name = name

    def attached(self):
        return [
            frame(4, struct.pack("<BBHII", port, 1, 1, 0, 0))
            for port in range(2)
        ]

    async def receive(self, packet):
        if not 3 <= len(packet) <= 127 or packet[0] != len(packet) or packet[1]:
            return []

        kind = packet[2]
        if kind == 1 and len(packet) == 5 and packet[4] in (2, 5):
            properties = {
                1: self.name.encode(),
                2: b"\0",
                3: bytes.fromhex("00 00 00 10"),
                4: bytes.fromhex("00 00 00 10"),
                7: b"\0",
                8: b"COMODO",
                10: b"\0\x03",
                11: b"\x41",
            }
            prop = packet[3]
            if prop in properties:
                return [frame(1, bytes((prop, 6)) + properties[prop])]
            return []

        if kind == 0x21 and len(packet) == 5 and packet[3] < 2 and packet[4] == 1:
            # One output-only mode, with mode 0 present in the output bit mask.
            return [frame(0x43, packet[3:] + struct.pack("<BBHH", 1, 1, 0, 1))]

        if kind == 0x22 and len(packet) == 6 and packet[3] < 2 and packet[4] == 0:
            percent_range = struct.pack("<ff", -100, 100)
            info = {
                0: b"POWER",
                1: percent_range,
                2: percent_range,
                3: percent_range,
                4: b"PCT",
                5: b"\x00\x08",
                0x80: b"\x01\x00\x03\x00",
            }
            if packet[5] in info:
                return [frame(0x44, packet[3:] + info[packet[5]])]

        if kind == 0x81 and len(packet) >= 6:
            port, flags, command = packet[3:6]
            if port < 2 and command == 0x51 and len(packet) == 8 and packet[6] == 0:
                power, = struct.unpack("b", packet[7:])
                if -100 <= power <= 100 or power == 127:
                    try:
                        await self.motor(port, 0 if power == 127 else power)
                    except OSError:
                        return [frame(0x82, bytes((port, 4)))] if flags & 1 else []
                    return [frame(0x82, bytes((port, 0x0A)))] if flags & 1 else []
            return [frame(5, bytes((kind, 6)))]

        return []
