"""Loopback motor endpoint for ev3dev's Python 3.5 and tacho-motor sysfs."""
import pathlib
import socket
import socketserver
import threading
import time

PORT = 16230
LEASE = 0.75


class Motors:
    def __init__(self, sysfs="/sys/class/tacho-motor"):
        self.sysfs = pathlib.Path(sysfs)
        self.active = {}

    def set_power(self, port, power):
        if port not in (0, 1, 2, 3) or not -100 <= power <= 100:
            raise ValueError("motor command out of range")
        address = "ev3-ports:out" + "ABCD"[port]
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
        deadlines = {}
        packet = bytearray()
        try:
            while True:
                now = time.monotonic()
                for port, deadline in list(deadlines.items()):
                    if deadline <= now:
                        motors.set_power(port, 0)
                        del deadlines[port]

                timeout = max(0.001, min(deadlines.values()) - now) if deadlines else None
                self.request.settimeout(timeout)
                try:
                    byte = self.request.recv(1)
                except socket.timeout:
                    continue
                if not byte or len(packet) >= 15:
                    break
                packet.extend(byte)
                if byte != b"\n":
                    continue
                try:
                    port, power = map(int, packet.split())
                    motors.set_power(port, power)
                except (ValueError, OSError):
                    motors.stop()
                    self.wfile.write(b"ERR\n")
                    break
                if power:
                    deadlines[port] = time.monotonic() + LEASE
                else:
                    deadlines.pop(port, None)
                packet.clear()
                self.wfile.write(b"OK\n")
        except OSError:
            pass
        finally:
            try:
                motors.stop()
            finally:
                close = getattr(motors, "close", None)
                if close:
                    close()


class Server(socketserver.TCPServer):
    allow_reuse_address = True

    def __init__(self, address, handler):
        self.connection = None
        self.connection_lock = threading.Lock()
        self.closing = False
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        with self.connection_lock:
            if self.closing or self.connection is not None:
                self.shutdown_request(request)
                return
            self.connection = request
        thread = threading.Thread(target=self.handle_session, args=(request, client_address))
        self.session = thread
        thread.start()

    def handle_session(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        finally:
            self.shutdown_request(request)
            with self.connection_lock:
                self.connection = None

    def shutdown_endpoint(self):
        with self.connection_lock:
            self.closing = True
            if self.connection is not None:
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        self.shutdown()
        session = getattr(self, "session", None)
        if session:
            session.join()
