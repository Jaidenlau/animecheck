"""Injector for the Step 24 error codes (SEMI_TRANSPARENT, LINE_COLOR, ALPHA_HOLE, CANVAS_SPEC, NAMING, LAYER_COUNT).

Kept apart from ``inject.py`` so that the older eval sets (and the demo) stay byte-for-byte what they were. ``add_studio_profile`` gives a
clean cut a ``studio_profile.json`` that every file of the cut already satisfies (the same size, a 300 dpi tag written into every PNG, 8 bits,
the v0 naming), and ``inject_extra`` then breaks it in known places and writes ``truth.json``.
"""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from animecheck.io.cut_folder import KINDS, load_cut, read_rgba
from animecheck.synthetic.truth import Box, Truth, TruthError, write_truth

EXTRA_CODES: tuple[str, ...] = ("SEMI_TRANSPARENT", "LINE_COLOR", "ALPHA_HOLE", "CANVAS_SPEC", "NAMING", "LAYER_COUNT")
DPI = 300
OFF_LINE = (150, 40, 200)  # a violet no palette in the generators allows
LAYER_PATTERN = r"^[A-Z]$"


class ExtraInjectionError(ValueError):
    pass


def _save(path: Path, arr: np.ndarray, dpi: int | None = DPI) -> None:
    Image.fromarray(arr, "RGBA").save(path, dpi=(dpi, dpi) if dpi else None, compress_level=3)


def add_studio_profile(cut_dir: str | Path) -> None:
    """Write studio_profile.json and tag every drawing PNG with 300 dpi, in place. For a cut that is a COPY made for testing."""
    root = Path(cut_dir)
    cut = load_cut(root)
    for kind in KINDS:
        for layer in cut.files.get(kind, {}):
            for p in cut.files[kind][layer].values():
                _save(p, read_rgba(p).copy())
    profile = {"studio": "test", "canvas": {"width": cut.meta.width, "height": cut.meta.height, "dpi": DPI, "bit_depth": 8}, "naming": {"layer_pattern": LAYER_PATTERN}}
    (root / "studio_profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")


