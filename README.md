# COMODO for MINDSTORMS

COMODO adds an experimental Powered Up motor bridge to the LEGO MINDSTORMS EV3 and NXT. The EV3 build layers a motor service onto an ev3dev microSD image. The NXT uses its existing firmware and Bluetooth Classic connection. Both use a Linux companion to advertise a two-port Powered Up City Hub profile over BLE.

| App or workflow | EV3 | NXT |
| --- | --- | --- |
| Powered Up | Experimental two-motor profile through the Linux companion | Same bridge over NXT Bluetooth Classic |
| MINDSTORMS EV3 Home, EV3 Lab, EV3 Programming, EV3 Classroom | Use the official EV3 firmware by booting with the card removed. App and firmware versions must match. | LEGO documents limited NXT support in EV3 Lab. |
| MINDSTORMS NXT 2.0 / NXT-G | Unsupported | Use the official NXT software and firmware. |
| Robot Inventor, SPIKE, BOOST and Control+ workflows | Outside the implemented profile | Outside the implemented profile |

App discovery, BLE registration, motor behavior on real bricks, and first boot of the EV3 image still require hardware validation. The bridge handles hub-property queries, basic motor attachment announcements, and signed direct-power commands. It has no sensor reporting, encoder feedback, program upload, firmware updates, or set-specific profiles. It uses a short motor lease, so sustained movement requires repeated commands. Some Powered Up controls send power only on change and will stop after a short pulse.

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

To apply the same firmware overlay to an existing ev3dev Stretch card, mount its root partition on Linux and run `sudo ./ev3/install-overlay.sh /path/to/mounted/root`. To return to the EV3's internal firmware, shut down the brick and remove the card.

## Linux companion

Use a Linux machine with BlueZ, Python 3.8 or later, and a Bluetooth adapter that supports BLE peripheral advertising. For the NXT, also use an adapter with Bluetooth Classic RFCOMM support and pair the NXT with the companion using the Linux Bluetooth settings. The NXT has no microSD slot or boot path, and the bridge needs no firmware flash.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# EV3, with the SSH tunnel already running
.venv/bin/python gateway.py --ev3-port 16230
# Or NXT, using the paired brick address
.venv/bin/python gateway.py --nxt AA:BB:CC:DD:EE:FF
```

Use `--adapter hci1` if needed. For NXT, `--channel` defaults to RFCOMM channel 1. Run one target at a time. Open Powered Up and try finding the advertised `COMODO` hub without installing any firmware update. Start with an unloaded motor on output A and low power. The BLE peripheral accepts nearby connections without pairing, so start it only during a test and stop it with Ctrl+C when done. The motor lease and NXT tachometer limit reduce motion after connection loss. Keep the mechanism clear during tests and disconnect motor power if a motor fails to stop.

## Verification

```sh
python3 -m unittest discover -s tests -v
```

Host tests exercise LWP3 packet handling and the EV3 endpoint with a simulated motor. For hardware acceptance, verify that the EV3 boots from the card and reverts to its stock firmware after removal, then exercise discovery, low-power motion in both directions, and stopping on disconnect on each brick. Record the exact app, phone OS, BlueZ version and brick firmware before marking an app supported.

Protocol and hardware references are the [LEGO Wireless Protocol](https://lego.github.io/lego-ble-wireless-protocol-docs/), [LEGO's EV3/NXT compatibility notes](https://education.lego.com/en-gb/product-resources/mindstorms-ev3/teacher-resources/nxt-compatibility/), [LEGO's EV3 app downloads](https://education.lego.com/en-us/downloads/mindstorms-ev3/software/) and the [LEGO NXT Hardware Developer Kit](https://www.csd.uoc.gr/~hy428/reading/lego_nxt_hw_dev_kit.pdf).
