"""Injector for SHAPE_JUMP (SPEC 7.16). Kept apart from ``inject.py`` so older eval sets stay byte-for-byte what they were.

Only the shadow, second-shadow or highlight file of one drawing is changed (the line and paint files are never touched, so the line
art stays steady): the plane is moved by 14 to 30 px, or a blob of it is erased, or a blob is added where there is none. The truth
box is the changed area. Drawings are picked at random among those that have a neighbour on each side; whether the check can judge
them (steady line art) is not a condition of the injection, so the recall that ``judgeable`` explains is honest.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from animecheck import config
from animecheck.checks import shape_jump as sj
from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.synthetic.truth import Truth, TruthError, write_truth

VARIANTS = ("shift", "erase", "add")


class ShapeInjectionError(ValueError):
    pass


def _save(path: Path, arr: np.ndarray) -> None:
    Image.fromarray(arr, "RGBA").save(path, compress_level=3)


def _bbox(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.nonzero(mask)
    return None if len(ys) == 0 else (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


class _Injector:
    def __init__(self, cut, out: Path, seed: int) -> None:  # type: ignore[no-untyped-def]
        self.cut, self.out, self.rng = cut, out, np.random.default_rng(seed)
        self.used: set[tuple[str, str, str]] = set()
        self.errors: list[TruthError] = []

    def candidates(self) -> list[tuple[str, str, str]]:
        """(layer, plane, drawing) with a neighbour on each side, in random order."""
        out = []
        for layer in self.cut.timesheet.layers:
            if self.cut.is_skipped(layer):
                continue
            for plane in config.SHAPE_PLANES:
                seq = sj.ShapeJumpCheck._sequence(self.cut, layer, plane)
                out += [(layer, plane, d) for d in seq[1:-1] if (layer, plane, d) not in self.used]
        return [out[i] for i in self.rng.permutation(len(out))]

    def place(self, variant: str) -> bool:
        for layer, plane, d in self.candidates():
            path = self.out / plane / f"{layer}_{d}.png"
            arr = read_rgba(self.cut.path_for(plane, layer, d)).copy()
            before = arr[..., 3] > 128
            if not before.any():
                continue
            after = self._change(arr, variant)
            if after is None:
                continue
            box = _bbox(before ^ (arr[..., 3] > 128))
            if box is None:
                continue
            _save(path, arr)
            self.used.add((layer, plane, d))
            self.errors.append(TruthError(code="SHAPE_JUMP", layer=layer, drawing=d, bbox=box, plane=plane, note=f"{plane} {variant}",
                                          frames=self.cut.timesheet.frames_showing(layer, d)))
            return True
        return False

    def _change(self, arr: np.ndarray, variant: str) -> bool | None:
        h, w = arr.shape[:2]
        mask = arr[..., 3] > 128
        if variant == "shift":
            dist = int(self.rng.integers(14, 31))
            ang = float(self.rng.uniform(0, 2 * np.pi))
            dx, dy = round(dist * np.cos(ang)), round(dist * np.sin(ang))
            arr[:] = _shift_rgba(arr, dx, dy)
            return True
        if variant == "erase":
            count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
            blobs = [i for i in range(1, count) if 400 <= stats[i, cv2.CC_STAT_AREA] <= 20000]
            if blobs:
                i = blobs[int(self.rng.integers(len(blobs)))]
                arr[labels == i] = 0
                return True
            dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
            ys, xs = np.nonzero(dist >= 32)
            if len(ys) == 0:
                return None
            j = int(self.rng.integers(len(ys)))
            yy, xx = np.ogrid[:h, :w]
            arr[(yy - ys[j]) ** 2 + (xx - xs[j]) ** 2 <= 30 * 30] = 0
            return True
        # add: a disc of the plane's own colour where the plane is nowhere near
        far = ~cv2.dilate(mask.astype(np.uint8), np.ones((121, 121), np.uint8)).astype(bool)
        far[:60] = far[-60:] = False
        far[:, :60] = far[:, -60:] = False
        ys, xs = np.nonzero(far)
        if len(ys) == 0:
            return None
        j = int(self.rng.integers(len(ys)))
        colour = arr[mask][int(self.rng.integers(int(mask.sum())))]
        yy, xx = np.ogrid[:h, :w]
        arr[(yy - ys[j]) ** 2 + (xx - xs[j]) ** 2 <= 28 * 28] = colour
        return True


def _shift_rgba(arr: np.ndarray, dx: int, dy: int) -> np.ndarray:
    h, w = arr.shape[:2]
    out = np.zeros_like(arr)
    x0, x1, y0, y1 = max(0, dx), min(w, w + dx), max(0, dy), min(h, h + dy)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = arr[y0 - dy : y1 - dy, x0 - dx : x1 - dx]
    return out


def inject_shape(src: str | Path, out: str | Path, n: int = 3, seed: int = 7) -> Truth:
    """Copy ``src`` to ``out`` and damage ``n`` plane files (cycling shift, erase, add); writes truth.json."""
    src_p, out_p = Path(src), Path(out)
    if out_p.exists() and any(out_p.iterdir()):
        raise FileExistsError(f"{out_p} already exists and is not empty; refusing to overwrite")
    cut = load_cut(src_p)
    shutil.copytree(src_p, out_p, dirs_exist_ok=True)
    inj = _Injector(cut, out_p, seed)
    for k in range(n):
        if not inj.place(VARIANTS[k % 3]):
            raise ShapeInjectionError(f"could not place SHAPE_JUMP error {k + 1} in this cut (needs a layer with three or more drawings that have a shadow or highlight file)")
    truth = Truth(cut_id=cut.meta.cut_id, errors=inj.errors)
    write_truth(truth, out_p / "truth.json")
    return truth
