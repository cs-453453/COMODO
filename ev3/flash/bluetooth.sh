#!/bin/sh
set -eu
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
for node in /sys/bus/platform/devices/legoev3-bluetooth*/enable; do
    [ -e "$node" ] || continue
    printf '1\n' > "$node"
    break
done
/bin/busybox mkdir -p /run/dbus /run/bluetooth /run/lock
/bin/busybox tr -d '-' < /proc/sys/kernel/random/uuid > /run/machine-id
/usr/bin/dbus-daemon --system --fork
/usr/bin/hciattach -s 115200 -t 12 /dev/ttyS2 texas 2000000 flow nosleep
/usr/libexec/bluetooth/bluetoothd --noplugin=audio,avrcp,network,input &
/bin/busybox sleep 2
/usr/bin/bluetoothctl power on
