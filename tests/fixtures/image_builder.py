"""Tiny hand-made PNG and TIFF files for the image-sequence adapter tests (written byte by byte, so 16-bit RGB(A) is tested
independently of Pillow's writer, which cannot write it)."""

from __future__ import annotations

import struct
import zlib

import numpy as np


def png_bytes(pixels: np.ndarray, *, bits: int = 8, alpha: bool = True) -> bytes:
    """``pixels`` is (H, W, 4) uint8 as it should look; written as RGB or RGBA at 8 or 16 bits per channel (v -> v * 257 at 16)."""
    h, w = pixels.shape[:2]
    chans = 4 if alpha else 3
    px = pixels[..., :chans].astype(np.uint16)
    if bits == 16:
        px = px * 257
        rows = [b"\x00" + px[y].astype(">u2").tobytes() for y in range(h)]
    else:
        rows = [b"\x00" + px[y].astype(np.uint8).tobytes() for y in range(h)]

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, bits, 6 if alpha else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")


def tiff_bytes(pixels: np.ndarray, *, bits: int = 8, alpha: bool = True, big_endian: bool = False, pages: int = 1) -> bytes:
    """An uncompressed, chunky RGB or RGBA TIFF at 8 or 16 bits per channel. ``pages`` > 1 repeats the picture (a multi-page file)."""
    h, w = pixels.shape[:2]
    spp = 4 if alpha else 3
    end = ">" if big_endian else "<"
    px = pixels[..., :spp].astype(np.uint16)
    data = (px * 257).astype(end + "u2").tobytes() if bits == 16 else px.astype(np.uint8).tobytes()
    out = bytearray(b"MM\x00*" if big_endian else b"II*\x00")
    out += struct.pack(end + "I", 8)
    for page in range(pages):
        entries = [(256, 3, 1, w), (257, 3, 1, h), (258, 3, spp, None), (259, 3, 1, 1), (262, 3, 1, 2), (273, 4, 1, None),
                   (277, 3, 1, spp), (278, 3, 1, h), (279, 4, 1, len(data))]
        if alpha:
            entries.append((338, 3, 1, 2))  # unassociated alpha
        entries.sort()
        ifd_at = len(out)
        n = len(entries)
        bps_at = ifd_at + 2 + 12 * n + 4
        data_at = bps_at + 2 * spp
        out += struct.pack(end + "H", n)
        for tag, kind, count, value in entries:
            value = bps_at if tag == 258 else data_at if tag == 273 else value
            if kind == 3 and count == 1:
                out += struct.pack(end + "HHIHH", tag, kind, count, value, 0)
            else:
                out += struct.pack(end + "HHII", tag, kind, count, value)
        out += struct.pack(end + "I", (data_at + len(data)) if page < pages - 1 else 0)
        out += struct.pack(end + "H" * spp, *([bits] * spp)) + data
    return bytes(out)
