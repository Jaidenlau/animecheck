"""7.13 Canvas spec (規格違い) and 7.14 naming (命名規則違反), against the cut's own cut.json and, when there is one, studio_profile.json.

CANVAS_SPEC reads each drawing file's PNG header only (size, bit depth) and its pHYs chunk (dpi). The expected size is the cut's own
(cut.json), or the studio's ``canvas`` when that gives one; bit depth and dpi are checked only when the studio profile asks for them.

NAMING needs a studio profile (without one nothing is asserted, so a cut with no studio rules never raises it): the drawing file names
must match ``naming.file_pattern`` (default: the v0 name, letter, underscore, four digits) and a layer's studio name (cut.json
``layer_names``) must match ``naming.layer_pattern`` when the profile gives one. A file that does not even start like a drawing
(for example ``A_0005 (1).png``) is the frame-order check's finding too; here it is a rule breach.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

from PIL import Image

from animecheck import config
from animecheck.checks.base import Check
from animecheck.io.cut_folder import KINDS
from animecheck.schemas import Cut, Flag

_V0 = re.compile(r"^[A-Za-z]_\d{4}$")
_STEM = re.compile(r"^(?P<layer>[A-Za-z])_(?P<n>\d{4})")


def png_facts(path: Path) -> tuple[int, int, int, float | None] | None:
    """(width, height, bit depth per channel, dpi or None) of a PNG, from its header; None when it is not a readable PNG."""
    try:
        with path.open("rb") as f:
            head = f.read(33)
        if len(head) < 26 or head[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        width, height, depth = struct.unpack(">IIB", head[16:25])
        with Image.open(path) as im:
            dpi = im.info.get("dpi")
        return width, height, depth, (float(dpi[0]) if dpi else None)
    except (OSError, struct.error, ValueError):
        return None


def _drawing_files(cut: Cut) -> list[tuple[str, str, str, Path]]:
    """(plane, layer, drawing, path) for every drawing file the loader found."""
    out = []
    for kind in KINDS:
        for layer, drawings in sorted(cut.files.get(kind, {}).items()):
            for d, p in sorted(drawings.items()):
                out.append((kind, layer, d, p))
    return out


class CanvasSpecCheck(Check):
    code = "CANVAS_SPEC"

    def run(self, cut: Cut) -> list[Flag]:
        spec = cut.studio.canvas if cut.studio else None
        want_w = (spec.width if spec and spec.width else cut.meta.width)
        want_h = (spec.height if spec and spec.height else cut.meta.height)
        found: dict[tuple[str, str], list[tuple[str, str, str]]] = {}  # (layer, drawing) -> [(plane, ja, en)]
        for plane, layer, d, path in _drawing_files(cut):
            if plane == "transparent":
                continue
            facts = png_facts(path)
            if facts is None:
                found.setdefault((layer, d), []).append((plane, f"{plane}の画像を読めません", f"the {plane} image cannot be read"))
                continue
            w, h, depth, dpi = facts
            if (w, h) != (want_w, want_h):
                found.setdefault((layer, d), []).append((plane, f"{plane}の大きさが{w}x{h}です（規格は{want_w}x{want_h}）", f"the {plane} image is {w}x{h} (the spec is {want_w}x{want_h})"))
            if spec and spec.bit_depth and depth != spec.bit_depth:
                found.setdefault((layer, d), []).append((plane, f"{plane}のビット深度が{depth}です（規格は{spec.bit_depth}）", f"the {plane} image is {depth}-bit (the spec is {spec.bit_depth}-bit)"))
            if spec and spec.dpi and (dpi is None or abs(dpi - spec.dpi) > 0.5):
                have = "未設定" if dpi is None else f"{dpi:g}"
                found.setdefault((layer, d), []).append((plane, f"{plane}の解像度が{have}dpiです（規格は{spec.dpi:g}dpi）", f"the {plane} image has {('no' if dpi is None else f'{dpi:g}')} dpi (the spec is {spec.dpi:g} dpi)"))
        flags: list[Flag] = []
        for (layer, d), items in sorted(found.items()):
            flags.append(Flag(
                code="CANVAS_SPEC", layer=layer, drawing=d, frames=cut.timesheet.frames_showing(layer, d), bbox=None, confidence=config.CANVAS_CONFIDENCE, severity="high",
                message_ja="；".join(i[1] for i in items), message_en="; ".join(i[2] for i in items),
                expected=f"{want_w}x{want_h}" + (f", {spec.bit_depth}-bit" if spec and spec.bit_depth else "") + (f", {spec.dpi:g} dpi" if spec and spec.dpi else ""),
                found=", ".join(sorted({i[0] for i in items})),
            ))
        return flags


class NamingCheck(Check):
    code = "NAMING"

    def run(self, cut: Cut) -> list[Flag]:
        if cut.studio is None:
            return []  # no studio rules: nothing to break
        naming = cut.studio.naming
        try:
            file_rx = re.compile(naming.file_pattern) if naming and naming.file_pattern else _V0
            layer_rx = re.compile(naming.layer_pattern) if naming and naming.layer_pattern else None
        except re.error:
            return []
        flags: list[Flag] = []
        seen: set[str] = set()
        for kind in KINDS:
            folder = cut.root / kind
            if not folder.is_dir():
                continue
            for p in sorted(folder.glob("*.png")):
                if file_rx.search(p.stem) or p.stem in seen:
                    continue
                seen.add(p.stem)
                m = _STEM.match(p.stem)
                layer, d = (m["layer"], m["n"]) if m else ("-", p.stem)
                flags.append(Flag(
                    code="NAMING", layer=layer, drawing=d, frames=cut.timesheet.frames_showing(layer, d) if m else [], bbox=None, confidence=config.NAMING_CONFIDENCE, severity="medium",
                    message_ja=f"ファイル名「{p.name}」が命名規則に合っていません", message_en=f"The file name '{p.name}' does not follow the naming rule",
                    expected=(naming.file_pattern if naming and naming.file_pattern else "A_0001 (letter, underscore, four digits)"), found=p.name,
                ))
        if layer_rx is not None:
            for layer in cut.meta.layers:
                name = cut.meta.layer_names.get(layer, layer)
                if not layer_rx.search(name):
                    flags.append(Flag(
                        code="NAMING", layer=layer, drawing="", frames=[], bbox=None, confidence=config.NAMING_CONFIDENCE, severity="medium",
                        message_ja=f"レイヤー名「{name}」が命名規則に合っていません", message_en=f"The layer name '{name}' does not follow the naming rule",
                        expected=naming.layer_pattern or "", found=name,  # type: ignore[union-attr]
                    ))
        return flags
