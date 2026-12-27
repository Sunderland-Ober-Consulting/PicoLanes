"""Write Lookout's icon, `lookout.ico`, which `lookout.rc` builds into the program.

    python lookout/icon.py

The twelve lanes of the budget, four by three, seven of them taken by three jobs, on no tile
(topics/owner-decisions.md, "Lookout's icon"). Each size is laid out to whole pixels: a gap of a
sixteenth of the size, rounded down and at least 1, and square cells as large as fit; the grid
is centred. Standard library only.
"""

import os
import struct
import zlib

SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
BLUE, ORANGE, GREEN, FREE = 0x257DE0, 0xF47230, 0x00B894, 0x8A8A8A
LANES = (
    (BLUE, BLUE, BLUE, ORANGE),
    (ORANGE, GREEN, GREEN, FREE),
    (FREE, FREE, FREE, FREE),
)
HERE = os.path.dirname(os.path.abspath(__file__))


def layout(size):
    """The gap, the cell's side and the grid's top left corner, in pixels."""
    gap = max(1, size // 16)
    cell = (size - 3 * gap) // 4
    width, height = 4 * cell + 3 * gap, 3 * cell + 2 * gap
    return gap, cell, (size - width) // 2, (size - height) // 2


def pixels(size):
    """Rows of RGBA bytes, the top first."""
    gap, cell, left, top = layout(size)
    rows = [bytearray(4 * size) for _ in range(size)]
    for r, lanes in enumerate(LANES):
        for c, colour in enumerate(lanes):
            rgba = bytes((colour >> 16, colour >> 8 & 0xFF, colour & 0xFF, 0xFF))
            x = left + c * (cell + gap)
            for y in range(top + r * (cell + gap), top + r * (cell + gap) + cell):
                rows[y][4 * x : 4 * (x + cell)] = rgba * cell
    return rows


def png(size):
    def chunk(kind, data):
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    raw = b"".join(b"\0" + bytes(row) for row in pixels(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8 bits, RGBA
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def dib(size):
    """A 32-bit bitmap as an icon holds it: the header, BGRA rows from the bottom, the mask."""
    header = struct.pack("<IiiHHIIiiII", 40, size, 2 * size, 1, 32, 0, 0, 0, 0, 0, 0)
    colour = bytearray()
    for row in reversed(pixels(size)):
        for i in range(0, len(row), 4):
            colour += bytes((row[i + 2], row[i + 1], row[i], row[i + 3]))
    mask = bytes(((size + 31) // 32 * 4) * size)  # all 0: the alpha says what shows
    return header + colour + mask


def ico():
    # Bitmaps but for 256, as most icons have them: some readers of icons (.NET's) take no PNG
    # at the small sizes, which Windows itself does.
    images = [png(size) if size == 256 else dib(size) for size in SIZES]
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, image in zip(SIZES, images, strict=False):
        side = size % 256  # 0 says 256
        out += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    return out + b"".join(images)


def main():
    path = os.path.join(HERE, "lookout.ico")
    with open(path, "wb") as f:
        f.write(ico())
    print("icon.py: wrote %s" % path)


if __name__ == "__main__":
    main()
