"""Run the BLE peripheral on a Linux companion with a BlueZ adapter."""
import argparse
import asyncio
import signal
import socket
import struct
import time
import uuid

from dbus_next import Variant
from dbus_next.aio import MessageBus
from dbus_next.constants import BusType, PropertyAccess
from dbus_next.service import ServiceInterface, dbus_property, method

from lwp import CHARACTERISTIC, CITY_HUB, MOVE_HUB, NAME, SERVICE, Hub, advertising
import spike
from nxt_wire import OUTPUT_ACK, output_command

ROOT = "/org/comodo"
SERVICE_PATH = ROOT + "/service"
MANAGER = "org.bluez.GattManager1"
AD_MANAGER = "org.bluez.LEAdvertisingManager1"


async def connect(args, port):
    if args.nxt and args.ev3_relay:
        address = bytes.fromhex(args.nxt.replace(":", ""))
        if len(address) != 6 or not 1 <= args.channel <= 30:
            raise ValueError("Expected an NXT Bluetooth address and channel 1–30")
        reader, writer = await asyncio.open_connection(args.ev3_relay, 16231)
        try:
            writer.write(bytes((1,)) + address + bytes((args.channel,)))
            await writer.drain()
            if await asyncio.wait_for(reader.readline(), 6) != b"OK\n":
                raise OSError("The EV3 could not connect to the NXT")
        except BaseException:
            writer.close()
            raise
        return reader, writer
    if args.nxt:
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        sock.setblocking(False)
        try:
            await asyncio.wait_for(
                asyncio.get_running_loop().sock_connect(sock, (args.nxt, args.channel)), 10
            )
            return await asyncio.open_connection(sock=sock)
        except BaseException:
            sock.close()
            raise
    return await asyncio.open_connection(args.ev3_host, port)


class Motors:
    def __init__(self, reader, writer, nxt, relay=False):
        self.reader, self.writer, self.nxt = reader, writer, nxt
        self.relay = relay
        self.deadlines = {}
        self.lock = asyncio.Lock()

    async def send(self, port, power):
        if self.relay:
            self.writer.write(struct.pack("Bb", port, power))
            await self.writer.drain()
            if await self.reader.readline() != b"OK\n":
                raise OSError("The EV3 relay rejected the motor command")
        elif self.nxt:
            self.writer.write(output_command(port, power))
            await self.writer.drain()
            size, = struct.unpack("<H", await self.reader.readexactly(2))
            if size != len(OUTPUT_ACK) or await self.reader.readexactly(size) != OUTPUT_ACK:
                raise OSError("NXT rejected motor command")
        else:
            self.writer.write("{} {}\n".format(port, power).encode())
            await self.writer.drain()
            if await self.reader.readline() != b"OK\n":
                raise OSError("EV3 rejected motor command")

    async def update(self, port, power):
        async with self.lock:
            try:
                await asyncio.wait_for(self.send(port, power), 0.5)
            except (asyncio.TimeoutError, EOFError) as exc:
                self.writer.close()
                raise OSError("Brick connection lost") from exc
            if power:
                self.deadlines[port] = time.monotonic() + 0.5
            else:
                self.deadlines.pop(port, None)

    async def expire(self, all_ports=False):
        async with self.lock:
            for port, deadline in list(self.deadlines.items()):
                if all_ports or deadline <= time.monotonic():
                    try:
                        await asyncio.wait_for(self.send(port, 0), 0.5)
                    except (OSError, asyncio.TimeoutError, EOFError):
                        self.writer.close()
                    del self.deadlines[port]

    async def watchdog(self):
        while True:
            await asyncio.sleep(0.05)
            await self.expire()


class GattService(ServiceInterface):
    def __init__(self, service):
        super().__init__("org.bluez.GattService1")
        self.service = service

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> 's':
        return self.service

    @dbus_property(access=PropertyAccess.READ)
    def Primary(self) -> 'b':
        return True


class Characteristic(ServiceInterface):
    def __init__(self, characteristic, flags, receive=None, subscribed=None, disconnected=None):
        super().__init__("org.bluez.GattCharacteristic1")
        self.characteristic = characteristic
        self.flags = flags
        self.receive = receive
        self.subscribed = subscribed
        self.disconnected = disconnected
        self.notifying = False
        self.generation = 0

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> 's':
        return self.characteristic

    @dbus_property(access=PropertyAccess.READ)
    def Service(self) -> 'o':
        return SERVICE_PATH

    @dbus_property(access=PropertyAccess.READ)
    def Flags(self) -> 'as':
        return self.flags

    @dbus_property(access=PropertyAccess.READ)
    def Notifying(self) -> 'b':
        return self.notifying

    def notify(self, packet):
        if self.notifying:
            self.emit_properties_changed({"Value": packet})

    def notify_frame(self, packet):
        for offset in range(0, len(packet), 20):
            self.notify(packet[offset:offset + 20])

    @dbus_property(access=PropertyAccess.READ)
    def Value(self) -> 'ay':
        return b""

    @method()
    async def WriteValue(self, value: 'ay', options: 'a{sv}'):
        if self.receive and ("offset" not in options or options["offset"].value == 0):
            await self.receive(value, options)

    @method()
    def StartNotify(self):
        if "notify" not in self.flags:
            return
        self.notifying = True
        self.generation += 1
        self.emit_properties_changed({"Notifying": True})
        if self.subscribed:
            loop = asyncio.get_running_loop()
            generation = self.generation

            def announce(packet):
                if generation == self.generation:
                    self.notify(packet)

            for index, packet in enumerate(self.subscribed()):
                loop.call_later(0.2 + 0.1 * index, announce, packet)

    @method()
    async def StopNotify(self):
        if self.notifying:
            self.notifying = False
            self.generation += 1
            self.emit_properties_changed({"Notifying": False})
            if self.disconnected:
                await self.disconnected()


