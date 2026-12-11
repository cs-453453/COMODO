"""SPIKE App 3 Prime BLE protocol and a small, bounded Python program interpreter."""
import ast
import asyncio
import binascii
import struct

SERVICE = "0000fd02-0000-1000-8000-00805f9b34fb"
RX = "0000fd02-0001-1000-8000-00805f9b34fb"
TX = "0000fd02-0002-1000-8000-00805f9b34fb"
CHUNK_SIZE = 256
MAX_PROGRAM = 8192


def pack(message):
    block = bytearray()
    encoded = bytearray()
    for byte in message:
        if byte < 3:
            encoded.append(len(block) + 3 + 84 * byte)
            encoded.extend(block)
            block.clear()
        else:
            block.append(byte)
            if len(block) == 84:
                encoded.append(255)
                encoded.extend(block)
                block.clear()
    encoded.append(len(block) + 3)
    encoded.extend(block)
    return bytes(byte ^ 3 for byte in encoded) + b"\x02"


def decode(raw):
    data = bytes(byte ^ 3 for byte in raw)
    message = bytearray()
    cursor = 0
    while cursor < len(data):
        code = data[cursor]
        cursor += 1
        if code < 3:
            raise ValueError("invalid frame")
        delimiter, count = divmod(code - 3, 84)
        if code == 255:
            count = 84
        end = cursor + count
        if end > len(data) or any(byte < 3 for byte in data[cursor:end]):
            raise ValueError("invalid block length or data")
        message.extend(data[cursor:end])
        if code != 255 and end < len(data):
            message.append(delimiter)
        cursor = end
    return bytes(message)


class Frames:
    def __init__(self):
        self.low = bytearray()
        self.high = bytearray()
        self.priority = False
        self.discard = set()

    def receive(self, packet):
        for byte in packet:
            if byte == 1:
                if self.priority:
                    self.low.clear()
                    self.discard.clear()
                self.high.clear()
                self.priority = True
                continue
            buffer = self.high if self.priority else self.low
            if byte == 2:
                if buffer and self.priority not in self.discard:
                    try:
                        yield decode(buffer)
                    except ValueError:
                        pass
                buffer.clear()
                self.discard.discard(self.priority)
                self.priority = False
            elif len(buffer) < CHUNK_SIZE + 24 and self.priority not in self.discard:
                buffer.append(byte)
            else:
                buffer.clear()
                self.discard.add(self.priority)


def crc(data, previous=0):
    return binascii.crc32(data + b"\0" * (-len(data) % 4), previous)


def read_program(source):
    """Translate supported Python statements to operations. Never execute uploaded code."""
    tree = ast.parse(source)
    body = []
    main = None
    for statement in tree.body:
        if isinstance(statement, ast.Import) and all(
            item.name in ("runloop", "motor") and not item.asname for item in statement.names
        ):
            continue
        if (isinstance(statement, ast.ImportFrom) and statement.level == 0 and
                statement.module == "hub" and [(i.name, i.asname) for i in statement.names] == [("port", None)]):
            continue
        if isinstance(statement, ast.AsyncFunctionDef) and statement.name == "main":
            if main is not None or statement.decorator_list or statement.returns or list(ast.iter_child_nodes(statement.args)):
                raise ValueError("expected async def main() without parameters")
            main = statement.body
        else:
            body.append(statement)

    if main is not None:
        if len(body) != 1 or ast.dump(body[0]) != ast.dump(ast.parse("runloop.run(main())").body[0]):
            raise ValueError("expected runloop.run(main())")
        body = main

    operations = []
    for statement in body:
        call = statement.value if isinstance(statement, ast.Expr) else None
        awaited = isinstance(call, ast.Await)
        if awaited:
            call = call.value
        if not isinstance(call, ast.Call) or call.keywords:
            raise ValueError("unsupported statement")
        name = ast.dump(call.func)
        if not awaited and name == ast.dump(ast.Name(id="print", ctx=ast.Load())):
            if len(call.args) == 1 and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
                message = call.args[0].value.encode()
                if len(message) <= 240 and b"\0" not in message:
                    operations.append(("print", message))
                    continue
        if awaited and name == ast.dump(ast.parse("runloop.sleep_ms", mode="eval").body) and len(call.args) == 1:
            duration = ast.literal_eval(call.args[0])
            if type(duration) is int and 0 <= duration <= 10000:
                operations.append(("wait", duration))
                continue
        if not awaited and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
            if call.func.value.id == "motor" and call.func.attr in ("set_duty_cycle", "stop"):
                count = 2 if call.func.attr == "set_duty_cycle" else 1
                if len(call.args) == count:
                    port = call.args[0]
                    power = ast.literal_eval(call.args[1]) if count == 2 else 0
                    if (isinstance(port, ast.Attribute) and isinstance(port.value, ast.Name) and
                            port.value.id == "port" and port.attr in ("A", "B") and
                            type(power) is int and -10000 <= power <= 10000):
                        operations.append(("motor", ord(port.attr) - ord("A"), round(power / 100)))
                        continue
        raise ValueError("unsupported SPIKE Python command")
    if sum(op[1] for op in operations if op[0] == "wait") > 30000:
        raise ValueError("demo exceeds 30 seconds")
    return operations


