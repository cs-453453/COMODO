import { validateImage } from "./ev3.mjs";

export const COMODO_FILENAME = "comodo-ev3.bin";

export async function verifyFirmware(manifest, bytes, subtle = crypto.subtle) {
  if (manifest.model !== "ev3" || manifest.file !== COMODO_FILENAME
      || manifest.size !== bytes.length || bytes.length !== 0xe60000
      || !/^[0-9a-f]{64}$/.test(manifest.sha256)) {
    throw new Error("The COMODO firmware metadata is invalid.");
  }
  const digest = new Uint8Array(await subtle.digest("SHA-256", bytes));
  const actual = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
  if (actual !== manifest.sha256) throw new Error("COMODO firmware failed its SHA-256 check.");
  return validateImage(COMODO_FILENAME, bytes);
}

export async function downloadFirmware() {
  const metadata = await fetch("./firmware/manifest.json", { cache: "reload" });
  if (!metadata.ok) throw new Error("Could not load the COMODO firmware manifest.");
  const manifest = await metadata.json();
  const response = await fetch(`./firmware/${COMODO_FILENAME}?sha256=${encodeURIComponent(manifest.sha256)}`);
  if (!response.ok) throw new Error("Could not download the COMODO firmware.");
  const bytes = await verifyFirmware(manifest, new Uint8Array(await response.arrayBuffer()));
  return { name: COMODO_FILENAME, bytes };
}