class _Extra:
    def __init__(self, src_cut, out: Path, seed: int) -> None:  # type: ignore[no-untyped-def]
        self.cut, self.out = src_cut, out
        self.rng = np.random.default_rng(seed)
        self.used: set[tuple[str, str]] = set()  # (layer, drawing) already damaged: one damage per drawing keeps the truth unambiguous
        self.errors: list[TruthError] = []

    def drawings(self) -> list[tuple[str, str]]:
        out = [(la, d) for la in self.cut.meta.layers if not self.cut.is_skipped(la) for d in self.cut.drawings_on_disk("paint", la)]
        out = [k for k in out if k not in self.used]
        return [out[i] for i in self.rng.permutation(len(out))]

    def path(self, plane: str, layer: str, d: str) -> Path:
        return self.out / plane / f"{layer}_{d}.png"

    def interior(self, alpha: np.ndarray, need: float, avoid: np.ndarray | None = None) -> tuple[int, int, float] | None:
        """A pixel at least ``need`` px inside the solid area (and away from ``avoid``), picked at random, with its distance."""
        solid = alpha >= 250
        if avoid is not None:
            solid &= ~cv2.dilate(avoid.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        dist = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 5)
        ys, xs = np.nonzero(dist >= need)
        if len(ys) == 0:
            return None
        i = int(self.rng.integers(len(ys)))
        return int(ys[i]), int(xs[i]), float(dist[ys[i], xs[i]])

    def record(self, code: str, layer: str, d: str, box: Box | None, note: str, plane: str | None = None) -> None:
        self.used.add((layer, d))
        self.errors.append(TruthError(code=code, layer=layer, drawing=d, bbox=box, note=note, plane=plane, frames=self.cut.timesheet.frames_showing(layer, d)))

    # -- pixel errors -------------------------------------------------------------------------------------
    def semi_transparent(self) -> bool:
        for layer, d in self.drawings():
            paint = read_rgba(self.cut.path_for("paint", layer, d)).copy()
            spot = self.interior(paint[..., 3], 14)
            if spot is None:
                continue
            cy, cx, dist = spot
            r = int(min(dist - 3, 28))
            yy, xx = np.ogrid[: paint.shape[0], : paint.shape[1]]
            disc = (yy - cy) ** 2 + (xx - cx) ** 2 <= r * r
            paint[disc, 3] = 128
            _save(self.path("paint", layer, d), paint)
            self.record("SEMI_TRANSPARENT", layer, d, (cx - r, cy - r, cx + r + 1, cy + r + 1), f"disc r={r} at 50% opacity", "paint")
            return True
        return False

    def line_color(self) -> bool:
        for layer, d in self.drawings():
            line = read_rgba(self.cut.path_for("line", layer, d)).copy()
            ys, xs = np.nonzero(line[..., 3] >= 250)
            if len(ys) < 400:
                continue
            i = int(self.rng.integers(len(ys)))
            cy, cx = int(ys[i]), int(xs[i])
            yy, xx = np.ogrid[: line.shape[0], : line.shape[1]]
            disc = ((yy - cy) ** 2 + (xx - cx) ** 2 <= 12 * 12) & (line[..., 3] > 0)
            if int((disc & (line[..., 3] >= 128)).sum()) < 40:
                continue
            line[disc, :3] = OFF_LINE
            ys2, xs2 = np.nonzero(disc)
            _save(self.path("line", layer, d), line)
            self.record("LINE_COLOR", layer, d, (int(xs2.min()), int(ys2.min()), int(xs2.max()) + 1, int(ys2.max()) + 1), "line recoloured violet", "line")
            return True
        return False

    def alpha_hole(self, variant: int) -> bool:
        for layer, d in self.drawings():
            paint = read_rgba(self.cut.path_for("paint", layer, d)).copy()
            line = read_rgba(self.cut.path_for("line", layer, d))
            if variant == 0:  # a pinhole in solid paint, far from any line
                spot = self.interior(paint[..., 3], 9, avoid=line[..., 3] > 0)
                if spot is None:
                    continue
                cy, cx, _ = spot
                yy, xx = np.ogrid[: paint.shape[0], : paint.shape[1]]
                disc = (yy - cy) ** 2 + (xx - cx) ** 2 <= 2.2 ** 2
                for plane in ("paint", "shadow", "shadow2", "highlight"):
                    p = self.cut.path_for(plane, layer, d)
                    if p is not None:
                        arr = paint if plane == "paint" else read_rgba(p).copy()
                        arr[disc, 3] = 0
                        _save(self.path(plane, layer, d), arr)
                ys2, xs2 = np.nonzero(disc)
                self.record("ALPHA_HOLE", layer, d, (int(xs2.min()), int(ys2.min()), int(xs2.max()) + 1, int(ys2.max()) + 1), "pinhole in solid paint", "paint")
                return True
            empty = (paint[..., 3] == 0) & ~cv2.dilate((line[..., 3] > 0).astype(np.uint8), np.ones((121, 121), np.uint8)).astype(bool)
            empty &= ~cv2.dilate((paint[..., 3] > 0).astype(np.uint8), np.ones((61, 61), np.uint8)).astype(bool)
            ys, xs = np.nonzero(empty)
            if len(ys) == 0:
                continue
            i = int(self.rng.integers(len(ys)))
            cy, cx = int(ys[i]), int(xs[i])
            part = self.cut.palette.parts[int(self.rng.integers(len(self.cut.palette.parts)))]
            yy, xx = np.ogrid[: paint.shape[0], : paint.shape[1]]
            disc = (yy - cy) ** 2 + (xx - cx) ** 2 <= 24 * 24
            paint[disc] = (*part.normal, 255)
            _save(self.path("paint", layer, d), paint)
            self.record("ALPHA_HOLE", layer, d, (cx - 24, cy - 24, cx + 25, cy + 25), "paint island in empty space", "paint")
            return True
        return False

    # -- file and sheet errors ----------------------------------------------------------------------------
    def canvas_spec(self, variant: int) -> bool:
        for layer, d in self.drawings():
            if variant == 0:  # a different size
                arr = read_rgba(self.path("paint", layer, d)).copy()
                _save(self.path("paint", layer, d), arr[:, :-8])
                note = "paint file 8 px too narrow"
            else:  # no dpi tag
                _save(self.path("line", layer, d), read_rgba(self.path("line", layer, d)).copy(), dpi=None)
                note = "line file without its dpi tag"
            self.record("CANVAS_SPEC", layer, d, None, note)
            return True
        return False

    def naming(self, variant: int) -> bool:
        if variant == 0:  # a stray copy next to a drawing
            for layer, d in self.drawings():
                shutil.copy(self.path("paint", layer, d), self.out / "paint" / f"{layer}_{d}_copy.png")
                self.record("NAMING", layer, d, None, f"stray file {layer}_{d}_copy.png")
                return True
            return False
        layers = [la for la in self.cut.meta.layers if (la, "") not in self.used]  # a layer name the studio's pattern rejects
        if not layers:
            return False
        layer = layers[int(self.rng.integers(len(layers)))]
        meta = json.loads((self.out / "cut.json").read_text(encoding="utf-8"))
        meta.setdefault("layer_names", {})[layer] = f"セル{layer}番"
        (self.out / "cut.json").write_text(json.dumps(meta), encoding="utf-8")
        self.used.add((layer, ""))
        self.errors.append(TruthError(code="NAMING", layer=layer, drawing="", note="layer renamed against the pattern"))
        return True

    def layer_count(self, variant: int) -> bool:
        sheet = self.out / "timesheet.csv"
        rows = list(csv.reader(sheet.open(encoding="utf-8")))
        if variant == 0:  # a layer in the cut with no column on the sheet
            if len(self.cut.timesheet.layers) < 2:
                return False
            layers = [la for la in self.cut.timesheet.layers if (la, "") not in self.used]
            if not layers:
                return False
            layer = layers[-1]
            k = rows[0].index(layer)
            for r in rows:
                del r[k]
            note = f"column {layer} removed from the sheet"
        else:  # a layer on the sheet with no drawing files
            layer = "Z"
            if layer in self.cut.meta.layers:
                return False
            for i, r in enumerate(rows):
                r.append(layer if i == 0 else "0001")
            meta = json.loads((self.out / "cut.json").read_text(encoding="utf-8"))
            meta["layers"] = [*meta["layers"], layer]
            (self.out / "cut.json").write_text(json.dumps(meta), encoding="utf-8")
            note = "layer Z on the sheet with no files"
        with sheet.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
        self.used.add((layer, ""))
        self.errors.append(TruthError(code="LAYER_COUNT", layer=layer, drawing="", note=note))
        return True


