"""Turn a real anime screenshot into an approximate one-drawing cel cut, so the checks can be tried on real detail.

This is a test-data adapter, not a restoration: a screenshot has no cel layers, so everything here is a guess, and the
output is only as good as the guess. It writes the v0 cut folder of SPEC 4 (``cut.json``, ``palette.json``, ``timesheet.csv``,
``line/A_0001.png``, ``paint/A_0001.png``) and never touches the source image.

What it does
------------
* **Line layer.** Pixels darker than their neighbourhood (adaptive threshold) that are also thin dark features (black-hat
  filter), so hair strands and outlines stay while the edge band of a big dark area does not. Specks under a few pixels go.
* **Paint layer.** The picture is smoothed (bilateral), quantised to a few colours (k-means in Lab, near-identical colours
  merged), and cleaned with a majority filter, so every region is one flat colour with hard edges (no anti-aliasing inside
  regions). The pixels under a line take the region next to them, as paint runs under line art in a real cut. The whole
  frame is painted, background included: a screenshot has no transparent cel.
* **Palette.** One part per region colour, biggest first (``color_01``, 色01 ...), normal colour only. There is no shadow
  layer, so ``shadow_on_paint_layer`` is true and the wrong-layer check is skipped.
* **Timesheet.** One drawing on one frame.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from skimage.color import deltaE_ciede2000

from animecheck.schemas import CutMeta, Palette, PalettePart

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
MIN_SIDE_PX = 64
MAX_SIDE_PX = 8192


class FrameParams(BaseModel):
    """The knobs of the conversion. The defaults are a starting point for 1080p screenshots, not a tuned answer."""

    colors: int = Field(default=12, ge=2, le=32)  # k-means clusters before near-identical ones are merged
    merge_delta_e: float = Field(default=6.0, gt=0)  # clusters closer than this (CIEDE2000) become one part
    line_block_frac: float = 0.012  # adaptive-threshold window as a fraction of the longer side
    line_offset: int = 7  # a pixel is line only if it is this much darker than its window's mean (0 to 255)
    line_max_lum: int = 150  # ...and no lighter than this
    line_thin_frac: float = 0.0045  # thin means narrower than this fraction of the longer side (about 9 px at 1080p)
    line_thin_min: int = 14  # black-hat response (how much darker than the surroundings) a thin feature needs
    line_min_px: int = 6  # smaller specks are not line art
    smooth_sigma_color: float = 35.0  # bilateral filter before quantising
    fringe_px: int = 1  # the soft edge just beside a line is dark-ish too: this halo counts as under the line, not as paint
    majority_px: int = 5  # odd window of the majority filter that makes regions flat and hard-edged
    sample_px: int = 150_000  # pixels the clusters are fitted on
    seed: int = 0


def safe_name(stem: str) -> str:
    """A folder-name-safe form of a file stem (letters, digits, dash, underscore)."""
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return s or "frame"


def load_image(path: Path) -> np.ndarray:
    """The picture as (H, W, 3) uint8 RGB. Transparency is flattened onto white; EXIF rotation is applied."""
    if not path.is_file():
        raise ValueError(f"not a file: {path}")
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                bg.alpha_composite(im)
                im = bg
            rgb = np.asarray(im.convert("RGB")).copy()
    except OSError as e:
        raise ValueError(f"cannot read {path.name} as an image: {e}") from e
    h, w = rgb.shape[:2]
    if min(h, w) < MIN_SIDE_PX or max(h, w) > MAX_SIDE_PX:
        raise ValueError(f"{path.name} is {w}x{h}: the converter takes images from {MIN_SIDE_PX} to {MAX_SIDE_PX} px a side")
    return rgb


def _odd(n: float, low: int = 3) -> int:
    k = max(low, int(round(n)))
    return k if k % 2 else k + 1


def extract_lines(rgb: np.ndarray, p: FrameParams) -> np.ndarray:
    """Boolean line mask: dark thin edges, hair strands kept."""
    h, w = rgb.shape[:2]
    longest = max(h, w)
    gray = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (0, 0), 0.8)
    darker = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, _odd(p.line_block_frac * longest, 11), p.line_offset) > 0
    thin_k = _odd(2 * p.line_thin_frac * longest + 1, 5)
    thin = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (thin_k, thin_k))) >= p.line_thin_min
    mask = darker & thin & (gray <= p.line_max_lum)
    n, comp, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= p.line_min_px
    return keep[comp]


def _with_halo(lines: np.ndarray, px: int) -> np.ndarray:
    if px <= 0 or not lines.any():
        return lines
    k = 2 * px + 1
    return cv2.dilate(lines.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)


def _lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)


def _nearest(lab: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """Index of the nearest centre for every pixel (chunked so a large frame does not build a huge distance table)."""
    flat = lab.reshape(-1, 3)
    out = np.empty(len(flat), np.uint8)
    for i in range(0, len(flat), 262_144):
        d = ((flat[i : i + 262_144, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        out[i : i + 262_144] = d.argmin(axis=1)
    return out.reshape(lab.shape[:2])


def _merge_close(centers: np.ndarray, max_de: float) -> np.ndarray:
    """Group cluster centres closer than ``max_de`` (CIEDE2000); returns a group id per centre."""
    # OpenCV's 8-bit Lab (L 0-255, a and b offset by 128) is converted back to the real scale before comparing
    cv_lab = centers.reshape(1, -1, 3)
    true_lab = np.stack([cv_lab[..., 0] * 100 / 255, cv_lab[..., 1] - 128, cv_lab[..., 2] - 128], axis=-1).reshape(-1, 3)
    n = len(centers)
    group = list(range(n))

    def find(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            if float(deltaE_ciede2000(true_lab[i], true_lab[j])) < max_de:
                a, b = find(i), find(j)
                if a != b:
                    group[max(a, b)] = min(a, b)
    return np.array([find(i) for i in range(n)])


def flatten_paint(rgb: np.ndarray, lines: np.ndarray, p: FrameParams) -> tuple[np.ndarray, np.ndarray]:
    """Flat colour regions: ``(labels (H, W) uint8, colours (K, 3) uint8)``, colours biggest region first."""
    lines = _with_halo(lines, p.fringe_px)  # from here on "lines" also covers the soft edge beside them
    smooth = cv2.bilateralFilter(rgb, 7, p.smooth_sigma_color, 7)
    lab = _lab(smooth)
    rng = np.random.default_rng(p.seed)
    free = np.flatnonzero(~lines.ravel())
    pool = free if len(free) else np.arange(lines.size)
    take = rng.choice(pool, size=min(p.sample_px, len(pool)), replace=False)
    sample = lab.reshape(-1, 3)[take]
    k = min(p.colors, len(np.unique(sample, axis=0)))
    cv2.setRNGSeed(p.seed)
    _, _, centers = cv2.kmeans(sample, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.5), 3, cv2.KMEANS_PP_CENTERS)
    raw = _nearest(lab, centers)
    group = _merge_close(centers, p.merge_delta_e)
    merged = group[raw]  # one id per merged group
    ids, merged = np.unique(merged, return_inverse=True)
    merged = merged.reshape(raw.shape)
    # order the groups by lightness so the majority filter below (a median of the indices) blends neighbours sensibly
    light = np.array([lab[..., 0][merged == i].mean() if (merged == i).any() else 0 for i in range(len(ids))])
    order = np.argsort(light)
    rank = np.empty(len(ids), np.uint8)
    rank[order] = np.arange(len(ids))
    labels = rank[merged]
    if p.majority_px > 1:
        labels = cv2.medianBlur(labels, p.majority_px)
    labels = _fill_under_lines(labels, lines)
    n = int(labels.max()) + 1
    colours = np.zeros((n, 3), np.uint8)
    for i in range(n):
        sel = (labels == i) & ~lines
        if not sel.any():
            sel = labels == i
        colours[i] = np.round(rgb[sel].mean(axis=0)).astype(np.uint8) if sel.any() else 0
    # drop labels that ended up empty, then put the biggest region first
    used = np.flatnonzero(np.bincount(labels.ravel(), minlength=n) > 0)
    remap = np.zeros(n, np.int64)
    remap[used] = np.arange(len(used))
    labels, colours = remap[labels].astype(np.uint8), colours[used]
    by_size = np.argsort(-np.bincount(labels.ravel(), minlength=len(colours)), kind="stable")
    rank2 = np.empty(len(by_size), np.uint8)
    rank2[by_size] = np.arange(len(by_size))
    return rank2[labels], colours[by_size]


def _fill_under_lines(labels: np.ndarray, lines: np.ndarray) -> np.ndarray:
    """Pixels under a line take the label of the nearest pixel that is not under a line."""
    if not lines.any() or lines.all():
        return labels
    src = lines.astype(np.uint8)
    _, nearest = cv2.distanceTransformWithLabels(src, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
    free_idx = np.flatnonzero(src.ravel() == 0)  # DIST_LABEL_PIXEL numbers the zero pixels 1, 2, ... in raster order
    out = labels.copy().ravel()
    where = np.flatnonzero(src.ravel() != 0)
    out[where] = labels.ravel()[free_idx[nearest.ravel()[where] - 1]]
    return out.reshape(labels.shape)


def build_palette(character: str, colours: np.ndarray, line_color: tuple[int, int, int]) -> Palette:
    parts = [
        PalettePart(name=f"color_{i + 1:02d}", name_ja=f"色{i + 1:02d}", normal=tuple(int(c) for c in rgb))  # type: ignore[arg-type]
        for i, rgb in enumerate(colours)
    ]
    return Palette(character=character, parts=parts, line_color=line_color,
                   trace_colors={"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)})  # type: ignore[arg-type]


def _line_color(rgb: np.ndarray, lines: np.ndarray) -> tuple[int, int, int]:
    """The colour the lines are drawn in: the median of the line pixels, kept dark (a screenshot's outline is nearly black)."""
    if lines.sum() < 20:
        return (20, 15, 15)
    med = np.median(rgb[lines], axis=0)
    return tuple(int(min(v, 70)) for v in med)  # type: ignore[return-value]


def frame_to_cut(image: Path, out: Path, params: FrameParams | None = None, cut_id: str | None = None) -> Path:
    """Write a one-drawing cut folder to ``out`` (new or empty) from a screenshot. The image is only read."""
    p = params or FrameParams()
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} already exists and is not empty; refusing to overwrite")
    rgb = load_image(Path(image))
    h, w = rgb.shape[:2]
    lines = extract_lines(rgb, p)
    labels, colours = flatten_paint(rgb, lines, p)
    line_color = _line_color(rgb, lines)
    name = cut_id or safe_name(Path(image).stem)

    for sub in ("line", "paint"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    line_img = np.zeros((h, w, 4), np.uint8)
    line_img[..., :3] = line_color
    line_img[..., 3] = np.where(lines, 255, 0)
    paint_img = np.empty((h, w, 4), np.uint8)
    paint_img[..., :3] = colours[labels]
    paint_img[..., 3] = 255
    Image.fromarray(line_img, "RGBA").save(out / "line" / "A_0001.png")
    Image.fromarray(paint_img, "RGBA").save(out / "paint" / "A_0001.png")

    meta = CutMeta(cut_id=name, width=w, height=h, fps=24, layers=["A"], shadow_on_paint_layer=True)
    (out / "cut.json").write_text(json.dumps(meta.model_dump()), encoding="utf-8")
    palette = build_palette(name, colours, line_color)
    (out / "palette.json").write_text(json.dumps(palette.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "timesheet.csv").open("w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["frame", "A"])
        wr.writerow([1, "0001"])
    return out


def images_in(folder: Path) -> list[Path]:
    """Image files directly inside ``folder`` (not sub-folders, not hidden), in name order."""
    return sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in IMAGE_SUFFIXES)


def frames_to_cuts(
    folder: Path, out: Path, params: FrameParams | None = None, progress: Callable[[str, str | None], None] | None = None,
) -> tuple[list[Path], dict[str, str]]:
    """Convert every image in ``folder`` to ``out/cut_<name>``. Returns the cuts written and ``{image: error}`` for the rest."""
    made: list[Path] = []
    failed: dict[str, str] = {}
    for img in images_in(folder):
        target = out / f"cut_{safe_name(img.stem)}"
        try:
            made.append(frame_to_cut(img, target, params, cut_id=f"cut_{safe_name(img.stem)}"))
            error = None
        except (ValueError, FileExistsError) as e:
            failed[img.name] = str(e)
            error = str(e)
        if progress:
            progress(img.name, error)
    return made, failed
