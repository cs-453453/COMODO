#!/bin/sh
# Debian 12, with armel enabled. Keep the packages outside the Git checkout.
set -eu
destination=${1:?Pass a build directory}
mkdir -p "$destination/arm-bt"
cd "$destination/arm-bt"
apt-get download bluez:armel libbluetooth3:armel libdbus-1-3:armel dbus-daemon:armel dbus-system-bus-common \
    libglib2.0-0:armel libudev1:armel libreadline8:armel libtinfo6:armel libpcre2-8-0:armel \
    libsystemd0:armel libcap2:armel liblz4-1:armel liblzma5:armel libzstd1:armel libgcrypt20:armel \
    libgpg-error0:armel libselinux1:armel libmount1:armel libblkid1:armel zlib1g:armel libc6:armel \
    libdw1:armel libasound2:armel libelf1:armel libbz2-1.0:armel libexpat1:armel libffi8:armel \
    libaudit1:armel libcap-ng0:armel libapparmor1:armel libgcc-s1:armel
for file in TIInit_6.2.31.bts TIInit_6.6.15.bts; do
    curl --retry 2 -fLsS "https://raw.githubusercontent.com/wkennington/linux-firmware/master/ti-connectivity/$file" -o "$file"
done
curl --retry 2 -fLsS 'https://raw.githubusercontent.com/wkennington/linux-firmware/master/LICENCE.ti-connectivity' -o LICENCE.ti-connectivity