def inject_extra(src: str | Path, out: str | Path, n_per_code: int = 3, seed: int = 7, codes: tuple[str, ...] = EXTRA_CODES) -> Truth:
    """Copy ``src`` (a cut that already has a studio profile: see ``add_studio_profile``) to ``out`` and damage it ``n_per_code`` times per code."""
    src_p, out_p = Path(src), Path(out)
    if out_p.exists() and any(out_p.iterdir()):
        raise FileExistsError(f"{out_p} already exists and is not empty; refusing to overwrite")
    cut = load_cut(src_p)
    shutil.copytree(src_p, out_p, dirs_exist_ok=True)
    inj = _Extra(cut, out_p, seed)
    for code in codes:
        if code not in EXTRA_CODES:
            raise ValueError(f"not a Step 24 code: {code}")
        for k in range(n_per_code):
            ok = {
                "SEMI_TRANSPARENT": lambda: inj.semi_transparent(), "LINE_COLOR": lambda: inj.line_color(),
                "ALPHA_HOLE": lambda: inj.alpha_hole(k % 2), "CANVAS_SPEC": lambda: inj.canvas_spec(k % 2),
                "NAMING": lambda: inj.naming(k % 2), "LAYER_COUNT": lambda: inj.layer_count(k % 2),
            }[code]()
            if not ok:
                raise ExtraInjectionError(f"could not place {code} error {k + 1} in this cut")
    truth = Truth(cut_id=cut.meta.cut_id, errors=inj.errors)
    write_truth(truth, out_p / "truth.json")
    return truth
