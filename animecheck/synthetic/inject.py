"""Error injector (SPEC.md Section 6).

Copies a clean cut and breaks it in known ways, writing ``truth.json`` with every injected
error. The source cut is never modified. Injection is deterministic for a given seed.

Placement rules keep errors independent so the evaluator can score checks cleanly:
* frame-level errors (FRAME_ORDER, REGISTRATION) and the middle drawing of a FLICKER consume
  their drawing exclusively;
* two FLICKER drawings on one layer have at least three drawings between them;
* the neighbours of a FLICKER drawing are protected from other paint-changing errors so the
  X, Y, X colour pattern is real;
* WRONG_COLOR is always an off-palette colour; a valid colour from another part is a FLICKER;
* any two errors on one drawing keep their boxes apart, and at most three share a drawing.
"""

from __future__ import annotations

import csv
import math
import shutil
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from skimage.color import deltaE_ciede2000, lab2rgb, rgb2lab

from animecheck.io.cut_folder import KINDS, load_cut, read_rgba
from animecheck.schemas import Cut
from animecheck.synthetic.truth import Box, Truth, TruthError, write_truth

CODES: tuple[str, ...] = (
    "WRONG_COLOR",
    "MISSED_PAINT",
    "DUST",
    "LINE_GAP",
    "WRONG_LAYER",
    "FRAME_ORDER",
    "REGISTRATION",
    "FLICKER",
    "TRACE_LEFT",
)

# --- Section 6 numbers, kept in one place so a SPEC change is a one-line edit. ---
OFF_COLOR_DE = (4.0, 12.0)  # WRONG_COLOR "slightly off" colour, CIEDE2000
MISSED_BLOB_AREA = (50, 2000)  # MISSED_PAINT blob area in px
DUST_COUNT = (1, 8)  # specks per DUST error
DUST_SIZE = (2, 10)  # speck width in px (SPEC: "2 to 10 px"; see report on 7.3's 12 px area)
GAP_LENGTH = (3, 10)  # LINE_GAP erased length in px
SHIFT_RANGE = (3, 12)  # REGISTRATION shift in px
TRACE_RADIUS = (8, 20)  # TRACE_LEFT recoloured length is about twice this
WRONG_LAYER_BLOB_AREA = (200, 2000)

MIN_REGION_AREA = 300  # smallest paint region worth damaging
MIN_SHADOW_AREA = 150
MAX_PER_DRAWING = 3
# Drawings required between two FLICKER injections on one layer. Closer ones give colour patterns like
# X Y X Y X, where the middle X is as much a flicker as the Y's and the truth cannot say which is meant.
FLICKER_MIN_BETWEEN = 3
BOX_PAD = 10
DUST_GUARD = 14  # specks stay this far from any existing pixel
PHASE1 = ("FRAME_ORDER", "FLICKER", "REGISTRATION")  # exclusive errors are placed first


class InjectionError(RuntimeError):
    """An error could not be placed (the cut is too small for the request)."""


