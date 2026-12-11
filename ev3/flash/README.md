# COMODO for EV3 internal flash

This image boots a read-only BusyBox root filesystem and ev3dev Linux kernel from the EV3's onboard SPI flash. It uses U-Boot's standard EV3 layout with the device tree at `0x40000`, ARM kernel at `0x50000`, and SquashFS at `0x450000`. The factory EEPROM update program is separate from the SPI flash. [U-Boot EV3 flash layout](https://android.googlesource.com/platform/external/u-boot/%2B/85456d35639a7a126d820f7db5801b1f837502bb/bl33/v2019/board/lego/ev3/README)

- The onboard build supports local EV3 outputs A–D with the COMODO motor protocol and a 750 ms per-output lease.
- The companion still supplies BLE app profiles. The internal-flash Bluetooth relay can route up to four simultaneous NXT sessions through the EV3. The original LEGO EV3 app runtime still requires the microSD compatibility mode or restoring stock firmware.
- The firmware exposes its motor endpoint on the physical USB network only. It has no SSH login or persistent user-project storage.

## Install and connect

1. Download your stock LEGO EV3 firmware from [LEGO's EV3 firmware page](https://education.lego.com/en-gb/product-resources/mindstorms-ev3/downloads/firmware-update/?domainredir=lego.com) and keep it for recovery. Back up files stored on the brick.
2. Shut down the brick, remove the microSD card, and connect the mini-USB cable. Hold Right while turning the EV3 on with Center until it displays “Updating…”.
3. In desktop Chrome or Edge, open the [COMODO USB Flasher](https://cs-453453.github.io/COMODO/), connect the EV3 in update mode, and choose **Install COMODO**. The page checks the bundled binary's SHA-256 before sending any flash commands.
4. After reboot, the EV3 should expose a USB Ethernet adapter at `192.168.77.1`. If the host does not get an address automatically, assign `192.168.77.2/24` to the USB Ethernet interface with no gateway. The firmware listens on TCP port `16230` on that interface.
5. To use an app profile, connect the EV3 through USB to the Linux companion and run the gateway from the repository root. Set `--profile boost` or `--profile spike` for the experimental app modes.

   ```sh
   .venv/bin/python gateway.py --ev3-host 192.168.77.1 --ev3-port 16230
   ```

## Pybricks

Hold **Left** while turning on the EV3 to boot the Pybricks 4.1.3 payload bundled with COMODO. Release Left once the Pybricks screen appears. Use [Pybricks Code](https://code.pybricks.com/) to connect. Power on normally to boot COMODO again. Embedded Pybricks uses its own flash storage region. Installing firmware again can erase programs.

Choose **Install official Pybricks 4.1.3** in the flasher for the unmodified standalone EV3 image. It replaces the COMODO bootloader and boots straight into Pybricks. Both installs use the [official EV3 release](https://github.com/pybricks/pybricks-micropython/releases/tag/v4.1.3). The upstream [license notice](../../flasher/firmware/pybricks-ev3-license.txt) ships with the binary.

## Route one or more NXTs through the EV3

The EV3 pairs as a Bluetooth Classic controller. Connect an [EV3-compatible 3.3 V serial adapter](https://www.ev3dev.org/docs/kernel-hackers-notebook/ev3-uart/) to sensor port 1 and open a terminal at 115200 baud, 8N1. The serial console starts `bluetoothctl`. Enable Bluetooth and visibility on each NXT, then run `agent KeyboardOnly`, `default-agent`, and `scan on` in the console. Pair each NXT with `pair 00:16:53:XX:XX:XX` using the same PIN entered on the brick. Pairing records are kept in RAM and must be renewed after reboot.

For each paired NXT, pass its Bluetooth address to a gateway process on the USB Ethernet host. To advertise several BLE profiles at the same time, use separate supported BLE adapters. The EV3’s local motor endpoint stays available on port 16230.

```sh
.venv/bin/python gateway.py --nxt 00:16:53:12:34:56 --ev3-relay 192.168.77.1 --name COMODO-NXT1
```

The relay accepts one session per NXT and up to four concurrent NXT sessions. Actual radio connection capacity, pairing, and operation on an EV3 and NXTs need physical testing.

## Restore stock firmware

Enter update mode again. Choose **Restore original LEGO firmware** in the flasher and select the stock `.bin` for your EV3. You can also use the [official LEGO EV3 Device Manager](https://ev3manager.education.lego.com/). Keep the brick powered and connected until it restarts.

## Rebuild

Run on Debian 12 Linux with network access and these build dependencies:

```sh
sudo apt-get install gcc libc6-dev-armel-cross gcc-arm-linux-gnueabi binutils-arm-linux-gnueabi \
  make bc bison flex libssl-dev libelf-dev curl ca-certificates xz-utils squashfs-tools \
  u-boot-tools device-tree-compiler python3 cpio
sudo dpkg --add-architecture armel
sudo apt-get update
mkdir -p build-ev3
(cd build-ev3 && apt-get download busybox-static:armel)
./ev3/flash/get-bluetooth.sh build-ev3
./ev3/flash/build-platform.sh build-ev3
./ev3/flash/build-image.sh build-ev3 build-ev3/firmware
```

The builder enforces each component's flash boundary and verifies the ARM uImage's header and payload CRCs. The output directory contains the raw recovery image and its SHA-256 manifest. Copy both files to `flasher/firmware/` to publish a new image. The firmware uses the [pinned ev3dev kernel](https://github.com/ev3dev/ev3-kernel/tree/b8e704fe9ed45fcc34a6e5658078bfc5a923fb8d), [pinned LEGO motor drivers](https://github.com/ev3dev/lego-linux-drivers/tree/c768f33667c4220fbb3163143de61ebcd3e1e424), [U-Boot v2021.07](https://github.com/u-boot/u-boot/tree/v2021.07), [Debian BusyBox](https://sources.debian.org/src/busybox/1%3A1.35.0-4%2Bdeb12u1/) and [Debian glibc](https://tracker.debian.org/pkg/glibc). Each upstream component carries its own license. The local kernel configuration changes and image assembly are in the scripts above.

Use `python3 ev3/flash/test-motors.py arm-linux-gnueabi-gcc qemu-arm` to run the cross-compiled motor service against a mock motor filesystem. Linux kernel boot, the Left-button boot selection, USB enumeration, and Bluetooth pairing require a physical EV3 for verification.
