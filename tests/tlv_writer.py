"""Test-only TLV and TPL writer (never used by the product). Writes tiny hand-made levels so the reader can be tested without any
copyrighted file. The LZO side is a deliberately small encoder: long literal runs and run-length matches (distance 4), which is
enough to produce valid LZO1X streams. The reader's other opcodes are tested with hand-assembled streams in test_tlv.py."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np


def _ext_length(n: int, base: int) -> bytes:
    """Extra length bytes for an opcode whose length field was 0: n - base = 255 * zeros + last (last in 1..255)."""
    m = n - base
    z = (m - 1) // 255
    return bytes([0] * z + [m - 255 * z])


def lzo1x_compress(data: bytes) -> bytes:
    """Valid LZO1X: literal runs and 4-byte-distance matches only. ``data`` is whole 4-byte pixels."""
    assert len(data) % 4 == 0 and data
    out = bytearray()
    pixels = [data[i : i + 4] for i in range(0, len(data), 4)]
    i, lit = 0, bytearray()

    def flush() -> None:
        n = len(lit)
        assert n >= 4
        if n - 3 <= 15:
            out.append(n - 3)
        else:
            out.append(0)
            out.extend(_ext_length(n - 3, 15))
        out.extend(lit)
        lit.clear()

    while i < len(pixels):
        run = 1
        while i + run < len(pixels) and pixels[i + run] == pixels[i]:
            run += 1
        lit += pixels[i]
        if run > 1:
            flush()
            length = 4 * (run - 1)
            ln = length - 2
            if ln <= 31:
                out.append(32 + ln)
            else:
                out.append(32)
                out.extend(_ext_length(ln, 31))
            out.extend(struct.pack("<H", (4 - 1) << 2))  # distance 4, no trailing literals
            i += run
        else:
            i += 1
    if lit:
        assert len(lit) >= 4
        flush()
    out.extend(b"\x11\x00\x00")  # end of stream
    return bytes(out)


def pixel(ink: int, paint: int, tone: int) -> int:
    return ink << 20 | paint << 8 | tone


def write_tlv(path: Path, frames: dict[int, tuple[np.ndarray, tuple[int, int]]], size: tuple[int, int], version: int = 14) -> Path:
    """``frames``: number -> (uint32 pixel array of the save box, (x, y) of its lower-left corner in Toonz's y-up coordinates)."""
    width, height = size
    body = bytearray()
    entries = []
    base = 8 + (40 if version >= 14 else 0) + 28
    for number, (box, (bx, by)) in frames.items():
        bh, bw = box.shape
        raw = struct.pack("<3i", bw, bh, 2) + lzo1x_compress(box.astype("<u4").tobytes())
        offset = base + len(body)
        body += struct.pack("<5i2d", bx, by, bw, bh, len(raw), 1.0, 1.0) + raw
        entries.append((number, offset, struct.calcsize("<5i2d") + len(raw)))
    table_pos = base + len(body)
    table = bytearray()
    for number, offset, length in entries:
        table += struct.pack("<i", number)
        table += struct.pack("<i", 0) if version >= 15 else b"\0"
        table += struct.pack("<ii", offset, length)
    magic = f"TLV{version}B1a".encode()
    creator = b"test writer".ljust(40, b"\0") if version >= 14 else b""
    head = struct.pack("<6i", 16, width, height, len(frames), table_pos, table_pos + len(table)) + b"LZO "
    path.write_bytes(magic + creator + head + bytes(body) + bytes(table))
    return path


def write_tpl(path: Path, styles: list[tuple[str, tuple[int, int, int, int]]]) -> Path:
    lines = ['<palette name="">', "  <version>", "    71 0 ", "  </version>", "  <styles>"]
    for name, (r, g, b, a) in styles:
        lines += ["    <style>", f"      {name} 3 {r} {g} {b} {a} ", "    </style>"]
    lines += ["    </styles>", "  <stylepages>", "    <page>", "      <name>", "        colors ", "      </name>", "      </page>", "    </stylepages>", "  </palette>"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
