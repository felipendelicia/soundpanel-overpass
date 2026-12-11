from pathlib import Path
import struct
import sys
import zlib


def inside(x, y, left, top, right, bottom, radius):
    nearest_x = min(max(x, left + radius), right - radius)
    nearest_y = min(max(y, top + radius), bottom - radius)
    return (x - nearest_x) ** 2 + (y - nearest_y) ** 2 <= radius ** 2


def color(x, y):
    if not inside(x, y, 2, 2, 62, 62, 13):
        return 0, 0, 0, 0
    for center, half_height in [(14, 5), (23, 12), (32, 19), (41, 12), (50, 5)]:
        if inside(x, y, center - 2.5, 32 - half_height, center + 2.5, 32 + half_height, 2.5):
            return 168, 249, 210, 255
    return (25, 34, 39, 255)


def chunk(kind, value):
    return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))


def draw(size):
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            pixels = [color((x + dx) * 64 / size, (y + dy) * 64 / size)
                      for dy in (0.25, 0.75) for dx in (0.25, 0.75)]
            opaque = [pixel for pixel in pixels if pixel[3]]
            if opaque:
                row.extend(round(sum(pixel[i] for pixel in opaque) / len(opaque)) for i in range(3))
                row.append(round(len(opaque) * 255 / 4))
            else:
                row.extend([0, 0, 0, 0])
        rows.append(row)
    header = struct.pack(">2I5B", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")


sizes = [16, 24, 32, 48, 64, 256]
images = [draw(size) for size in sizes]
ico = bytearray(struct.pack("<3H", 0, 1, len(sizes)))
offset = len(ico) + 16 * len(sizes)
for size, image in zip(sizes, images):
    ico.extend(struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(image), offset))
    offset += len(image)
Path(sys.argv[1]).write_bytes(ico + b"".join(images))
