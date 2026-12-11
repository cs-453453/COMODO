#!/bin/sh
set -eu
if [ "$#" -ne 2 ] || [ ! -f "$1" ] || [ -e "$2" ] || [ -L "$2" ]; then
    echo "Usage: sudo $0 BASE.img NEW.img (output must not exist)" >&2
    exit 2
fi
if [ "$(uname -s)" != Linux ] || [ "$(id -u)" != 0 ]; then
    echo "Run on Linux as root for loop mounting." >&2
    exit 2
fi
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
output=$(realpath -m -- "$2")
stage=$(mktemp -d -- "$(dirname -- "$output")/.comodo.XXXXXX")
loop=
mounted=no
cleanup() {
    if [ "$mounted" = yes ]; then umount "$stage/root" || return; fi
    if [ -n "$loop" ]; then losetup --detach "$loop" || return; fi
    rm -f -- "$stage/image"
    rmdir -- "$stage/root" "$stage"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$stage/root"
cp --reflink=auto -- "$1" "$stage/image"
loop=$(losetup --find --show --partscan "$stage/image")
udevadm settle
mount -t ext4 -o nosuid,nodev,noexec -- "${loop}p2" "$stage/root"
mounted=yes
"$here/install-overlay.sh" "$stage/root"
umount "$stage/root"
mounted=no
losetup --detach "$loop"
loop=
ln -T -- "$stage/image" "$output"
