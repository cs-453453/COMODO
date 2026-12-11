import asyncio
import pathlib
import socket
import tempfile
import threading
import unittest

from types import SimpleNamespace

from ev3.motors import Handler, Motors
from lwp import Hub


class ProtocolTests(unittest.TestCase):
    def test_power_and_feedback(self):
        calls = []

        async def motor(port, power):
            calls.append((port, power))

        hub = Hub(motor)
        response = asyncio.run(hub.receive(bytes.fromhex("08 00 81 01 11 51 00 EC")))
        self.assertEqual(calls, [(1, -20)])
        self.assertEqual(response, [bytes.fromhex("05 00 82 01 0A")])

        asyncio.run(hub.receive(bytes.fromhex("08 00 81 01 10 51 00 7F")))
        self.assertEqual(calls[-1], (1, 0))

    def test_truncated_and_unsupported_data_cannot_move_motor(self):
        async def motor(*args):
            self.fail("invalid message reached motor")

        hub = Hub(motor)
        self.assertEqual(asyncio.run(hub.receive(bytes.fromhex("08 00 81"))), [])
        self.assertEqual(
            asyncio.run(hub.receive(bytes.fromhex("08 00 81 00 11 51 00 65"))),
            [bytes.fromhex("05 00 05 81 06")],
        )

    def test_discovery(self):
        hub = Hub(None)
        self.assertEqual([packet[3] for packet in hub.attached()], [0, 1])
        self.assertEqual(
            asyncio.run(hub.receive(bytes.fromhex("05 00 01 0B 05"))),
            [bytes.fromhex("06 00 01 0B 06 41")],
        )


class EndpointTests(unittest.TestCase):
    def test_motor_stops_on_lease_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            motor = pathlib.Path(tmp, "motor0")
            motor.mkdir()
            (motor / "address").write_text("ev3-ports:outA\n")
            server = SimpleNamespace(motors=Motors(tmp))
            endpoint, client = socket.socketpair()
            with endpoint, client:
                thread = threading.Thread(target=Handler, args=(endpoint, None, server), daemon=True)
                thread.start()
                client.settimeout(2)
                client.sendall(b"0 -20\n")
                with client.makefile("rb") as response:
                    self.assertEqual(response.readline(), b"OK\n")
                    self.assertEqual((motor / "duty_cycle_sp").read_text(), "-20")
                    self.assertEqual((motor / "command").read_text(), "run-direct")
                thread.join(2)
                self.assertFalse(thread.is_alive())
                self.assertEqual((motor / "command").read_text(), "stop")



if __name__ == "__main__":
    unittest.main()
