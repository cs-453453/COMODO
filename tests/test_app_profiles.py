import asyncio
import struct
import unittest

from lwp import MOVE_HUB, Hub, advertising
from spike import CHUNK_SIZE, Frames, Prime, crc, pack, read_program


class BoostTests(unittest.IsolatedAsyncioTestCase):
    async def test_move_hub_pair_maps_both_motors_and_acknowledges(self):
        calls = []

        async def motor(*args):
            calls.append(args)

        hub = Hub(motor, "COMODO-BOOST", MOVE_HUB)
        self.assertEqual(advertising(MOVE_HUB)[1], 0x40)
        self.assertEqual(hub.attached()[-1], bytes.fromhex("09 00 04 10 02 27 00 00 01"))
        reply = await hub.receive(bytes.fromhex("08 00 81 10 11 02 12 EE"))
        self.assertEqual(calls, [(0, 18), (1, -18)])
        self.assertEqual(reply, [bytes.fromhex("05 00 82 10 0A")])


class SpikeTests(unittest.IsolatedAsyncioTestCase):
    def test_wire_frames_support_fragmentation_and_interleaving(self):
        low = bytes(range(256))
        low_frame = pack(low)
        high = b"\x18"
        stream = Frames()
        self.assertEqual(list(stream.receive(low_frame[:105])), [])
        self.assertEqual(list(stream.receive(b"\x01" + pack(high) + low_frame[105:])), [high, low])
        stream = Frames()
        self.assertEqual(list(stream.receive(b"\x03\x02" + pack(b"\x00"))), [b"\x00"])
        self.assertEqual(pack(b"\x00"), b"\x00\x00\x02")

    async def test_spike_client_uploads_starts_and_receives_console(self):
        calls = []
        messages = []

        async def motor(*args):
            calls.append(args)

        async def stop():
            calls.append("stop")

        hub = Prime("COMODO", bytes(16), motor, stop)
        hub.emit = messages.append

        async def request(message):
            frames = await hub.receive(pack(message))
            return list(Frames().receive(b"".join(frames)))

        info, = await request(b"\x00")
        self.assertEqual(struct.unpack("<BBBHBBHHHHH", info)[-2], CHUNK_SIZE)
        self.assertEqual(await request(b"\x18"), [b"\x19COMODO\0"])
        self.assertEqual(await request(b"\x0A"), [b"\x0b\x01\0\0\0\0"])
        program = b"""import motor, runloop
from hub import port
async def main():
    motor.set_duty_cycle(port.A, -2000)
    await runloop.sleep_ms(10)
    motor.stop(port.A)
    print("ready")
runloop.run(main())
""" + b"#" + b" " * CHUNK_SIZE
        start = b"\x0csample.py\0" + struct.pack("<BI", 4, crc(program))
        self.assertEqual(await request(start), [b"\x0d\0"])
        self.assertEqual(await request(b"\x1e\0\x04"), [b"\x1f\x01"])
        running = 0
        for offset in range(0, len(program), CHUNK_SIZE):
            chunk = program[offset:offset + CHUNK_SIZE]
            running = crc(chunk, running)
            transfer = b"\x10" + struct.pack("<IH", running, len(chunk)) + chunk
            self.assertEqual(await request(transfer), [b"\x11\0"])
        self.assertEqual(await request(b"\x1e\0\x04"), [b"\x1f\0"])
        await hub.task
        self.assertIn((0, -20), calls)
        self.assertEqual(calls[-2:], [(0, 0), "stop"])
        self.assertEqual(list(Frames().receive(b"".join(messages))),
                         [b"\x20\0", b"\x21ready\0", b"\x20\x01"])

    def test_program_reader_rejects_expressions_outside_supported_api(self):
        for source in (b'import os', b'print(open("data"))', b'print("x", end="")',
                       b'async def main(x):\n    print("x")\nrunloop.run(main())'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                read_program(source)