class Prime:
    def __init__(self, name, identity, motor, stop_motors):
        self.name = name
        self.identity = identity
        self.motor = motor
        self.stop_motors = stop_motors
        self.emit = lambda packet: None
        self.frames = Frames()
        self.programs = {}
        self.upload = None
        self.task = None
        self.stop_requested = False
        self.telemetry = None

    async def disconnect(self):
        self.frames = Frames()
        self.upload = None
        await self.set_notification_interval(0)
        await self.stop()

    async def set_notification_interval(self, interval):
        if self.telemetry:
            self.telemetry.cancel()
            await asyncio.gather(self.telemetry, return_exceptions=True)
            self.telemetry = None
        if interval:
            self.telemetry = asyncio.create_task(self.report_devices(max(100, interval) / 1000))

    async def report_devices(self, interval):
        while True:
            await asyncio.sleep(interval)
            # No SPIKE sensors are being reported by this profile.
            self.emit(pack(b"\x3c\x00\x00"))

    async def stop(self):
        if self.task and not self.task.done():
            self.stop_requested = True
            await self.task
        await self.stop_motors()

    async def run(self, operations):
        powers = {}
        self.emit(pack(b"\x20\0"))
        try:
            for operation in operations:
                if self.stop_requested:
                    break
                if operation[0] == "print":
                    self.emit(pack(b"\x21" + operation[1] + b"\0"))
                elif operation[0] == "motor":
                    _, port, power = operation
                    await self.motor(port, power)
                    powers[port] = power
                else:
                    end = asyncio.get_running_loop().time() + operation[1] / 1000
                    while not self.stop_requested and asyncio.get_running_loop().time() < end:
                        for port, power in powers.items():
                            if power:
                                await self.motor(port, power)
                        remaining = end - asyncio.get_running_loop().time()
                        await asyncio.sleep(max(0, min(remaining, 0.15)))
        except OSError:
            self.emit(pack(b"\x21COMODO motor endpoint unavailable\0"))
        finally:
            await self.stop_motors()
            self.emit(pack(b"\x20\x01"))

    async def receive(self, packet):
        replies = []
        for message in self.frames.receive(packet):
            reply = await self.request(message)
            if reply:
                replies.append(pack(reply))
        return replies

    async def request(self, message):
        if not message:
            return None
        kind, data = message[0], message[1:]
        if kind == 0 and not data:
            return struct.pack("<BBBHBBHHHHH", 1, 1, 0, 0, 3, 0, 0, 20, 512, CHUNK_SIZE, 0)
        if kind == 0x18 and not data:
            return b"\x19" + self.name.encode() + b"\0"
        if kind == 0x1A and not data:
            return b"\x1b" + self.identity

        accepted = False
        if kind == 0x0C:
            name, separator, params = data.partition(b"\0")
            if separator and 0 < len(name) <= 31 and len(params) == 5 and params[0] < 20:
                slot, checksum = struct.unpack("<BI", params)
                self.upload = (slot, checksum, 0, bytearray())
                accepted = True
        elif kind == 0x10 and self.upload and len(data) >= 6:
            slot, expected, running, program = self.upload
            checksum, size = struct.unpack("<IH", data[:6])
            chunk = data[6:]
            if 0 < size <= CHUNK_SIZE and size == len(chunk) and size + len(program) <= MAX_PROGRAM:
                if crc(chunk, running) == checksum:
                    program.extend(chunk)
                    self.upload = (slot, expected, checksum, program)
                    if crc(program) == expected:
                        self.programs[slot] = bytes(program)
                        self.upload = None
                    accepted = True
        elif kind == 0x46 and len(data) == 1 and data[0] < 20:
            self.programs.pop(data[0], None)
            if self.upload and self.upload[0] == data[0]:
                self.upload = None
            accepted = True
        elif kind == 0x1E and len(data) == 2:
            action, slot = data
            if action == 1:
                await self.stop()
                accepted = True
            elif action == 0 and slot in self.programs and not (self.upload and self.upload[0] == slot):
                try:
                    operations = read_program(self.programs[slot])
                except (ValueError, SyntaxError, TypeError, RecursionError):
                    self.emit(pack(b"\x21Unsupported COMODO SPIKE Python program\0"))
                else:
                    await self.stop()
                    self.stop_requested = False
                    self.task = asyncio.create_task(self.run(operations))
                    accepted = True
        elif kind == 0x28 and len(data) == 2:
            interval, = struct.unpack("<H", data)
            await self.set_notification_interval(interval)
            accepted = True
        if kind in (0x0A, 0x0C, 0x10, 0x14, 0x16, 0x1E, 0x28, 0x46):
            reply = bytes((kind + 1, not accepted))
            return reply + b"\0" * 4 if kind == 0x0A else reply
        return None
