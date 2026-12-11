# COMODO for MINDSTORMS

COMODO adds an experimental Powered Up motor bridge to the LEGO MINDSTORMS EV3 and NXT. The EV3 build layers a motor service onto an ev3dev microSD image. The EV3 can control its own motors and bridge multiple NXTs over Bluetooth Classic while running from the card. The EV3 can launch an optional MINDSTORMS runtime from the same card. A Linux companion provides experimental Powered Up City Hub, BOOST Move Hub and SPIKE App 3 Prime BLE profiles. Each profile can map two motor outputs across the EV3 and its paired NXTs.

| App or workflow | EV3 | NXT |
| --- | --- | --- |
| Powered Up | Experimental two-motor profile through the Linux companion | Same bridge through the EV3 or directly through the companion |
| MINDSTORMS EV3 Home, EV3 Lab, EV3 Programming, EV3 Classroom | Optional same-card LMS2012 runtime. Verify the app and transport on hardware. | LEGO documents limited NXT support in EV3 Lab. |
| MINDSTORMS NXT 2.0 / NXT-G | Unsupported | Use the official NXT software and firmware. |
| SPIKE App 3 Prime | Experimental BLE identity, Python text upload, console output and two motors | Same profile through the bridge |
| BOOST | Experimental Move Hub discovery and direct motor control. LEGO now distributes BOOST activities in Powered Up. | Same profile through the bridge |
| SPIKE Essential, Robot Inventor, Control+ | Unsupported | Unsupported |

App discovery, BLE registration, motor behavior on real bricks, and first boot of the EV3 image still require hardware validation. The City and BOOST profiles handle basic motor discovery and signed direct power. The SPIKE profile adds bounded Python text uploads. Sensor reporting, encoder feedback and app-driven firmware updates are outside these profiles. It uses a short motor lease, so sustained movement requires repeated commands. Some Powered Up controls send power only on change and will stop after a short pulse.

## Direct USB flashing and stock recovery

