#!/bin/sh
# Executed by BusyBox init after the kernel mounts the flash-resident rootfs.
export PATH=/bin:/sbin
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
/bin/busybox mount -t tmpfs -o mode=0755 tmpfs /run
/bin/busybox hostname comodo
/bin/busybox ifconfig lo 127.0.0.1 up

for led in /sys/class/leds/*green*/trigger /sys/class/leds/*green/trigger; do
    [ -e "$led" ] && printf 'heartbeat\n' > "$led"
done

printf '\nCOMODO EV3 | Internal flash\nUSB Ethernet: 192.168.77.1\n' > /dev/console
if [ -c /dev/tty1 ]; then
    printf '\033[2J\033[HCOMODO EV3\nInternal flash\nUSB 192.168.77.1\n' > /dev/tty1
fi

# g_ether normally registers usb0 before init, but allow for a deferred probe.
tries=0
while [ ! -e /sys/class/net/usb0 ] && [ "$tries" -lt 15 ]; do
    tries=$((tries + 1))
    /bin/busybox sleep 1
done
if ! /bin/busybox ifconfig usb0 192.168.77.1 netmask 255.255.255.0 up; then
    printf 'COMODO: no USB Ethernet gadget\n' > /dev/console
    exit 1
fi
if /bin/busybox udhcpd --help >/dev/null 2>&1 || /bin/busybox --list | /bin/busybox grep -qx udhcpd; then
    /bin/busybox udhcpd /etc/udhcpd.conf
fi

if [ -x /sbin/comodo-bluetooth ]; then
    /sbin/comodo-bluetooth >> /dev/console 2>&1 &
fi
