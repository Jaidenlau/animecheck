"""A small hand-written PSD writer for tests, built from the Adobe Photoshop file format specification.

We have no real studio PSDs, and psd-tools' own writer cannot store Japanese layer names (it writes
the Pascal-string name in MacRoman). Photoshop stores the name twice: a Pascal string (an ASCII or
code-page fallback) and a ``luni`` additional-info block (UTF-16BE), and readers prefer ``luni``.
This writer does the same, so the adapter is exercised on files laid out the way Photoshop lays them out.

What it writes (version 1 PSD, 8-bit RGB, no compression, big-endian everywhere)
* Header ``8BPS``, 3 colour channels, no colour-mode data, no image resources.
* Layer info: one record per layer, bottom of the stack first. Each layer stores only the bounding
  box of its non-transparent pixels, as four channels (alpha = -1, then R, G, B), raw.
* Groups use the section-divider scheme: a ``lsct`` type 3 record ("</Layer group>") first, the
  children, then a ``lsct`` type 1 (open folder) record carrying the group's name.
* A merged image (required by the format) of zeros: the adapter never reads it.

What it does not write: layer masks, clipping, effects, adjustment, type or shape layers, 16-bit or
CMYK data, PSB. The adapter's refusals for those are tested through psd-tools' own writer or by
patching header fields (see tests/test_psd.py).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np

BLEND_NORMAL = b"norm"
BLEND_MULTIPLY = b"mul "


@dataclass
class L:
    """A pixel layer. ``pixels`` is canvas-sized RGBA; only its non-transparent bounding box is stored."""

    name: str
    pixels: np.ndarray | None = None
    visible: bool = True
    opacity: int = 255
    blend: bytes = BLEND_NORMAL


@dataclass
class G:
    """A layer group. ``children`` are listed top of the stack first, like the Photoshop panel."""

    name: str
    children: list = field(default_factory=list)
    visible: bool = True


def canvas(width: int, height: int) -> np.ndarray:
    return np.zeros((height, width, 4), np.uint8)


def rect(width: int, height: int, box: tuple[int, int, int, int], rgb: tuple[int, int, int], alpha: int = 255) -> np.ndarray:
    """A canvas-sized RGBA array with one flat rectangle (x0, y0, x1, y1, exclusive)."""
    a = canvas(width, height)
    x0, y0, x1, y1 = box
    a[y0:y1, x0:x1] = (*rgb, alpha)
    return a


def _pascal(name: str) -> bytes:
    """Pascal string padded to a multiple of 4 bytes in total; non-ASCII becomes '?' (Photoshop uses a code page)."""
    raw = name.encode("ascii", "replace")[:255]
    data = bytes([len(raw)]) + raw
    return data + b"\x00" * (-len(data) % 4)


def _block(key: bytes, payload: bytes) -> bytes:
    payload += b"\x00" * (-len(payload) % 4)
    return b"8BIM" + key + struct.pack(">I", len(payload)) + payload


def _luni(name: str) -> bytes:
    units = name.encode("utf-16-be")
    return _block(b"luni", struct.pack(">I", len(units) // 2) + units)


def _lsct(kind: int) -> bytes:
    return _block(b"lsct", struct.pack(">I", kind))


def _record(name: str, box: tuple[int, int, int, int], chan_lens: list[int], *, visible: bool, opacity: int,
            blend: bytes, extra: bytes) -> bytes:
    top, left, bottom, right = box
    rec = struct.pack(">iiii", top, left, bottom, right) + struct.pack(">H", len(chan_lens))
    for cid, n in zip((-1, 0, 1, 2), chan_lens):
        rec += struct.pack(">hI", cid, n)
    flags = 0 if visible else 0b10  # bit 1 set = invisible
    rec += b"8BIM" + blend + struct.pack(">BBBB", opacity, 0, flags, 0)
    body = struct.pack(">I", 0) + struct.pack(">I", 0) + _pascal(name) + extra  # no mask data, no blending ranges
    return rec + struct.pack(">I", len(body)) + body


def _layer(item: L) -> tuple[bytes, bytes]:
    """(layer record, channel data) for one pixel layer."""
    px = item.pixels
    if px is None or not (px[..., 3] > 0).any():
        box, planes = (0, 0, 0, 0), [b"", b"", b"", b""]
    else:
        ys, xs = np.nonzero(px[..., 3] > 0)
        top, bottom, left, right = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        crop = px[top:bottom, left:right]
        box = (top, left, bottom, right)
        planes = [crop[..., 3].tobytes(), crop[..., 0].tobytes(), crop[..., 1].tobytes(), crop[..., 2].tobytes()]
    data = b"".join(struct.pack(">H", 0) + p for p in planes)  # compression 0 = raw
    record = _record(item.name, box, [2 + len(p) for p in planes], visible=item.visible, opacity=item.opacity,
                     blend=item.blend, extra=_luni(item.name))
    return record, data


def _empty_channels() -> tuple[list[int], bytes]:
    return [2, 2, 2, 2], struct.pack(">H", 0) * 4


def _flatten(items: list) -> list[tuple[bytes, bytes]]:
    """Layer records with their channel data, bottom of the stack first."""
    out: list[tuple[bytes, bytes]] = []
    for item in reversed(items):
        if isinstance(item, G):
            lens, data = _empty_channels()
            out.append((_record("</Layer group>", (0, 0, 0, 0), lens, visible=True, opacity=255, blend=BLEND_NORMAL,
                                extra=_luni("</Layer group>") + _lsct(3)), data))
            out.extend(_flatten(item.children))
            out.append((_record(item.name, (0, 0, 0, 0), lens, visible=item.visible, opacity=255, blend=BLEND_NORMAL,
                                extra=_luni(item.name) + _lsct(1)), data))
        else:
            out.append(_layer(item))
    return out


def build_psd(width: int, height: int, items: list, *, depth: int = 8, color_mode: int = 3) -> bytes:
    """A PSD file as bytes. ``items`` are L and G, top of the stack first."""
    records = _flatten(items)
    layer_info = struct.pack(">h", len(records)) + b"".join(r for r, _ in records) + b"".join(d for _, d in records)
    layer_info += b"\x00" * (len(layer_info) % 2)
    layer_and_mask = struct.pack(">I", len(layer_info)) + layer_info + struct.pack(">I", 0)  # no global mask info
    header = b"8BPS" + struct.pack(">H", 1) + b"\x00" * 6 + struct.pack(">HIIHH", 3, height, width, depth, color_mode)
    merged = struct.pack(">H", 0) + b"\x00" * (3 * width * height * (depth // 8))
    return (header + struct.pack(">I", 0) + struct.pack(">I", 0)
            + struct.pack(">I", len(layer_and_mask)) + layer_and_mask + merged)
