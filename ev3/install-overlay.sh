#!/bin/sh
set -eu
root=${1:?Pass the mounted ev3dev root filesystem}
test -f "$root/etc/debian_version"
test -d "$root/home/robot"
test -f "$root/usr/bin/python3"
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$root/opt/comodo/ev3" "$root/etc/comodo" "$root/etc/systemd/system/multi-user.target.wants"
install -m 644 "$here/motors.py" "$here/router.py" "$root/opt/comodo/ev3/"
install -m 644 "$here/../nxt_wire.py" "$root/opt/comodo/nxt_wire.py"
install -m 644 "$here/comodo.service" "$root/etc/systemd/system/comodo.service"
ln -sfn ../comodo.service "$root/etc/systemd/system/multi-user.target.wants/comodo.service"
mkdir -p "$root/usr/local/sbin"
install -m 755 "$here/comodo-ev3-apps" "$root/usr/local/sbin/comodo-ev3-apps"
