#!/bin/sh
set -eu
build=${1:?Pass the platform build directory}
destination=${2:?Pass an output directory}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
build=$(realpath -- "$build")
mkdir -p "$destination"
destination=$(realpath -- "$destination")
tmp=$(mktemp -d "$build/root.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
root=$tmp/root
mkdir -p "$root/bin" "$root/sbin" "$root/etc" "$root/dev" "$root/proc" "$root/sys" "$root/run" "$root/tmp" "$root/var/lib/misc"
busybox=${BUSYBOX_DEB:-}
if [ -z "$busybox" ]; then
    set -- "$build"/busybox-static_*_armel.deb
    [ "$#" -eq 1 ] && [ -f "$1" ] || { echo "Provide BUSYBOX_DEB or one armel package in $build" >&2; exit 2; }
    busybox=$1
fi
dpkg-deb -x "$busybox" "$tmp/busybox"
install -m755 "$tmp/busybox/bin/busybox" "$root/bin/busybox"
ln -s busybox "$root/bin/sh"
ln -s ../bin/busybox "$root/sbin/init"
install -m755 "$here/boot.sh" "$root/sbin/comodo-boot"
"${CROSS_COMPILE:-arm-linux-gnueabi-}gcc" -std=c11 -O2 -Wall -Wextra -Werror \
    -march=armv5te -mfloat-abi=soft -static -s "$here/motor-service.c" -o "$root/sbin/comodo-motors"
cat > "$root/etc/inittab" <<'INIT'
::sysinit:/sbin/comodo-boot
::respawn:/sbin/comodo-motors 192.168.77.1
::shutdown:/bin/busybox sync
INIT
cat > "$root/etc/udhcpd.conf" <<'DHCP'
start 192.168.77.2
end 192.168.77.2
interface usb0
lease_file /run/udhcpd.leases
pidfile /run/udhcpd.pid
option subnet 255.255.255.0
DHCP
mksquashfs "$root" "$tmp/rootfs.squashfs" -noappend -all-root -comp xz -processors 2
python3 "$here/pack.py" "$build/u-boot.bin" "$build/da850-lego-ev3.dtb" "$build/uImage" \
    "$tmp/rootfs.squashfs" "$destination"