The [browser flasher](flasher/index.html) writes a bootloader-ready EV3 `.bin` to internal flash over USB using WebHID. Use desktop Chrome or Edge and an HTTPS or localhost origin. It can restore a stock LEGO EV3 image that you select locally. See the [LEGO firmware download and update instructions](https://education.lego.com/en-gb/product-resources/mindstorms-ev3/downloads/firmware-update/?domainredir=lego.com). For NXT, the page detects a SAM-BA USB device with WebUSB and links to the LEGO NXT 2.0 updater for restoration.

**COMODO’s current EV3 build is an ev3dev microSD image.** There is no COMODO internal-flash image in this repository. The flasher rejects microSD images and requires a separate compatible EV3 `.bin`. Flashing can overwrite programs stored on the brick. Back them up first, keep the brick powered, and verify the firmware version after boot.

Preview locally with `python3 -m http.server --bind 127.0.0.1 --directory flasher 8000`, then open [localhost:8000](http://localhost:8000). Run `node --test tests/flasher.test.mjs` for the simulated transfer checks. The bundled GitHub Actions workflow deploys only the static flasher to GitHub Pages when Pages uses **GitHub Actions** as its source.

## EV3 microSD

1. Get the **ev3dev Stretch EV3 generic** image from the [ev3dev downloads page](https://www.ev3dev.org/downloads/) and extract the ZIP. Use the extracted raw image as the base.
2. On Linux with standard GNU utilities, util-linux and udev, build a new image. The script expects the EV3 image's ext4 root filesystem in partition 2.

   ```sh
   sudo ./ev3/build-image.sh ev3dev-base.img comodo-ev3.img
   ```

3. Write the new image to a microSD or microSDHC card using an image writer. This erases the card. Insert it with the EV3 powered off and boot. Connect to the EV3 using [ev3dev networking](https://www.ev3dev.org/docs/networking/), then check `systemctl status comodo` over SSH.
4. From the Linux companion, forward the EV3's loopback motor endpoint over SSH.

   ```sh
   ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:16230:127.0.0.1:16230 robot@ev3dev.local
   ```

   Replace `ev3dev.local` with the brick's address where needed. Set a unique password or use an SSH key for the EV3. This is a legacy Debian image, so keep it on a trusted local network.

To apply the same firmware overlay to an existing ev3dev Stretch card, mount its root partition on Linux and run `sudo ./ev3/install-overlay.sh /path/to/mounted/root`. The following EV3 app mode keeps the card inserted.

## MINDSTORMS EV3 apps from the same card

COMODO installs `comodo-ev3-apps` as a launcher. The EV3-side prerequisite is the EV3 armel build of [ev3dev lms2012-compat](https://github.com/ev3dev/lms2012-compat) for Stretch, including its runtime data. Install or build it using that project’s instructions. The launcher uses the installed `lms2012` executable. The image builder does not bundle the VM or its data.

With the COMODO microSD booted, select the upstream compatibility device tree on that card and reboot **with the card inserted**. This is the one-time setup from the lms2012-compat project.

```sh
sudo FK_MACHINE="LEGO MINDSTORMS EV3 + lms2012-compat" flash-kernel
sudo reboot
```

From an SSH session over a network connection independent of the app's USB connection, run:

```sh
sudo /usr/local/sbin/comodo-ev3-apps
```

The launcher runs the legacy VM in the foreground, pausing COMODO’s motor router and Brickman while the VM owns the EV3 devices. When the VM exits, it restarts each service that was active. The SD card stays mounted throughout. Test app discovery over USB before testing Bluetooth. If the compatibility device tree interferes with COMODO’s normal motor routing after you exit the VM, select the standard card device tree with `sudo FK_MACHINE="LEGO MINDSTORMS EV3" flash-kernel` and reboot from the same card. The compatibility runtime and individual app versions still need physical validation.

## Pair multiple NXTs with the EV3

Boot COMODO from microSD. Enable Bluetooth and pair each NXT with the **EV3** using Brickman. Record the Bluetooth address of each paired brick. On the EV3, create `/etc/comodo/nxts.json` with one entry per brick. Use distinct ports and replace the example addresses.

```json
[
  {"port": 16231, "address": "AA:BB:CC:DD:EE:01"},
  {"port": 16232, "address": "AA:BB:CC:DD:EE:02", "channel": 1}
]
```

Restart the router with `sudo systemctl restart comodo` and check `journalctl -u comodo -b`. The EV3's own endpoint is always port 16230. Each NXT gets a separate loopback TCP endpoint. The EV3 opens the Bluetooth link when it receives the first command for that NXT. An unavailable NXT does not block the other endpoints.

Forward the ports you need to the companion. For two NXTs and the EV3:

```sh
ssh -NT -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:16230:127.0.0.1:16230 \
  -L 127.0.0.1:16231:127.0.0.1:16231 \
  -L 127.0.0.1:16232:127.0.0.1:16232 robot@ev3dev.local
```

For local EV3 programs, the endpoint protocol is a TCP connection to the selected loopback port. Send a line in the form `<output-number> <signed-power>\n` and read `OK\n` or `ERR\n`. Outputs are numbered from 0 (A) and are limited to A–D on the EV3 and A–C on an NXT. Power ranges from -100 to 100. Each endpoint accepts one controller at a time. Refresh each moving output within 750 ms, send power 0 to stop it, and close the connection when finished. The router also stops its outputs when the controller disconnects. An EV3 program can run alongside the router if it uses different motor outputs.

## Linux companion

Use a Linux machine with BlueZ, Python 3.8 or later, and a Bluetooth adapter that supports BLE peripheral advertising. For direct NXT mode, use an adapter with Bluetooth Classic RFCOMM support and pair the NXT with the companion using the Linux Bluetooth settings. With EV3 routing, pair the NXTs with the EV3 instead. The NXT has no microSD slot or boot path, and the bridge needs no firmware flash.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# EV3, with the SSH tunnel already running
.venv/bin/python gateway.py --ev3-port 16230
# Both hub outputs go to the first NXT through the EV3
.venv/bin/python gateway.py --ev3-port 16231 --name COMODO-NXT1
# Hub A goes to EV3 output A, hub B to the second NXT's output A
.venv/bin/python gateway.py --ev3-port 16230 --motor-a 0 \
  --port-b-endpoint 16232 --motor-b 0 --name COMODO-MIX
# Or connect the companion directly to a paired NXT
.venv/bin/python gateway.py --nxt AA:BB:CC:DD:EE:FF
```

Use `--adapter hci1` if needed. For NXT, `--channel` defaults to RFCOMM channel 1. Each Powered Up session sees one two-port profile. You can map those two ports across bricks as shown above. A second profile can use another BLE adapter and distinct TCP endpoints. Routing on the EV3 itself does not have the profile’s two-port limit. Open Powered Up and try finding the advertised `COMODO` hub without installing any firmware update. Start with an unloaded motor on output A and low power. The BLE peripheral accepts nearby connections without pairing, so start it only during a test and stop it with Ctrl+C when done. The motor lease and NXT tachometer limit reduce motion after connection loss. Keep the mechanism clear during tests and disconnect motor power if a motor fails to stop.

## BOOST and SPIKE profiles

Keep COMODO booted and the SSH forwarding running. Start one profile per BLE adapter.

```sh
# BOOST Move Hub profile
.venv/bin/python gateway.py --ev3-port 16230 --profile boost --name COMODO-BOOST
# SPIKE App 3 Prime profile
.venv/bin/python gateway.py --ev3-port 16230 --profile spike --name COMODO-SPIKE
```

LEGO moved BOOST interactive content to [Powered Up](https://www.lego.com/en-us/service/help-topics/article/all-about-lego-boost). In Powered Up, select a BOOST activity and look for COMODO-BOOST. The profile identifies as a Move Hub and implements direct power for outputs A and B, including the paired output. Activities requiring the Move Hub tilt sensor, the color/distance sensor, an external motor, or position commands remain outside this profile. A previously installed BOOST app still needs separate testing.

For SPIKE, select a Prime Python project in App 3 and use Bluetooth. The SPIKE profile implements the [published Prime protocol](https://lego.github.io/spike-prime-docs/) for discovery, upload, start, stop, and console output. Only a small Python text subset runs. It supports a literal `print`, `motor.set_duty_cycle` and `motor.stop` on ports A and B, and `await runloop.sleep_ms` inside `async def main()`. Program slots are held in memory. Word blocks, compiled programs, SPIKE Essential, and sensor or position APIs remain unsupported.

```python
import motor
import runloop
from hub import port

async def main():
    motor.set_duty_cycle(port.A, 1500)
    await runloop.sleep_ms(250)
    motor.stop(port.A)
    print("COMODO finished")

runloop.run(main())
```

## Verification

```sh
python3 -m unittest discover -s tests -v
```

Host tests exercise LWP3 discovery and power commands, the EV3 endpoint with a simulated motor, and independent routing and disconnect cleanup across two simulated NXT links and the EV3. For hardware acceptance, verify the EV3 boots from the card, that the optional LMS2012 runtime starts and restores the services afterward, and then exercise BLE discovery, low-power motion in both directions, and stopping on disconnect on each brick. Test the BOOST activity and SPIKE text upload in the actual apps. With the EV3 and two NXTs connected, turn one NXT off and confirm that local EV3 and other NXT commands still work. Record the exact app, phone OS, BlueZ version and brick firmware before marking an app supported.

Protocol and hardware references are the [LEGO Wireless Protocol](https://lego.github.io/lego-ble-wireless-protocol-docs/), [LEGO's EV3/NXT compatibility notes](https://education.lego.com/en-gb/product-resources/mindstorms-ev3/teacher-resources/nxt-compatibility/), [LEGO's EV3 app downloads](https://education.lego.com/en-us/downloads/mindstorms-ev3/software/) and the [LEGO NXT Hardware Developer Kit](https://www.csd.uoc.gr/~hy428/reading/lego_nxt_hw_dev_kit.pdf).
