"""Pack a complete EV3 NOR image using U-Boot v2021.07's onboard flash layout."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

# U-Boot include/configs/legoev3.h and the Buildroot EV3 flash image definition.
REGIONS = (
    ("U-Boot", 0, 0x40000),
    ("device tree", 0x40000, 0x10000),
    ("kernel", 0x50000, 0x400000),
    ("SquashFS", 0x450000, 0x5B0000),
)
PYBRICKS_OFFSET = 0xE60000
# Round the last region up to the WebHID writer's 128 KiB erase unit.
IMAGE_SIZE = 0xF20000
FILENAME = "comodo-ev3.bin"


def validate_kernel(kernel):
    if len(kernel) < 64:
        raise ValueError("truncated kernel header")
    magic, header_crc, _, size, load, _, data_crc, os_id, arch, kind, _ = (
        struct.unpack_from(">7I4B", kernel)
    )
    header = bytearray(kernel[:64])
    header[4:8] = bytes(4)
    if (magic, load, os_id, arch, kind) != (0x27051956, 0xC0008000, 5, 2, 2):
        raise ValueError("kernel is not an ARM Linux uImage with the EV3 load address")
    if zlib.crc32(header) != header_crc or len(kernel) != size + 64:
        raise ValueError("invalid uImage header or payload length")
    if zlib.crc32(kernel[64:]) != data_crc:
        raise ValueError("invalid uImage payload CRC")


def build(paths, output, pybricks_path):
    components = [Path(path).read_bytes() for path in paths]
    for data, (name, _, capacity) in zip(components, REGIONS, strict=True):
        if not 64 <= len(data) <= capacity:
            raise ValueError(f"{name}: {len(data)} bytes outside region capacity {capacity}")
    if components[1][:4] != bytes.fromhex("d00dfeed") or components[3][:4] != b"hsqs":
        raise ValueError("invalid device tree or SquashFS magic")
    validate_kernel(components[2])

    image = bytearray(b"\xff") * IMAGE_SIZE
    for data, (_, offset, _) in zip(components, REGIONS, strict=True):
        image[offset:offset + len(data)] = data

    pybricks = Path(pybricks_path).read_bytes()
    if len(pybricks) != 0x100000:
        raise ValueError("unexpected Pybricks EV3 image size")
    payload = pybricks[0x50000:]
    if payload[:6] != b"\x7fELF\x01\x01" or struct.unpack_from("<H", payload, 18)[0] != 40:
        raise ValueError("Pybricks EV3 payload is not little-endian ARM ELF")
    image[PYBRICKS_OFFSET:PYBRICKS_OFFSET + len(payload)] = payload

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    (output / FILENAME).write_bytes(image)
    metadata = {
        "model": "ev3",
        "file": FILENAME,
        "size": len(image),
        "sha256": hashlib.sha256(image).hexdigest(),
    }
    (output / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"{FILENAME}: {len(image)} bytes, SHA-256 {metadata['sha256']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("components", nargs=4, metavar="COMPONENT",
                        help="U-Boot, device tree, uImage, and SquashFS, in order")
    parser.add_argument("output")
    parser.add_argument("pybricks")
    args = parser.parse_args()
    build(args.components, args.output, args.pybricks)
