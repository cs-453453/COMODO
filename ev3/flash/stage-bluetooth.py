"""Install the minimal ARM BlueZ tools and their ELF dependency closure."""
from collections import deque
from pathlib import Path
import re
import shutil
import subprocess
import sys

packages, root = map(Path, sys.argv[1:])
paths = deque((
    "usr/bin/bluetoothctl", "usr/bin/hciattach", "usr/bin/dbus-daemon",
    "usr/libexec/bluetooth/bluetoothd", "usr/share/dbus-1/system.conf",
    "etc/dbus-1/system.d/bluetooth.conf", "lib/ld-linux.so.3",
    "lib/arm-linux-gnueabi/libnss_files.so.2",
))
seen = set()
while paths:
    path = paths.popleft()
    if path in seen:
        continue
    seen.add(path)
    original = packages / path
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if original.is_symlink():
        link = original.readlink()
        destination.symlink_to(link)
        target = (Path(path).parent / link) if not link.is_absolute() else Path(str(link)[1:])
        paths.append(str(target))
        continue
    shutil.copy2(original, destination)
    with original.open("rb") as source:
        if source.read(4) != b"\x7fELF":
            continue
    elf = subprocess.check_output(["arm-linux-gnueabi-readelf", "-d", original], text=True)
    for library in re.findall(r"Shared library: \[([^\]]+)\]", elf):
        matches = [p for p in ("lib/arm-linux-gnueabi/", "usr/lib/arm-linux-gnueabi/")
                   if (packages / (p + library)).exists()]
        if not matches:
            raise SystemExit(f"{path}: missing ARM dependency {library}")
        paths.append(matches[0] + library)
