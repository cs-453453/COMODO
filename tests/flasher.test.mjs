import assert from "node:assert/strict";
import test from "node:test";
import { BLOCK_SIZE, EV3_BOOT, Ev3Recovery, encodeCommand, validateImage } from "../flasher/ev3.mjs";

function firmware(length = BLOCK_SIZE + 1200) {
  const bytes = new Uint8Array(length);
  bytes.set([0x18, 0xf0, 0x9f, 0xe5]);
  return bytes;
}

class FakeBrick extends EventTarget {
  constructor(fail) {
    super();
    Object.assign(this, EV3_BOOT);
    this.commands = [];
    this.fail = fail;
  }

  async sendReport(id, packet) {
    assert.equal(id, 0);
    const view = new DataView(packet.buffer);
    assert.equal(view.getUint16(0, true), packet.length - 2);
    const command = packet[5];
    this.commands.push(packet);
    // Assign a nonzero byteOffset to simulate a view onto a larger HID buffer.
    const payload = command === 0xf6 ? [0, 0x42, 1, 9] : [command === this.fail ? 9 : 0];
    const reply = new DataView(new ArrayBuffer(32), 12, 16);
    reply.setUint16(0, payload.length + 4, true);
    reply.setUint16(2, view.getUint16(2, true), true);
    reply.setUint8(4, 3);
    reply.setUint8(5, command);
    payload.forEach((byte, index) => reply.setUint8(6 + index, byte));
    this.dispatchEvent(Object.assign(new Event("inputreport"), { data: reply, reportId: 0 }));
  }
}

test("command format and reply parsing match the HID bootloader", async () => {
  assert.deepEqual([...encodeCommand(0x1234, 0xf6)], [4, 0, 0x34, 0x12, 1, 0xf6]);
  const device = new FakeBrick();
  assert.deepEqual(await new Ev3Recovery(device).identify(), { hardware: 0x42, firmware: 0x109 });
});

test("writes sequential 128 KiB blocks and restarts only after all chunks are acknowledged", async () => {
  const device = new FakeBrick();
  const bytes = firmware();
  const stages = [];
  await new Ev3Recovery(device).flash("firmware.bin", bytes, (...stage) => stages.push(stage));
  const writes = [];
  const chunks = [];
  for (const command of device.commands) {
    if (command[5] === 0xf0) {
      const view = new DataView(command.buffer);
      writes.push([view.getUint32(6, true), view.getUint32(10, true)]);
    }
    if (command[5] === 0xf2) {
      assert.ok(command.length <= 1024);
      chunks.push(command.subarray(6));
    }
  }
  assert.deepEqual(writes, [[0, BLOCK_SIZE], [BLOCK_SIZE, 1200]]);
  assert.deepEqual(Buffer.concat(chunks), Buffer.from(bytes));
  assert.equal(device.commands.at(-1)[5], 0xf4);
  assert.deepEqual(stages.at(-1), ["Rebooting EV3", bytes.length, bytes.length]);
});

test("an update error stops further writes and reboot", async () => {
  const device = new FakeBrick(0xf2);
  await assert.rejects(new Ev3Recovery(device).flash("firmware.bin", firmware()), /update error/);
  assert.deepEqual(device.commands.map(command => command[5]), [0xf6, 0xf0, 0xf2]);
});

test("rejects unsupported firmware before sending a command", async () => {
  const device = new FakeBrick();
  const disk = firmware();
  disk.set([0x55, 0xaa], 510);
  await assert.rejects(new Ev3Recovery(device).flash("disk.bin", disk), /recovery image/);
  assert.throws(() => validateImage("ev3dev.img", firmware()), /\.bin/);
  assert.throws(() => validateImage("truncated.bin", new Uint8Array(1024)), /between/);
  assert.equal(device.commands.length, 0);
});

test("the published COMODO artifact matches its manifest and firmware layout", async () => {
  const { readFile } = await import("node:fs/promises");
  const { verifyFirmware } = await import("../flasher/firmware.mjs");
  const folder = new URL("../flasher/firmware/", import.meta.url);
  const metadata = JSON.parse(await readFile(new URL("manifest.json", folder), "utf8"));
  const bytes = await readFile(new URL("comodo-ev3.bin", folder));

  await verifyFirmware(metadata, bytes);
  assert.equal(bytes.readUInt32BE(0x40000), 0xd00dfeed);
  assert.equal(bytes.readUInt32BE(0x50000), 0x27051956);
  assert.equal(bytes.readUInt32BE(0x50010), 0xc0008000);
  assert.equal(bytes.toString("ascii", 0x450000, 0x450004), "hsqs");

  bytes[0x450004] ^= 1;
  await assert.rejects(verifyFirmware(metadata, bytes), /SHA-256/);
});

test("the standalone official Pybricks image is also embedded without overlap", async () => {
  const { readFile } = await import("node:fs/promises");
  const { verifyFirmware } = await import("../flasher/firmware.mjs");
  const directory = new URL("../flasher/firmware/", import.meta.url);
  const metadata = JSON.parse(await readFile(new URL("pybricks-ev3.json", directory), "utf8"));
  const official = await readFile(new URL("pybricks-ev3.bin", directory));
  await verifyFirmware(metadata, official, "pybricks");
  const comodo = await readFile(new URL("comodo-ev3.bin", directory));
  const payload = official.subarray(0x50000);
  assert.deepEqual(comodo.subarray(0xe60000, 0xe60000 + payload.length), payload);
  assert.ok(comodo.subarray(0xa00000, 0xac0000).every(byte => byte === 255));
  await assert.rejects(verifyFirmware(metadata, official), /metadata/);
});
