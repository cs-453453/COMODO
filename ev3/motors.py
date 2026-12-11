"""Loopback motor endpoint for ev3dev's Python 3.5 and tacho-motor sysfs."""
import pathlib
import signal
import socket
import socketserver

PORT = 16230
LEASE = 0.75


class Motors:
    def __init__(self, sysfs="/sys/class/tacho-motor"):
        self.sysfs = pathlib.Path(sysfs)
        self.active = {}

    def set_power(self, port, power):
        if port not in (0, 1) or not -100 <= power <= 100:
            raise ValueError("motor command out of range")
        address = "ev3-ports:out" + "AB"[port]
        for motor in self.sysfs.glob("motor*"):
            if (motor / "address").read_text().strip() == address:
                self.active[port] = motor
                (motor / "stop_action").write_text("brake")
                if power:
                    (motor / "duty_cycle_sp").write_text(str(power))
                    (motor / "command").write_text("run-direct")
                else:
                    (motor / "command").write_text("stop")
                    self.active.pop(port)
                return
        raise OSError("no motor at " + address)

    def stop(self):
        for port, motor in list(self.active.items()):
            try:
                (motor / "command").write_text("stop")
            except OSError as exc:
                print("Motor stop failed:", exc, flush=True)
            else:
                del self.active[port]


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        motors = self.server.motors
        try:
            while True:
                self.request.settimeout(LEASE if motors.active else None)
                packet = self.rfile.readline(16)
                if not packet or not packet.endswith(b"\n"):
                    break
                try:
                    port, power = map(int, packet.split())
                    motors.set_power(port, power)
                except (ValueError, OSError):
                    motors.stop()
                    self.wfile.write(b"ERR\n")
                    break
                self.wfile.write(b"OK\n")
        except OSError:
            pass
        finally:
            motors.stop()


class Server(socketserver.TCPServer):
    allow_reuse_address = True


def main():
    with Server(("127.0.0.1", PORT), Handler) as server:
        server.motors = Motors()
        def terminate(*_):
            raise SystemExit()
        signal.signal(signal.SIGTERM, terminate)
        try:
            server.serve_forever()
        finally:
            server.motors.stop()


if __name__ == "__main__":
    main()
