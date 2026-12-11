"""Serve the EV3 and one independent loopback endpoint per configured NXT."""
import contextlib
import json
import re
import signal
import socket
import struct
import threading

from ev3.motors import Handler, Motors, PORT, Server
from nxt_wire import OUTPUT_ACK, output_command

CONFIG = "/etc/comodo/nxts.json"


def load_targets(path=CONFIG):
    try:
        with open(path) as config:
            entries = json.load(config)
    except FileNotFoundError:
        return []

    if not isinstance(entries, list):
        raise ValueError("NXT configuration must be a JSON list")

    targets = []
    ports = {PORT}
    addresses = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each NXT entry must be a JSON object")
        port = entry.get("port")
        address = entry.get("address")
        channel = entry.get("channel", 1)
        if type(port) is not int or not 1024 <= port <= 65535 or port in ports:
            raise ValueError("NXT endpoint needs a unique port between 1024 and 65535")
        if not isinstance(address, str) or not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", address):
            raise ValueError("NXT endpoint needs a Bluetooth MAC address")
        address = address.upper()
        if address in addresses:
            raise ValueError("duplicate NXT Bluetooth address: " + address)
        if type(channel) is not int or not 1 <= channel <= 30:
            raise ValueError("RFCOMM channel must be between 1 and 30")
        ports.add(port)
        addresses.add(address)
        targets.append((port, address, channel))
    return targets


class NxtMotors:
    def __init__(self, address, channel, connect=None):
        self.address = address
        self.channel = channel
        self.connect = connect or self.open_socket
        self.link = None
        self.active = set()

    def open_socket(self):
        link = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        link.settimeout(0.4)
        try:
            link.connect((self.address, self.channel))
        except OSError:
            link.close()
            raise
        return link

    def read_exact(self, size):
        data = bytearray()
        while len(data) < size:
            chunk = self.link.recv(size - len(data))
            if not chunk:
                raise OSError("NXT Bluetooth link closed")
            data.extend(chunk)
        return bytes(data)

    def set_power(self, port, power):
        command = output_command(port, power)
        if self.link is None:
            self.link = self.connect()
        if power:
            self.active.add(port)
        self.link.sendall(command)
        size, = struct.unpack("<H", self.read_exact(2))
        if size != len(OUTPUT_ACK) or self.read_exact(size) != OUTPUT_ACK:
            raise OSError("NXT rejected motor command")
        if not power:
            self.active.discard(port)

    def stop(self):
        for port in list(self.active):
            try:
                self.set_power(port, 0)
            except OSError as exc:
                print("Could not stop NXT {} port {}: {}".format(self.address, port, exc), flush=True)
        self.active.clear()

    def close(self):
        if self.link is not None:
            self.link.close()
            self.link = None


def main():
    targets = [(PORT, Motors)]
    for port, address, channel in load_targets():
        targets.append((port, lambda address=address, channel=channel: NxtMotors(address, channel)))
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())

    with contextlib.ExitStack() as cleanup:
        for port, factory in targets:
            server = Server(("127.0.0.1", port), Handler)
            cleanup.callback(server.server_close)
            server.motors = factory()
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
            thread.start()
            cleanup.callback(thread.join)
            cleanup.callback(server.shutdown_endpoint)
            print("COMODO listening on 127.0.0.1:{}".format(port), flush=True)
        stop.wait()


if __name__ == "__main__":
    main()