class Advertisement(ServiceInterface):
    def __init__(self, name, service, data):
        super().__init__("org.bluez.LEAdvertisement1")
        self.name, self.service, self.data = name, service, data

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> 's':
        return "peripheral"

    @dbus_property(access=PropertyAccess.READ)
    def ServiceUUIDs(self) -> 'as':
        return [self.service]

    @dbus_property(access=PropertyAccess.READ)
    def ManufacturerData(self) -> 'a{qv}':
        return {0x0397: Variant("ay", self.data)}

    @dbus_property(access=PropertyAccess.READ)
    def LocalName(self) -> 's':
        return self.name

    @method()
    def Release(self):
        pass


async def run(args):
    motors_by_endpoint = {}
    watchdogs = []
    bus = None
    profile = None
    try:
        endpoints = [args.ev3_port, args.port_b_endpoint or args.ev3_port]
        for endpoint in dict.fromkeys(endpoints):
            reader, writer = await connect(args, endpoint)
            motors = Motors(reader, writer, bool(args.nxt), bool(args.ev3_relay))
            motors_by_endpoint[endpoint] = motors
            watchdogs.append(asyncio.create_task(motors.watchdog()))

        async def update(port, power):
            physical_port = (args.motor_a, args.motor_b)[port]
            await motors_by_endpoint[endpoints[port]].update(physical_port, power)

        async def stop_motors():
            await asyncio.gather(*(motor.expire(all_ports=True)
                                   for motor in motors_by_endpoint.values()))

        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        path = "/org/bluez/" + args.adapter
        adapter = bus.get_proxy_object("org.bluez", path, await bus.introspect("org.bluez", path))
        lock = asyncio.Lock()

        if args.profile == "spike":
            service = spike.SERVICE
            data = advertising(0x81)
            identity = uuid.uuid5(uuid.NAMESPACE_DNS, "comodo-" + args.name).bytes
            profile = spike.Prime(args.name, identity, update, stop_motors)

            async def disconnected():
                async with lock:
                    await profile.disconnect()

            tx = Characteristic(spike.TX, ["notify"], disconnected=disconnected)
            profile.emit = tx.notify_frame

            async def receive(value, options):
                generation = tx.generation
                async with lock:
                    if tx.notifying and generation == tx.generation:
                        for reply in await profile.receive(value):
                            tx.notify_frame(reply)

            rx = Characteristic(spike.RX, ["write-without-response"], receive=receive)
            bus.export(SERVICE_PATH + "/rx", rx)
            bus.export(SERVICE_PATH + "/tx", tx)
        else:
            service = SERVICE
            hub_type = MOVE_HUB if args.profile == "boost" else CITY_HUB
            data = advertising(hub_type)
            hub = Hub(update, args.name, hub_type)

            async def disconnected():
                async with lock:
                    await stop_motors()

            async def receive(value, options):
                generation = characteristic.generation
                async with lock:
                    if characteristic.notifying and generation == characteristic.generation:
                        for reply in await hub.receive(value):
                            characteristic.notify(reply)

            characteristic = Characteristic(CHARACTERISTIC, ["write-without-response", "notify"],
                                            receive, hub.attached, disconnected)
            bus.export(SERVICE_PATH + "/characteristic", characteristic)

        bus.export(SERVICE_PATH, GattService(service))
        ad_path = "/org/comodo_advertisement"
        bus.export(ad_path, Advertisement(args.name, service, data))
        await adapter.get_interface(MANAGER).call_register_application(ROOT, {})
        await adapter.get_interface(AD_MANAGER).call_register_advertisement(ad_path, {})
        print("Advertising " + args.name, flush=True)
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        await stop.wait()
    finally:
        if bus:
            bus.disconnect()
        if profile is not None:
            await profile.disconnect()
        for watchdog in watchdogs:
            watchdog.cancel()
        await asyncio.gather(*watchdogs, return_exceptions=True)
        for motor in motors_by_endpoint.values():
            await motor.expire(all_ports=True)
            motor.writer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--nxt", metavar="BLUETOOTH_MAC")
    target.add_argument("--ev3-port", type=int, metavar="TCP_PORT")
    parser.add_argument("--channel", type=int, default=1, help="NXT RFCOMM channel")
    parser.add_argument("--ev3-relay", metavar="HOST", help="route --nxt through an internal-flash COMODO EV3")
    parser.add_argument("--ev3-host", default="127.0.0.1", help="EV3 address; use 192.168.77.1 with internal-flash COMODO")
    parser.add_argument("--adapter", default="hci0", help="BlueZ adapter")
    parser.add_argument("--profile", choices=("city", "boost", "spike"), default="city")
    parser.add_argument("--name", default=NAME, help="BLE name for this hub")
    parser.add_argument("--port-b-endpoint", type=int, help="alternate local SSH forward for hub port B")
    parser.add_argument("--motor-a", type=int, choices=range(4), default=0, help="physical output for hub A")
    parser.add_argument("--motor-b", type=int, choices=range(4), default=1, help="physical output for hub B")
    args = parser.parse_args()
    if args.ev3_relay and not args.nxt:
        parser.error("--ev3-relay requires --nxt")
    if args.nxt and (args.port_b_endpoint or 3 in (args.motor_a, args.motor_b)):
        parser.error("direct NXT mode supports only physical outputs 0 through 2")
    if args.port_b_endpoint in (None, args.ev3_port) and args.motor_a == args.motor_b:
        parser.error("each hub output must map to a different physical output")
    if not 1 <= len(args.name.encode()) <= 14:
        parser.error("BLE name must occupy between 1 and 14 UTF-8 bytes")
    asyncio.run(run(args))
