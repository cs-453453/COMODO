// EV3 USB recovery protocol. Reference: Pybricks Code, firmware/sagas.ts.
export const EV3_BOOT = { vendorId: 0x0694, productId: 0x0006 };
export const NXT_BOOT = { vendorId: 0x03eb, productId: 0x6124 };
export const BLOCK_SIZE = 128 * 1024;
const PAYLOAD_SIZE = 1018;
const MAX_IMAGE_BYTES = 16 * 1024 * 1024;
const ERASE_AND_DOWNLOAD = 0xf0;
const DOWNLOAD_DATA = 0xf2;
const START_APP = 0xf4;
const GET_VERSION = 0xf6;

export function validateImage(name, bytes) {
  if (!/\.bin$/i.test(name)) throw new Error("Choose an EV3 internal-flash .bin file.");
  if (bytes.length < BLOCK_SIZE || bytes.length > MAX_IMAGE_BYTES) {
    throw new Error("The EV3 firmware must be between 128 KiB and 16 MiB.");
  }
  const header = bytes.subarray(0, 512);
  const zip = header[0] === 0x50 && header[1] === 0x4b && header[2] === 3 && header[3] === 4;
  const gzip = header[0] === 0x1f && header[1] === 0x8b;
  const disk = header[510] === 0x55 && header[511] === 0xaa;
  const fs = bytes[1080] === 0x53 && bytes[1081] === 0xef;
  const elf = header[0] === 0x7f && header[1] === 0x45 && header[2] === 0x4c && header[3] === 0x46;
  if (zip || gzip || disk || fs || elf || header.every(byte => byte === 0 || byte === 255)) {
    throw new Error("This file does not look like an EV3 USB recovery image.");
  }
  return bytes;
}

export function encodeCommand(sequence, command, payload = new Uint8Array()) {
  const buffer = new Uint8Array(payload.length + 6);
  const view = new DataView(buffer.buffer);
  view.setUint16(0, buffer.length - 2, true);
  view.setUint16(2, sequence, true);
  buffer.set([1, command], 4);
  buffer.set(payload, 6);
  return buffer;
}

export class Ev3Recovery {
  constructor(device) {
    if (device.vendorId !== EV3_BOOT.vendorId || device.productId !== EV3_BOOT.productId) {
      throw new Error("Select an EV3 in firmware update mode.");
    }
    this.device = device;
    this.sequence = 0;
  }

  async command(command, payload, timeout = 5000) {
    const sequence = this.sequence++ & 0xffff;
    let timer;
    let receive;
    try {
      const reply = new Promise((resolve, reject) => {
        receive = ({ data, reportId }) => {
          if (reportId !== 0 || data.byteLength < 6 || data.getUint16(2, true) !== sequence) return;
          const end = data.getUint16(0, true) + 2;
          if (data.getUint8(5) !== command || end > data.byteLength) {
            reject(new Error("The EV3 returned an invalid reply."));
          } else if (data.getUint8(4) !== 3) {
            reject(new Error("The EV3 did not acknowledge the command. Try a USB 2.0 port or hub."));
          } else if (end < 7 || (command !== GET_VERSION && data.getUint8(6) !== 0)) {
            reject(new Error("The EV3 reported a firmware update error."));
          } else {
            resolve(new DataView(data.buffer, data.byteOffset + 6, end - 6));
          }
        };
        this.device.addEventListener("inputreport", receive);
        timer = setTimeout(() => reject(new Error("Timed out waiting for the EV3.")), timeout);
      });
      const send = Promise.resolve().then(() => this.device.sendReport(0, encodeCommand(sequence, command, payload)));
      const [, result] = await Promise.all([send, reply]);
      return result;
    } finally {
      clearTimeout(timer);
      this.device.removeEventListener("inputreport", receive);
    }
  }

  async identify() {
    const version = await this.command(GET_VERSION);
    if (version.byteLength < 4) throw new Error("The EV3 version reply was incomplete.");
    return { hardware: version.getUint16(0), firmware: version.getUint16(2) };
  }

  async flash(name, bytes, progress = () => {}) {
    validateImage(name, bytes);
    await this.identify();
    for (let offset = 0; offset < bytes.length; offset += BLOCK_SIZE) {
      const block = bytes.subarray(offset, offset + BLOCK_SIZE);
      const parameters = new Uint8Array(8);
      const view = new DataView(parameters.buffer);
      view.setUint32(0, offset, true);
      view.setUint32(4, block.length, true);
      progress("Preparing flash", offset, bytes.length);
      await this.command(ERASE_AND_DOWNLOAD, parameters, 20000);
      for (let start = 0; start < block.length; start += PAYLOAD_SIZE) {
        const chunk = block.subarray(start, start + PAYLOAD_SIZE);
        await this.command(DOWNLOAD_DATA, chunk);
        progress("Writing firmware", offset + start + chunk.length, bytes.length);
      }
    }
    progress("Rebooting EV3", bytes.length, bytes.length);
    await this.command(START_APP);
  }
}
