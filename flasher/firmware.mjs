import { validateImage } from "./ev3.mjs";

const firmware = {
  install: { manifest: "manifest.json", file: "comodo-ev3.bin", size: 0xf20000 },
  pybricks: { manifest: "pybricks-ev3.json", file: "pybricks-ev3.bin", size: 0x100000 },
};

export async function verifyFirmware(manifest, bytes, choice = "install", subtle = crypto.subtle) {
  const selected = firmware[choice];
  if (!selected || manifest.model !== "ev3" || manifest.file !== selected.file
      || manifest.size !== selected.size || bytes.length !== selected.size
      || !/^[0-9a-f]{64}$/.test(manifest.sha256)) {
    throw new Error("The EV3 firmware metadata is invalid.");
  }
  const digest = new Uint8Array(await subtle.digest("SHA-256", bytes));
  const actual = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
  if (actual !== manifest.sha256) throw new Error("The firmware failed its SHA-256 check.");
  return validateImage(selected.file, bytes);
}

export async function downloadFirmware(choice) {
  const selected = firmware[choice];
  if (!selected) throw new Error("Select a hosted EV3 firmware.");
  const metadata = await fetch(`./firmware/${selected.manifest}`, { cache: "reload" });
  if (!metadata.ok) throw new Error("Could not load the EV3 firmware manifest.");
  const manifest = await metadata.json();
  const response = await fetch(`./firmware/${selected.file}?sha256=${encodeURIComponent(manifest.sha256)}`);
  if (!response.ok) throw new Error("Could not download the EV3 firmware.");
  const bytes = await verifyFirmware(manifest, new Uint8Array(await response.arrayBuffer()), choice);
  return { name: selected.file, bytes };
}
