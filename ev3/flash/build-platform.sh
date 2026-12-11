#!/bin/sh
# Run on Linux with the build dependencies listed in README.md.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=${1:?Pass a build directory}
mkdir -p "$out"
cd "$out"
out=$PWD
jobs=${JOBS:-4}
kernel=b8e704fe9ed45fcc34a6e5658078bfc5a923fb8d
drivers=c768f33667c4220fbb3163143de61ebcd3e1e424
boot=v2021.07

extract() {
    directory=$1
    url=$2
    if [ ! -d "$directory" ]; then
        curl --retry 3 -fLsS "$url" -o "$directory.tar.gz"
        mkdir "$directory.unpack"
        tar -xzf "$directory.tar.gz" -C "$directory.unpack" --strip-components=1
        mv "$directory.unpack" "$directory"
    fi
}

build_kernel() {
    extract kernel "https://codeload.github.com/ev3dev/ev3-kernel/tar.gz/$kernel"
    (
        cd kernel/drivers
        # The archive contains an empty submodule directory.
        [ ! -d lego ] || [ -e lego/Kconfig ] || rmdir lego
        extract lego "https://codeload.github.com/ev3dev/lego-linux-drivers/tar.gz/$drivers"
    )
    cd kernel
    export ARCH=arm CROSS_COMPILE=arm-linux-gnueabi-
    make ev3dev_defconfig
    scripts/config -e BLK_DEV_RAM -d ARM_APPENDED_DTB --set-val BLK_DEV_RAM_SIZE 32768 \
        -d USB_MASS_STORAGE -d USB_G_SERIAL -d USB_MIDI_GADGET -d USB_CDC_COMPOSITE \
        -e SQUASHFS -e SQUASHFS_XZ -e USB_ETH -e USB_ETH_RNDIS -d USB_ETH_EEM \
        -e VT -e VT_CONSOLE -e FRAMEBUFFER_CONSOLE -e FONT_8x8 -e LOGO \
        -e LEGO_SERVO_MOTORS -e BT_RFCOMM -e KERNEL_XZ -d KERNEL_GZIP
    make olddefconfig
    grep -E '^(CONFIG_BLK_DEV_RAM|CONFIG_SQUASHFS_XZ|CONFIG_USB_ETH|CONFIG_LEGO_DRIVERS)=y$' .config
    for option in BLK_DEV_RAM SQUASHFS_XZ USB_ETH LEGO_DRIVERS; do
        grep -qx "CONFIG_${option}=y" .config
    done
    make -j "$jobs" HOSTCFLAGS="-O2 -fcommon" LOADADDR=0xc0008000 uImage da850-lego-ev3.dtb
    cp arch/arm/boot/uImage arch/arm/boot/dts/da850-lego-ev3.dtb "$out"
}

build_uboot() {
    extract uboot "https://codeload.github.com/u-boot/u-boot/tar.gz/$boot"
    python3 "$here/prepare-uboot.py" "$out/uboot"
    cd uboot
    export CROSS_COMPILE=arm-linux-gnueabi-
    make legoev3_defconfig
    make -j "$jobs"
    cp u-boot.bin "$out"
}

case ${2:-all} in
    kernel) build_kernel ;;
    uboot) build_uboot ;;
    all) (build_kernel); (build_uboot) ;;
    *) exit 2 ;;
esac
