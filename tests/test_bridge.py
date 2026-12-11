import asyncio
import pathlib
import socket
import tempfile
import threading
import time
import unittest

from types import SimpleNamespace

from ev3.motors import Handler, Motors
from ev3.router import NxtMotors, load_targets
from nxt_wire import output_command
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


    def test_port_discovery_reports_only_power_output(self):
        hub = Hub(None)
        reply = asyncio.run(hub.receive(bytes.fromhex("05 00 21 01 01")))
        self.assertEqual(reply, [bytes.fromhex("0B 00 43 01 01 01 01 00 00 01 00")])
        reply = asyncio.run(hub.receive(bytes.fromhex("06 00 22 01 00 00")))
        self.assertEqual(reply, [bytes.fromhex("0B 00 44 01 00 00") + b"POWER"])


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
                time.sleep(0.8)
                self.assertEqual((motor / "command").read_text(), "stop")
                client.shutdown(socket.SHUT_RDWR)
                thread.join(2)
                self.assertFalse(thread.is_alive())


    def test_two_nxt_sessions_and_local_ev3_are_independent(self):
        class Link:
            def __init__(self, hold=None):
                self.commands = []
                self.hold = hold
                self.closed = False
                self.reply = b""

            def sendall(self, packet):
                self.commands.append(packet)
                if self.hold and len(self.commands) == 1:
                    self.hold.wait(2)
                self.reply = b"\x03\x00\x02\x04\x00"

            def recv(self, count):
                part, self.reply = self.reply[:count], self.reply[count:]
                return part

            def close(self):
                self.closed = True

        hold = threading.Event()
        local_calls = []
        local = SimpleNamespace(set_power=lambda *command: local_calls.append(command),
                                stop=lambda: None)
        first, second = Link(hold), Link()
        backends = [
            local,
            NxtMotors("00:11:22:33:44:55", 1, lambda: first),
            NxtMotors("00:11:22:33:44:66", 1, lambda: second),
        ]
        pairs = []
        try:
            for motors in backends:
                endpoint, client = socket.socketpair()
                client.settimeout(2)
                thread = threading.Thread(target=Handler,
                                          args=(endpoint, None, SimpleNamespace(motors=motors)),
                                          daemon=True)
                thread.start()
                pairs.append((endpoint, client, thread))
            pairs[1][1].sendall(b"0 15\n")
            pairs[0][1].sendall(b"2 10\n")
            pairs[2][1].sendall(b"1 -20\n")
            for index in (0, 2):
                with pairs[index][1].makefile("rb") as reply:
                    self.assertEqual(reply.readline(), b"OK\n")
            self.assertEqual(local_calls, [(2, 10)])
            self.assertEqual(second.commands, [output_command(1, -20)])
            hold.set()
            with pairs[1][1].makefile("rb") as reply:
                self.assertEqual(reply.readline(), b"OK\n")
            self.assertEqual(first.commands, [output_command(0, 15)])
        finally:
            hold.set()
            for endpoint, client, thread in pairs:
                client.close()
                thread.join(2)
                endpoint.close()
        self.assertTrue(first.closed and second.closed)
        self.assertEqual(first.commands[-1], output_command(0, 0))
        self.assertEqual(second.commands[-1], output_command(1, 0))

    def test_router_configuration_rejects_repeated_nxt_address(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = pathlib.Path(tmp, "nxts.json")
            config.write_text('[{"port":16231,"address":"00:AA:22:33:44:55"}]')
            self.assertEqual(load_targets(config), [(16231, "00:AA:22:33:44:55", 1)])
            config.write_text('[{"port":16231,"address":"00:AA:22:33:44:55"},'
                              '{"port":16232,"address":"00:aa:22:33:44:55"}]')
            with self.assertRaisesRegex(ValueError, "duplicate NXT"):
                load_targets(config)


if __name__ == "__main__":
    unittest.main()
