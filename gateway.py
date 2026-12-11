"""Run the BLE peripheral on a Linux companion with a BlueZ adapter."""
import argparse
import asyncio
import signal
import socket
import struct
import time

from dbus_next import Variant
from dbus_next.aio import MessageBus
from dbus_next.constants import BusType, PropertyAccess
from dbus_next.service import ServiceInterface, dbus_property, method

from lwp import ADVERTISING, CHARACTERISTIC, NAME, SERVICE, Hub

ROOT = "/org/comodo"
SERVICE_PATH = ROOT + "/service"
MANAGER = "org.bluez.GattManager1"
AD_MANAGER = "org.bluez.LEAdvertisingManager1"


async def connect(args):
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
    return await asyncio.open_connection("127.0.0.1", args.ev3_port)


class Motors:
    def __init__(self, reader, writer, nxt):
        self.reader, self.writer, self.nxt = reader, writer, nxt
        self.deadlines = {}
        self.lock = asyncio.Lock()

    async def send(self, port, power):
        if self.nxt:
            # Finite rotation gives the brick a local limit even if RFCOMM drops.
            payload = struct.pack("<BBBbBBBBI", 0, 4, port, power, 3 if power else 2,
                                  0, 0, 0x20 if power else 0, 90 if power else 0)
            self.writer.write(struct.pack("<H", len(payload)) + payload)
            await self.writer.drain()
            size, = struct.unpack("<H", await self.reader.readexactly(2))
            if size != 3 or await self.reader.readexactly(size) != b"\x02\x04\0":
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
    def __init__(self):
        super().__init__("org.bluez.GattService1")

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> 's':
        return SERVICE

    @dbus_property(access=PropertyAccess.READ)
    def Primary(self) -> 'b':
        return True


class Characteristic(ServiceInterface):
    def __init__(self, hub, motors):
        super().__init__("org.bluez.GattCharacteristic1")
        self.hub, self.motors = hub, motors
        self.notifying = False

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> 's':
        return CHARACTERISTIC

    @dbus_property(access=PropertyAccess.READ)
    def Service(self) -> 'o':
        return SERVICE_PATH

    @dbus_property(access=PropertyAccess.READ)
    def Flags(self) -> 'as':
        return ["write-without-response", "notify"]

    @dbus_property(access=PropertyAccess.READ)
    def Notifying(self) -> 'b':
        return self.notifying

    def notify(self, packet):
        if self.notifying:
            self.emit_properties_changed({"Value": packet})

    @dbus_property(access=PropertyAccess.READ)
    def Value(self) -> 'ay':
        return b""

    @method()
    async def WriteValue(self, value: 'ay', options: 'a{sv}'):
        if self.notifying and ("offset" not in options or options["offset"].value == 0):
            for reply in await self.hub.receive(value):
                self.notify(reply)

    @method()
    def StartNotify(self):
        self.notifying = True
        loop = asyncio.get_running_loop()
        for index, packet in enumerate(self.hub.attached()):
            loop.call_later(0.2 + 0.1 * index, self.notify, packet)

    @method()
    async def StopNotify(self):
        self.notifying = False
        await self.motors.expire(all_ports=True)


class Advertisement(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.LEAdvertisement1")

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> 's':
        return "peripheral"

    @dbus_property(access=PropertyAccess.READ)
    def ServiceUUIDs(self) -> 'as':
        return [SERVICE]

    @dbus_property(access=PropertyAccess.READ)
    def ManufacturerData(self) -> 'a{qv}':
        return {0x0397: Variant("ay", ADVERTISING)}

    @dbus_property(access=PropertyAccess.READ)
    def LocalName(self) -> 's':
        return NAME

    @method()
    def Release(self):
        pass


async def run(args):
    reader, writer = await connect(args)
    motors = Motors(reader, writer, bool(args.nxt))
    watchdog = asyncio.create_task(motors.watchdog())
    bus = None
    try:
        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        path = "/org/bluez/" + args.adapter
        adapter = bus.get_proxy_object("org.bluez", path, await bus.introspect("org.bluez", path))
        bus.export(SERVICE_PATH, GattService())
        bus.export(SERVICE_PATH + "/characteristic", Characteristic(Hub(motors.update), motors))
        # Keep the advertisement outside the GATT application's object tree.
        ad_path = "/org/comodo_advertisement"
        bus.export(ad_path, Advertisement())
        await adapter.get_interface(MANAGER).call_register_application(ROOT, {})
        await adapter.get_interface(AD_MANAGER).call_register_advertisement(ad_path, {})
        print("Advertising " + NAME, flush=True)
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        await stop.wait()
    finally:
        if bus:
            bus.disconnect()
        watchdog.cancel()
        await asyncio.gather(watchdog, return_exceptions=True)
        await motors.expire(all_ports=True)
        writer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--nxt", metavar="BLUETOOTH_MAC")
    target.add_argument("--ev3-port", type=int, metavar="LOCAL_SSH_FORWARD_PORT")
    parser.add_argument("--channel", type=int, default=1, help="NXT RFCOMM channel")
    parser.add_argument("--adapter", default="hci0", help="BlueZ adapter")
    asyncio.run(run(parser.parse_args()))
