import { EV3_BOOT, NXT_BOOT, Ev3Recovery, validateImage } from "./ev3.mjs";

const byId = id => document.getElementById(id);
const model = byId("brick");
const file = byId("image");
const confirm = byId("confirm");
const connect = byId("connect");
const disconnect = byId("disconnect");
const flash = byId("flash");
const progress = byId("progress");
let connected;
let recovery;
let image;
let loading = false;
let busy = false;
let lastPercent = -1;

const isEv3 = () => model.value === "ev3";
const restoring = () => document.querySelector("input[name=mode]:checked").value === "restore";
const report = message => { byId("status").textContent = message; };

function render() {
  byId("ev3-instructions").hidden = !isEv3();
  byId("nxt-instructions").hidden = isEv3();
  byId("firmware").hidden = !isEv3();
  byId("restore-help").hidden = !restoring();
  byId("custom-help").hidden = restoring();
  flash.textContent = restoring() ? "Restore LEGO firmware" : "Flash EV3 firmware";
  connect.textContent = isEv3() ? "Connect EV3" : "Detect NXT";
  model.disabled = busy || Boolean(connected);
  disconnect.disabled = busy || !connected;
  connect.disabled = busy || Boolean(connected);
  byId("modes").disabled = busy;
  file.disabled = busy;
  confirm.disabled = busy;
  flash.disabled = busy || loading || !recovery || !image || !confirm.checked;
}

async function closeDevice() {
  const device = connected;
  recovery = undefined;
  connected = undefined;
  if (device?.opened) await device.close();
}

model.addEventListener("change", () => {
  report("No brick connected.");
  render();
});
byId("modes").addEventListener("change", () => {
  confirm.checked = false;
  render();
});
confirm.addEventListener("change", render);

file.addEventListener("change", async () => {
  const selected = file.files[0];
  image = undefined;
  confirm.checked = false;
  loading = Boolean(selected);
  const detail = byId("detail");
  detail.textContent = loading ? "Checking file…" : "";
  render();
  if (!selected) return;
  try {
    if (selected.size > 16 * 1024 * 1024) throw new Error("The file exceeds the EV3 flash capacity.");
    const bytes = validateImage(selected.name, new Uint8Array(await selected.arrayBuffer()));
    if (file.files[0] !== selected) return;
    image = { name: selected.name, bytes };
    detail.textContent = `${selected.name} · ${bytes.length.toLocaleString()} bytes`;
  } catch (error) {
    if (file.files[0] === selected) detail.textContent = error.message;
  } finally {
    if (file.files[0] === selected) {
      loading = false;
      render();
    }
  }
});

connect.addEventListener("click", async () => {
  busy = true;
  progress.hidden = true;
  render();
  try {
    if (isEv3()) {
      if (!navigator.hid) throw new Error("EV3 firmware recovery requires WebHID in desktop Chrome or Edge.");
      const devices = await navigator.hid.requestDevice({ filters: [EV3_BOOT] });
      if (devices.length !== 1) throw new Error("Select one EV3 in firmware update mode.");
      connected = devices[0];
      await connected.open();
      const candidate = new Ev3Recovery(connected);
      const version = await candidate.identify();
      recovery = candidate;
      report(`EV3 connected in update mode. Hardware ID ${version.hardware}, firmware ID ${version.firmware}.`);
    } else {
      if (!navigator.usb) throw new Error("NXT detection requires WebUSB in desktop Chrome or Edge.");
      connected = await navigator.usb.requestDevice({ filters: [NXT_BOOT] });
      report("An Atmel SAM-BA USB device is visible. Use the LEGO NXT updater to restore firmware.");
    }
  } catch (error) {
    await closeDevice().catch(() => {});
    report(error.name === "NotFoundError" ? "No brick was selected." : error.message);
  } finally {
    busy = false;
    render();
  }
});

disconnect.addEventListener("click", async () => {
  try {
    await closeDevice();
    report("No brick connected.");
  } catch (error) {
    report(error.message);
  }
  render();
});

flash.addEventListener("click", async () => {
  if (!recovery || !image || !confirm.checked || busy) return;
  const operation = restoring() ? "Restore" : "Flash";
  if (!window.confirm(`${operation} ${image.name} to the EV3’s internal flash?`)) return;
  busy = true;
  progress.hidden = false;
  progress.value = 0;
  lastPercent = -1;
  render();
  try {
    await recovery.flash(image.name, image.bytes, (stage, completed, total) => {
      const percent = Math.floor(completed / total * 100);
      if (percent !== lastPercent || stage === "Rebooting EV3") {
        progress.value = percent;
        lastPercent = percent;
        report(`${stage} · ${percent}%`);
      }
    });
    report("Firmware transfer finished. Wait for the EV3 to boot and check the installed version.");
  } catch (error) {
    report(`${error.message} If the EV3 stays in update mode, reconnect and restore an original LEGO image.`);
  } finally {
    await closeDevice().catch(() => {});
    confirm.checked = false;
    busy = false;
    render();
  }
});

for (const api of [navigator.hid, navigator.usb]) {
  api?.addEventListener("disconnect", event => {
    if (event.device !== connected || busy) return;
    connected = undefined;
    recovery = undefined;
    report("Brick disconnected.");
    render();
  });
}

render();
