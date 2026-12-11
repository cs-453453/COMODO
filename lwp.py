"""Small LWP3 City Hub profile for two basic motor outputs."""
import struct

NAME = "COMODO"
SERVICE = "00001623-1212-efde-1623-785feabcd123"
CHARACTERISTIC = "00001624-1212-efde-1623-785feabcd123"
CITY_HUB = 0x41
MOVE_HUB = 0x40
PAIR_PORT = 0x10


def advertising(hub_type):
    return bytes((0, hub_type, 6, 0, 1, 0))


def frame(kind, payload):
    return bytes((3 + len(payload), 0, kind)) + payload


class Hub:
    def __init__(self, motor, name=NAME, hub_type=CITY_HUB):
        self.motor = motor
        self.name = name
        self.hub_type = hub_type

    def attached(self):
        motor_type = 0x27 if self.hub_type == MOVE_HUB else 1
        ports = [frame(4, struct.pack("<BBHII", port, 1, motor_type, 0, 0))
                 for port in range(2)]
        if self.hub_type == MOVE_HUB:
            ports.append(frame(4, struct.pack("<BBHBB", PAIR_PORT, 2, motor_type, 0, 1)))
        return ports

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
                11: bytes((self.hub_type,)),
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

        if self.hub_type == MOVE_HUB and kind == 0x61 and packet[3:] == b"\x01\x00\x01":
            return self.attached()[-1:]

        if kind == 0x81 and len(packet) >= 6:
            port, flags, command = packet[3:6]
            outputs = ()
            if port < 2 and command == 0x51 and len(packet) == 8 and packet[6] == 0:
                outputs = ((port, struct.unpack("b", packet[7:])[0]),)
            elif self.hub_type == MOVE_HUB and port == PAIR_PORT:
                if command == 0x02 and len(packet) == 8:
                    outputs = tuple(enumerate(struct.unpack("bb", packet[6:])))
                elif command == 0x51 and len(packet) == 9 and packet[6] == 0:
                    outputs = tuple(enumerate(struct.unpack("bb", packet[7:])))
            if outputs and all(-100 <= power <= 100 or power == 127 for _, power in outputs):
                try:
                    for output, power in outputs:
                        await self.motor(output, 0 if power == 127 else power)
                except OSError:
                    for output, _ in outputs:
                        try:
                            await self.motor(output, 0)
                        except OSError:
                            pass
                    return [frame(0x82, bytes((port, 4)))] if flags & 1 else []
                return [frame(0x82, bytes((port, 0x0A)))] if flags & 1 else []
            return [frame(5, bytes((kind, 6)))]

        return []