def _overlap(a: Box, b: Box, pad: int) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def _shift(arr: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.zeros_like(arr)
    h, w = arr.shape[:2]
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = arr[ys, xs]
    return out


def _disk(shape: tuple[int, int], cy: int, cx: int, r: float) -> np.ndarray:
    yy, xx = np.ogrid[: shape[0], : shape[1]]
    return (yy - cy) ** 2 + (xx - cx) ** 2 <= r * r


def _speck_mask(size: int) -> np.ndarray:
    """A round speck ``size`` px wide; tiny ones are plain squares so they never vanish."""
    tile = Image.new("L", (size, size), 0)
    ImageDraw.Draw(tile).ellipse((0, 0, size - 1, size - 1), fill=255)
    mask = np.asarray(tile) > 0
    return np.ones((size, size), bool) if size <= 3 or not mask.any() else mask


def _de(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la = rgb2lab(np.array([[a]], np.float64) / 255.0)
    lb = rgb2lab(np.array([[b]], np.float64) / 255.0)
    return float(deltaE_ciede2000(la, lb)[0, 0])


class _Workspace:
    """The output folder in memory: lazily read planes, a sheet, and pending file ops."""

    def __init__(self, src_cut: Cut, out: Path) -> None:
        self.src = src_cut
        self.out = out
        self.planes = [k for k in KINDS if (out / k).is_dir()]
        self._cache: dict[tuple[str, str, str], np.ndarray] = {}
        self._dirty: set[tuple[str, str, str]] = set()
        self.deleted: set[tuple[str, str]] = set()
        self.added: list[tuple[str, str, str, int, int]] = []  # layer, new, source, dx, dy
        self.sheet: dict[int, dict[str, str | None]] = {f: dict(r) for f, r in src_cut.timesheet.rows.items()}

    def path(self, plane: str, layer: str, drawing: str) -> Path:
        return self.out / plane / f"{layer}_{drawing}.png"

    def has(self, plane: str, layer: str, drawing: str) -> bool:
        return (plane, layer, drawing) in self._cache or self.path(plane, layer, drawing).is_file()

    def read(self, plane: str, layer: str, drawing: str) -> np.ndarray:
        key = (plane, layer, drawing)
        if key not in self._cache:
            self._cache[key] = read_rgba(self.path(plane, layer, drawing)).copy()
        return self._cache[key]

    def edit(self, plane: str, layer: str, drawing: str) -> np.ndarray:
        arr = self.read(plane, layer, drawing)
        self._dirty.add((plane, layer, drawing))
        return arr

    def put(self, plane: str, layer: str, drawing: str, arr: np.ndarray) -> None:
        self._cache[(plane, layer, drawing)] = arr
        self._dirty.add((plane, layer, drawing))

    def flush(self) -> None:
        for plane, layer, d in sorted(self._dirty):
            if (layer, d) in self.deleted:
                continue
            Image.fromarray(self._cache[(plane, layer, d)], "RGBA").save(self.path(plane, layer, d), compress_level=3)
        for layer, d in sorted(self.deleted):
            for plane in self.planes:
                self.path(plane, layer, d).unlink(missing_ok=True)
        for layer, new, source, dx, dy in self.added:
            for plane in self.planes:
                src_path = self.src.path_for(plane, layer, source)
                if src_path is None:
                    continue
                arr = _shift(read_rgba(src_path), dx, dy)
                Image.fromarray(arr, "RGBA").save(self.path(plane, layer, new), compress_level=3)
        with (self.out / "timesheet.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            layers = self.src.timesheet.layers
            w.writerow(["frame", *layers])
            for frame in sorted(self.sheet):
                w.writerow([frame, *[self.sheet[frame].get(c) or "" for c in layers]])


class _Injector:
    def __init__(self, cut: Cut, out: Path, seed: int, max_per_drawing: int = MAX_PER_DRAWING, dust_on_paint: bool = False) -> None:
        self.cut = cut
        self.max_per_drawing = max_per_drawing
        self.dust_on_paint = dust_on_paint
        self.ws = _Workspace(cut, out)
        self.rng = np.random.default_rng(seed)
        self.palette = cut.palette
        self.k = cut.meta.height / 1080
        self.shadow_on_paint = cut.meta.shadow_on_paint_layer
        self.layers = list(cut.meta.layers)
        self.drawings: dict[str, list[str]] = {c: cut.drawings_on_disk("line", c) for c in self.layers}
        self.reserved_all: set[tuple[str, str]] = set()
        self.reserved_paint: set[tuple[str, str]] = set()
        self.occupied: dict[tuple[str, str], list[Box]] = {}
        self.counts: Counter[tuple[str, str]] = Counter()
        self.next_number: dict[str, int] = {c: max((int(d) for d in ds), default=0) + 1 for c, ds in self.drawings.items()}
        self.errors: list[TruthError] = []
        self.flicker_at: dict[str, list[int]] = {}  # layer -> drawing numbers already given a FLICKER

    # ------------------------------------------------------------ helpers
    def _perm(self, items: list) -> list:
        return [items[i] for i in self.rng.permutation(len(items))]

    def _candidates(self, kind: str) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for layer in self.layers:
            for d in self.drawings[layer]:
                key = (layer, d)
                if key in self.reserved_all or self.counts[key] >= self.max_per_drawing:
                    continue
                if kind in ("exclusive", "paint") and key in self.reserved_paint:
                    continue
                if kind == "exclusive" and self.counts[key]:
                    continue
                out.append(key)
        return self._perm(out)

    def _free(self, key: tuple[str, str], box: Box) -> bool:
        return all(not _overlap(box, b, BOX_PAD) for b in self.occupied.get(key, []))

    def _record(self, key: tuple[str, str], box: Box | None) -> None:
        self.counts[key] += 1
        if box is not None:
            self.occupied.setdefault(key, []).append(box)

    def _frames(self, layer: str, drawing: str) -> list[int]:
        return self.cut.timesheet.frames_showing(layer, drawing)

    def _regions(self, layer: str, d: str, min_area: int) -> list[tuple[str, np.ndarray, Box, int]]:
        paint = self.ws.read("paint", layer, d)
        opaque = paint[..., 3] == 255
        found: list[tuple[str, np.ndarray, Box, int]] = []
        for part in self.palette.parts:
            m = opaque & np.all(paint[..., :3] == part.normal, axis=2)
            if not m.any():
                continue
            n, cc, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=4)
            for c in range(1, n):
                x, y, w, h, a = (int(v) for v in stats[c])
                if a >= min_area:
                    found.append((part.name, cc == c, (x, y, x + w, y + h), a))
        return self._perm(found)

    def _off_colour(self, orig: tuple[int, int, int]) -> tuple[tuple[int, int, int], float]:
        lab = rgb2lab(np.array([[orig]], np.float64) / 255.0)[0, 0]
        palette_cols = [c for p in self.palette.parts for c in (p.normal, p.shadow, p.shadow2, p.highlight) if c is not None]
        for _ in range(1000):
            vec = self.rng.normal(size=3)
            vec /= np.linalg.norm(vec)
            cand = lab + vec * self.rng.uniform(*OFF_COLOR_DE)
            rgb = tuple(int(round(v * 255)) for v in lab2rgb(cand[None, None, :])[0, 0])
            de = _de(orig, rgb)  # type: ignore[arg-type]
            if OFF_COLOR_DE[0] <= de <= OFF_COLOR_DE[1] and all(_de(c, rgb) >= OFF_COLOR_DE[0] for c in palette_cols):  # type: ignore[arg-type]
                return rgb, de  # type: ignore[return-value]
        raise InjectionError(f"no off colour found near {orig}")

    def _line_points(self, layer: str, d: str) -> np.ndarray:
        line = self.ws.read("line", layer, d)
        return np.argwhere(line[..., 3] > 128)

    # ------------------------------------------------------------ pixel errors
    def wrong_color(self) -> TruthError | None:
        for key in self._candidates("paint"):
            layer, d = key
            for part, mask, box, _ in self._regions(layer, d, MIN_REGION_AREA):
                if not self._free(key, box):
                    continue
                orig = next(p.normal for p in self.palette.parts if p.name == part)
                # Off-palette only: a valid colour from another part is a FLICKER, not a WRONG_COLOR.
                new, de = self._off_colour(orig)
                note = f"recoloured to off-palette colour, dE {de:.1f}"
                self.ws.edit("paint", layer, d)[mask, :3] = new
                self._record(key, box)
                return TruthError(code="WRONG_COLOR", layer=layer, drawing=d, bbox=box, part=part, note=note,
                                  plane="paint", frames=self._frames(layer, d))
        return None

    def missed_paint(self) -> TruthError | None:
        for key in self._candidates("paint"):
            layer, d = key
            for part, mask, box, area in self._regions(layer, d, MIN_REGION_AREA):
                full = self.rng.random() < 0.5
                shape = mask.shape
                if full:
                    erase, ebox, note = mask, box, f"whole {part} region left unpainted"
                else:
                    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
                    r = min(math.sqrt(self.rng.uniform(*MISSED_BLOB_AREA) / math.pi), float(dist.max()) - 3)
                    if r < math.sqrt(MISSED_BLOB_AREA[0] / math.pi):
                        continue
                    pts = np.argwhere(dist >= r + 3)
                    cy, cx = (int(v) for v in pts[int(self.rng.integers(len(pts)))])
                    erase = _disk(shape, cy, cx, r)
                    ys, xs = np.nonzero(erase)
                    ebox = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
                    note = f"{int(erase.sum())} px blob of {part} left unpainted"
                if not self._free(key, ebox):
                    continue
                self.ws.edit("paint", layer, d)[erase] = 0
                for plane in ("shadow", "highlight"):
                    if self.ws.has(plane, layer, d):
                        self.ws.edit(plane, layer, d)[erase] = 0
                self._record(key, ebox)
                return TruthError(code="MISSED_PAINT", layer=layer, drawing=d, bbox=ebox, part=part, note=note,
                                  plane="paint", frames=self._frames(layer, d))
        return None

    def dust(self) -> TruthError | None:
        for key in self._candidates("line"):
            layer, d = key
            plane = "line" if self.rng.random() < 0.5 or key in self.reserved_paint or self.dust_on_paint else "paint"
            union = np.zeros(self.ws.read("line", layer, d).shape[:2], bool)
            # dust_on_paint: a cut painted edge to edge has no empty space, so dust may sit on the line layer anywhere the line
            # art is absent, over paint too (a paint-layer speck would merge into the opaque paint and could not be a separate mark)
            for p in (("line",) if self.dust_on_paint else ("line", "paint", "shadow")):
                if self.ws.has(p, layer, d):
                    union |= self.ws.read(p, layer, d)[..., 3] > 0
            size = 2 * DUST_GUARD + 1
            free = ~cv2.dilate(union.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))).astype(bool)
            free[:12, :] = free[-12:, :] = False
            free[:, :12] = free[:, -12:] = False
            pts = np.argwhere(free)
            if len(pts) == 0:
                continue
            cy0, cx0 = (int(v) for v in pts[int(self.rng.integers(len(pts)))])
            want = int(self.rng.integers(DUST_COUNT[0], DUST_COUNT[1] + 1))
            spread = int(40 * self.k) + 10
            placed: list[tuple[int, int, int]] = []
            for attempt in range(60):
                if len(placed) >= want:
                    break
                cy, cx = (cy0, cx0) if not placed else (cy0 + int(self.rng.integers(-spread, spread + 1)),
                                                        cx0 + int(self.rng.integers(-spread, spread + 1)))
                s = int(self.rng.integers(DUST_SIZE[0], DUST_SIZE[1] + 1))
                if not (0 <= cy < free.shape[0] and 0 <= cx < free.shape[1]) or not free[cy, cx]:
                    continue
                if any(math.hypot(cy - py, cx - px) < (s + ps) / 2 + 4 for py, px, ps in placed):
                    continue
                placed.append((cy, cx, s))
            colour = self.palette.line_color if plane == "line" else self.palette.parts[int(self.rng.integers(len(self.palette.parts)))].normal
            boxes: list[Box] = [(cx - s // 2, cy - s // 2, cx - s // 2 + s, cy - s // 2 + s) for cy, cx, s in placed]
            if not boxes:
                continue
            union_box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
            if not self._free(key, union_box):
                continue
            arr = self.ws.edit(plane, layer, d)
            for (_cy, _cx, s), b in zip(placed, boxes):
                arr[b[1]:b[3], b[0]:b[2]][_speck_mask(s)] = (*colour, 255)
            self._record(key, union_box)
            return TruthError(code="DUST", layer=layer, drawing=d, bbox=union_box, plane=plane, boxes=boxes,
                              note=f"{len(boxes)} speck{'' if len(boxes) == 1 else 's'} on {plane} layer", frames=self._frames(layer, d))
        return None

    @staticmethod
    def _simple_pass(mask: np.ndarray, cy: int, cx: int, r: float) -> bool:
        """True if one plain line passes through the window around (cy, cx) and the gap splits it in two."""
        big = int(math.ceil(r)) + 10
        h, w = mask.shape
        y0, y1, x0, x1 = cy - big, cy + big + 1, cx - big, cx + big + 1
        if y0 < 0 or x0 < 0 or y1 > h or x1 > w:
            return False
        local = mask[y0:y1, x0:x1].astype(np.uint8)
        if cv2.connectedComponents(local, connectivity=8)[0] != 2:
            return False
        ring = np.zeros_like(local)
        ring[:2, :] = ring[-2:, :] = 1
        ring[:, :2] = ring[:, -2:] = 1
        if cv2.connectedComponents(local & ring, connectivity=8)[0] != 3:
            return False
        after = local.copy()
        after[_disk(local.shape, big, big, r)] = 0
        return cv2.connectedComponents(after, connectivity=8)[0] == 3

    def line_gap(self) -> TruthError | None:
        for key in self._candidates("line"):
            layer, d = key
            pts = self._line_points(layer, d)
            if len(pts) == 0:
                continue
            line = self.ws.read("line", layer, d)
            mask = line[..., 3] > 128
            length = int(self.rng.integers(GAP_LENGTH[0], GAP_LENGTH[1] + 1))
            r = length / 2
            for i in self._perm(list(range(len(pts))))[:120]:
                cy, cx = (int(v) for v in pts[i])
                if not self._simple_pass(mask, cy, cx, r):
                    continue
                disk = _disk(mask.shape, cy, cx, r)
                erased = disk & (line[..., 3] > 0)
                ys, xs = np.nonzero(erased)
                box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
                if not self._free(key, box):
                    continue
                self.ws.edit("line", layer, d)[erased, 3] = 0
                note = f"{length} px gap"
                if self.rng.random() < 0.4 and key not in self.reserved_paint and self._leak(layer, d, cy, cx, r):
                    note += ", paint leaked through"
                self._record(key, box)
                return TruthError(code="LINE_GAP", layer=layer, drawing=d, bbox=box, plane="line", note=note,
                                  frames=self._frames(layer, d))
        return None

    def _leak(self, layer: str, d: str, cy: int, cx: int, r: float) -> bool:
        paint = self.ws.read("paint", layer, d)
        outer = _disk(paint.shape[:2], cy, cx, r + 6) & ~_disk(paint.shape[:2], cy, cx, r + 2)
        groups = Counter(tuple(int(v) for v in px) for px in paint[outer])
        opaque = [(c, n) for c, n in groups.items() if c[3] == 255 and n >= 5]
        if not opaque or len(groups) < 2:
            return False
        fill = max(opaque, key=lambda t: t[1])[0]
        if sum(n for c, n in groups.items() if c != fill and n >= 5) == 0:
            return False
        self.ws.edit("paint", layer, d)[_disk(paint.shape[:2], cy, cx, r + 1)] = fill
        return True

    def trace_left(self) -> TruthError | None:
        names = sorted(self.palette.trace_colors)
        for key in self._candidates("line"):
            layer, d = key
            pts = self._line_points(layer, d)
            if len(pts) == 0:
                continue
            line = self.ws.read("line", layer, d)
            for i in self._perm(list(range(len(pts))))[:40]:
                cy, cx = (int(v) for v in pts[i])
                r = int(self.rng.integers(TRACE_RADIUS[0], TRACE_RADIUS[1] + 1))
                hit = _disk(line.shape[:2], cy, cx, r) & (line[..., 3] > 0)
                if hit.sum() < 40:
                    continue
                ys, xs = np.nonzero(hit)
                box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
                if not self._free(key, box):
                    continue
                name = names[int(self.rng.integers(len(names)))]
                self.ws.edit("line", layer, d)[hit, :3] = self.palette.trace_colors[name]
                self._record(key, box)
                return TruthError(code="TRACE_LEFT", layer=layer, drawing=d, bbox=box, plane="line",
                                  note=f"{name} trace line segment", frames=self._frames(layer, d))
        return None

    def wrong_layer(self) -> TruthError | None:
        if self.shadow_on_paint or "shadow" not in self.ws.planes:
            return None
        variants = self._perm(["to_paint", "to_shadow"])
        for key in self._candidates("paint"):
            layer, d = key
            if not self.ws.has("shadow", layer, d):
                continue
            for variant in variants:
                if variant == "to_paint":
                    shadow = self.ws.read("shadow", layer, d)
                    n, cc, stats, _ = cv2.connectedComponentsWithStats((shadow[..., 3] > 0).astype(np.uint8), connectivity=8)
                    comps = [c for c in range(1, n) if stats[c, cv2.CC_STAT_AREA] >= MIN_SHADOW_AREA]
                    for c in self._perm(comps):
                        x, y, w, h, _a = (int(v) for v in stats[c])
                        box = (x, y, x + w, y + h)
                        if not self._free(key, box):
                            continue
                        m = cc == c
                        paint = self.ws.edit("paint", layer, d)
                        shadow = self.ws.edit("shadow", layer, d)
                        paint[m] = shadow[m]
                        shadow[m] = 0
                        self._record(key, box)
                        return TruthError(code="WRONG_LAYER", layer=layer, drawing=d, bbox=box, plane="paint",
                                          note="shadow blob moved onto the paint layer", frames=self._frames(layer, d))
                else:
                    for part, mask, rbox, _ in self._regions(layer, d, MIN_REGION_AREA):
                        dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
                        r = min(math.sqrt(self.rng.uniform(*WRONG_LAYER_BLOB_AREA) / math.pi), float(dist.max()) - 3)
                        if r < math.sqrt(WRONG_LAYER_BLOB_AREA[0] / math.pi):
                            continue
                        pts = np.argwhere(dist >= r + 3)
                        cy, cx = (int(v) for v in pts[int(self.rng.integers(len(pts)))])
                        blob = _disk(mask.shape, cy, cx, r)
                        ys, xs = np.nonzero(blob)
                        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
                        if not self._free(key, box):
                            continue
                        normal = next(p.normal for p in self.palette.parts if p.name == part)
                        self.ws.edit("shadow", layer, d)[blob] = (*normal, 255)
                        self._record(key, box)
                        return TruthError(code="WRONG_LAYER", layer=layer, drawing=d, bbox=box, part=part, plane="shadow",
                                          note=f"{part} normal colour painted onto the shadow layer",
                                          frames=self._frames(layer, d))
        return None

    # ------------------------------------------------------------ frame-level and cross-drawing errors
    def frame_order(self) -> TruthError | None:
        for variant in self._perm(["swap", "delete", "add"]):
            err = getattr(self, f"_fo_{variant}")()
            if err is not None:
                return err
        return None

    def _fo_swap(self) -> TruthError | None:
        for layer in self._perm(list(self.layers)):
            ds = self.drawings[layer]
            for i in self._perm(list(range(len(ds) - 1))):
                a, b = ds[i], ds[i + 1]
                if any((layer, x) in self.reserved_all or (layer, x) in self.reserved_paint or self.counts[(layer, x)] for x in (a, b)):
                    continue
                frames = sorted(set(self._frames(layer, a)) | set(self._frames(layer, b)))
                for f in frames:
                    cell = self.ws.sheet[f][layer]
                    self.ws.sheet[f][layer] = b if cell == a else a
                self.reserved_all.update({(layer, a), (layer, b)})
                self.counts[(layer, a)] += 1
                self.counts[(layer, b)] += 1
                return TruthError(code="FRAME_ORDER", layer=layer, drawing=a, drawings=[a, b], frames=frames,
                                  note=f"drawing numbers {a} and {b} swapped on the timing sheet")
        return None

    def _fo_delete(self) -> TruthError | None:
        for key in self._candidates("exclusive"):
            layer, d = key
            frames = self._frames(layer, d)
            if not frames:
                continue
            self.ws.deleted.add(key)
            self.reserved_all.add(key)
            self.counts[key] += 1
            return TruthError(code="FRAME_ORDER", layer=layer, drawing=d, frames=frames,
                              note=f"{layer}_{d} referenced on the sheet but file deleted")
        return None

    def _fo_add(self) -> TruthError | None:
        layer = self.layers[int(self.rng.integers(len(self.layers)))]
        source = self.drawings[layer][int(self.rng.integers(len(self.drawings[layer])))]
        new = f"{self.next_number[layer]:04d}"
        self.next_number[layer] += 1
        self.ws.added.append((layer, new, source, int(30 * self.k), int(10 * self.k)))
        return TruthError(code="FRAME_ORDER", layer=layer, drawing=new,
                          note=f"{layer}_{new} exists but is not on the sheet (offset copy of {source})")

    def registration(self) -> TruthError | None:
        for key in self._candidates("exclusive"):
            layer, d = key
            while True:
                mag, ang = self.rng.uniform(*SHIFT_RANGE), self.rng.uniform(0, math.tau)
                dx, dy = int(round(mag * math.cos(ang))), int(round(mag * math.sin(ang)))
                if SHIFT_RANGE[0] <= math.hypot(dx, dy) <= SHIFT_RANGE[1]:
                    break
            for plane in self.ws.planes:
                if self.ws.has(plane, layer, d):
                    self.ws.put(plane, layer, d, _shift(self.ws.read(plane, layer, d), dx, dy))
            alpha = self.ws.read("line", layer, d)[..., 3] > 0
            ys, xs = np.nonzero(alpha)
            box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
            self.reserved_all.add(key)
            self.counts[key] += 1
            return TruthError(code="REGISTRATION", layer=layer, drawing=d, bbox=box, frames=self._frames(layer, d),
                              note=f"all layers shifted by ({dx}, {dy}) px")
        return None

    def flicker(self) -> TruthError | None:
        for key in self._candidates("exclusive"):
            layer, d = key
            i = int(d)
            prev, nxt = f"{i - 1:04d}", f"{i + 1:04d}"
            if prev not in self.drawings[layer] or nxt not in self.drawings[layer]:
                continue
            if (layer, prev) in self.reserved_all or (layer, nxt) in self.reserved_all:
                continue
            if any(abs(i - j) <= FLICKER_MIN_BETWEEN for j in self.flicker_at.get(layer, [])):
                continue  # fewer than three drawings between two flickers
            for part, mask, box, _ in self._regions(layer, d, MIN_REGION_AREA):
                others = [p for p in self.palette.parts if p.name != part]
                other = others[int(self.rng.integers(len(others)))]
                self.ws.edit("paint", layer, d)[mask, :3] = other.normal
                self.flicker_at.setdefault(layer, []).append(i)
                self.reserved_all.add(key)
                self.reserved_paint.update({(layer, prev), (layer, nxt)})
                self.counts[key] += 1
                return TruthError(code="FLICKER", layer=layer, drawing=d, bbox=box, part=part, plane="paint",
                                  frames=self._frames(layer, d),
                                  note=f"{part} shows {other.name} colour on this drawing only")
        return None


def _allocate(n: int, codes: list[str], rng: np.random.Generator) -> dict[str, int]:
    base, extra = divmod(n, len(codes))
    counts = {c: base for c in codes}
    if extra:
        for i in rng.choice(len(codes), size=extra, replace=False):
            counts[codes[int(i)]] += 1
    return counts


def inject_errors(
    src: str | Path, out: str | Path, n_errors: int = 20, seed: int = 7, *,
    max_per_drawing: int = MAX_PER_DRAWING, skip: Sequence[str] = (), dust_on_paint: bool = False,
) -> Truth:
    """Copy ``src`` to ``out`` and inject ``n_errors`` known errors. ``src`` is never modified.

    For cuts that are not a character on a transparent background (a converted screenshot is one drawing, painted edge to
    edge): ``max_per_drawing`` raises the per-drawing cap (default 3), ``skip`` leaves codes out (FLICKER, REGISTRATION and
    FRAME_ORDER need several drawings), and ``dust_on_paint`` lets DUST sit on the line layer over painted areas.
    """
    unknown = sorted(set(skip) - set(CODES))
    if unknown:
        raise ValueError(f"unknown error code(s) to skip: {', '.join(unknown)}; known: {', '.join(CODES)}")
    if max_per_drawing < 1:
        raise ValueError("max_per_drawing must be at least 1")
    src_p, out_p = Path(src), Path(out)
    cut = load_cut(src_p)
    if out_p.exists() and any(out_p.iterdir()):
        raise FileExistsError(f"{out_p} already exists and is not empty; refusing to overwrite")
    if out_p.resolve() == src_p.resolve() or src_p.resolve() in out_p.resolve().parents:
        raise ValueError("output folder must be outside the source cut")
    shutil.copytree(src_p, out_p, dirs_exist_ok=True)

    inj = _Injector(cut, out_p, seed, max_per_drawing, dust_on_paint)
    codes = [c for c in CODES if c not in skip and not (c == "WRONG_LAYER" and (cut.meta.shadow_on_paint_layer or "shadow" not in inj.ws.planes))]
    if not codes:
        raise ValueError("every error code was skipped: nothing to inject")
    counts = _allocate(n_errors, codes, inj.rng)
    order = [c for c in PHASE1 if c in counts for _ in range(counts[c])]
    rest = [c for c in codes if c not in PHASE1 for _ in range(counts[c])]
    order += inj._perm(rest)

    handlers = {
        "WRONG_COLOR": inj.wrong_color, "MISSED_PAINT": inj.missed_paint, "DUST": inj.dust,
        "LINE_GAP": inj.line_gap, "WRONG_LAYER": inj.wrong_layer, "FRAME_ORDER": inj.frame_order,
        "REGISTRATION": inj.registration, "FLICKER": inj.flicker, "TRACE_LEFT": inj.trace_left,
    }
    for code in order:
        err = handlers[code]()
        if err is None:
            raise InjectionError(f"could not place a {code} error; the cut is too small for {n_errors} errors")
        inj.errors.append(err)

    inj.ws.flush()
    truth = Truth(cut_id=cut.meta.cut_id, errors=inj.errors)
    write_truth(truth, out_p / "truth.json")
    return truth
