"""Tiny hand-made TGA files for the TGA adapter tests (written byte by byte, not with Pillow, so the decoder is tested independently)."""

from __future__ import annotations

import struct

import numpy as np


def make_tga(pixels: np.ndarray, *, rle: bool = False, origin: str = "top-left", alpha: bool = False, image_type: int | None = None,
             depth: int | None = None) -> bytes:
    """``pixels`` is (H, W, 3 or 4) uint8 as it should look on screen (row 0 at the top). ``origin`` is the flag written to the file."""
    h, w = pixels.shape[:2]
    chans = 4 if alpha else 3
    px = pixels[..., :chans]
    if px.shape[2] < chans:
        px = np.concatenate([px, np.full((h, w, 1), 255, np.uint8)], axis=2)
    stored = px
    if origin.startswith("bottom"):
        stored = stored[::-1]
    if origin.endswith("right"):
        stored = stored[:, ::-1]
    bgr = stored.copy()
    bgr[..., [0, 2]] = stored[..., [2, 0]]
    flat = bgr.reshape(-1, chans)
    if rle:
        body = bytearray()
        i = 0
        while i < len(flat):
            n = min(3, len(flat) - i)  # alternate: a run of 3 repeated, then raw
            j = i
            while j + 1 < len(flat) and j - i < 127 and (flat[j + 1] == flat[i]).all():
                j += 1
            if j > i:
                body.append(0x80 | (j - i))
                body += bytes(flat[i])
                i = j + 1
            else:
                body.append(n - 1)
                body += flat[i:i + n].tobytes()
                i += n
        data = bytes(body)
    else:
        data = flat.tobytes()
    desc = (0x20 if origin.startswith("top") else 0) | (0x10 if origin.endswith("right") else 0) | (8 if alpha else 0)
    itype = image_type if image_type is not None else (10 if rle else 2)
    head = struct.pack("<BBBHHBHHHHBB", 0, 0, itype, 0, 0, 0, 0, 0, w, h, depth or chans * 8, desc)
    return head + data


def picture(w: int = 6, h: int = 4) -> np.ndarray:
    """Asymmetric RGBA test picture: every pixel different enough that any flip shows."""
    img = np.zeros((h, w, 4), np.uint8)
    for y in range(h):
        for x in range(w):
            img[y, x] = (10 + x * 30, 20 + y * 50, 200 - x * 10 - y * 20, 255 if (x + y) % 3 else 128)
    img[0, 0] = (1, 2, 3, 255)  # a repeated pair for the RLE run packets
    img[0, 1] = (1, 2, 3, 255)
    return img
