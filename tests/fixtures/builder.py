"""Hand-made 64x64 cuts for check tests.

Geometry (one drawing, layer A), all coordinates inclusive:
  line layer : 3 px outline x/y 12..51, 3 px vertical divider x 31..33
  left cell  : x 15..30, y 15..48  (skin)
  right cell : x 34..48, y 15..48  (shirt)
Everything outside the outline is a 12 px empty margin.

``python -m tests.fixtures.builder`` regenerates tests/fixtures/cuts/.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 64
LINE = (20, 15, 15)
SKIN = (255, 220, 190)
SHIRT = (200, 40, 40)
SKIN_SHADOW = (230, 180, 150)
SHIRT_SHADOW = (140, 20, 20)

LEFT = (15, 15, 30, 48)  # x0, y0, x1, y1 inclusive
RIGHT = (34, 15, 48, 48)

PALETTE = {
    "character": "Hero A",
    "parts": [
        {"name": "skin", "name_ja": "肌", "normal": list(SKIN), "shadow": list(SKIN_SHADOW), "highlight": None},
        {"name": "hair", "name_ja": "髪", "normal": [40, 40, 60], "shadow": [20, 20, 35], "highlight": [90, 90, 120]},
        {"name": "shirt", "name_ja": "シャツ", "normal": list(SHIRT), "shadow": list(SHIRT_SHADOW), "highlight": None},
    ],
    "line_color": list(LINE),
    "trace_colors": {"red": [255, 0, 0], "blue": [0, 0, 255], "green": [0, 255, 0]},
    "tolerance_delta_e": 2.0,
}


def blank() -> np.ndarray:
    return np.zeros((SIZE, SIZE, 4), dtype=np.uint8)


def fill(img: np.ndarray, box: tuple[int, int, int, int], rgb: tuple[int, int, int], alpha: int = 255) -> np.ndarray:
    x0, y0, x1, y1 = box
    img[y0 : y1 + 1, x0 : x1 + 1] = (*rgb, alpha)
    return img


def erase(img: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    x0, y0, x1, y1 = box
    img[y0 : y1 + 1, x0 : x1 + 1] = 0
    return img


def clean_line() -> np.ndarray:
    img = blank()
    fill(img, (12, 12, 51, 51), LINE)
    img[15:49, 15:49] = 0  # hollow out the interior of the outline
    fill(img, (31, 12, 33, 51), LINE)
    return img


def clean_paint() -> np.ndarray:
    img = blank()
    fill(img, LEFT, SKIN)
    fill(img, RIGHT, SHIRT)
    return img


def clean_shadow() -> np.ndarray:
    img = blank()
    fill(img, (15, 15, 30, 25), SKIN_SHADOW)
    fill(img, (34, 15, 48, 25), SHIRT_SHADOW)
    return img


def hole_line() -> np.ndarray:
    """Outline plus a small square ring (interior x/y 25..34 = 100 px) in the middle of the figure."""
    img = clean_line()
    fill(img, (22, 22, 37, 37), LINE)
    img[25:35, 25:35] = 0
    return img


def hole_paint(two_colours: bool = False) -> np.ndarray:
    """Skin everywhere inside the outline except the ring interior, which is left unpainted."""
    img = blank()
    fill(img, (15, 15, 48, 48), SKIN)
    if two_colours:
        fill(img, (30, 15, 48, 48), SHIRT)
    erase(img, (25, 25, 34, 34))
    return img


def write_png(path: Path, arr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, "RGBA").save(path)


def write_cut(
    root: Path,
    *,
    line: dict[str, np.ndarray] | None = None,
    paint: dict[str, np.ndarray] | None = None,
    shadow: dict[str, np.ndarray] | None = None,
    timesheet: str | None = None,
    shadow_on_paint_layer: bool = False,
    layer: str = "A",
) -> Path:
    """Write a one-layer cut. Dict keys are drawing numbers like '0001'."""
    line = {"0001": clean_line()} if line is None else line
    paint = {"0001": clean_paint()} if paint is None else paint
    for kind, drawings in (("line", line), ("paint", paint), ("shadow", shadow or {})):
        for number, arr in drawings.items():
            write_png(root / kind / f"{layer}_{number}.png", arr)
    if timesheet is None:
        timesheet = f"frame,{layer}\n" + "".join(f"{i},{n}\n" for i, n in enumerate(sorted(paint), start=1))
    (root / "timesheet.csv").write_text(timesheet, encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "cut.json").write_text(
        json.dumps(
            {
                "cut_id": root.name,
                "width": SIZE,
                "height": SIZE,
                "fps": 24,
                "layers": [layer],
                "shadow_on_paint_layer": shadow_on_paint_layer,
            }
        ),
        encoding="utf-8",
    )
    return root


def build_all(out: Path) -> None:
    """Committed fixture cuts used by the colour / paint / dust tests."""
    write_cut(out / "clean")
    write_cut(out / "clean_with_shadow", shadow={"0001": clean_shadow()})

    p = clean_paint()
    fill(p, RIGHT, (60, 200, 60))
    write_cut(out / "wrong_color", paint={"0001": p})

    p = clean_paint()
    fill(p, RIGHT, (210, 50, 50))  # dE 3.09 from shirt
    write_cut(out / "near_color", paint={"0001": p})

    p = clean_paint()
    fill(p, RIGHT, (206, 46, 44))  # dE 1.73, inside tolerance
    write_cut(out / "within_tolerance", paint={"0001": p})

    p = clean_paint()
    fill(p, RIGHT, (60, 200, 60), alpha=200)  # semi-transparent: ignored
    write_cut(out / "semi_transparent", paint={"0001": p})

    p = clean_paint()
    fill(p, (54, 2, 61, 9), (60, 200, 60))  # 8x8 off-colour patch: 16 px after erosion
    write_cut(out / "small_region", paint={"0001": p})

    p = clean_paint()
    fill(p, LEFT, SKIN_SHADOW)
    write_cut(out / "shadow_on_paint", paint={"0001": p}, shadow_on_paint_layer=True)

    p = clean_paint()
    erase(p, RIGHT)
    write_cut(out / "missed_full", paint={"0001": p})

    p = clean_paint()
    erase(p, (34, 15, 45, 48))  # 12x34 = 408 of the 510 px cell (80%): partial miss
    write_cut(out / "missed_most", paint={"0001": p})

    p = clean_paint()
    erase(p, (36, 17, 40, 20))  # 5x4 = 20 px: 6 px after the 1 px erosion, under the 30 px floor
    write_cut(out / "minor_hole", paint={"0001": p})

    p = clean_paint()
    erase(p, (38, 20, 45, 29))  # 8x10 = 80 px blob inside a painted cell: 48 px after erosion
    write_cut(out / "missed_blob", paint={"0001": p})

    p = clean_paint()
    erase(p, (38, 20, 42, 26))  # 5x7 = 35 px: 15 px after erosion, not flagged
    write_cut(out / "small_blob", paint={"0001": p})

    p = clean_paint()
    fill(p, LEFT, SKIN_SHADOW)
    write_cut(out / "shadow_colour_on_paint", paint={"0001": p})

    s = clean_shadow()
    fill(s, (15, 15, 30, 25), SKIN)
    write_cut(out / "normal_colour_on_shadow", shadow={"0001": s})

    write_cut(out / "hole_in_skin", line={"0001": hole_line()}, paint={"0001": hole_paint()})
    write_cut(out / "hole_two_colours", line={"0001": hole_line()}, paint={"0001": hole_paint(two_colours=True)})

    for name, box in (
        ("gap_top_3", (20, 12, 22, 14)),  # 3 px gap in the top line
        ("gap_left_8", (12, 28, 14, 35)),  # 8 px gap in the long left line
        ("gap_left_10", (12, 25, 14, 34)),  # 10 px: the largest the injector makes
        ("gap_left_14", (12, 25, 14, 38)),  # beyond the window: never flagged
        ("gap_corner", (12, 12, 16, 16)),  # a corner opened up: ends point 45 degrees off each other
    ):
        write_cut(out / name, line={"0001": erase(clean_line(), box)})

    ln = clean_line()
    fill(ln, (20, 40, 25, 42), LINE)  # a free-standing strand 5 px clear of both walls: intentional open line
    write_cut(out / "open_strand", line={"0001": ln})

    ln = blank()
    fill(ln, (10, 30, 40, 32), LINE)  # a lone hair strand on an empty drawing
    write_cut(out / "strand_alone", line={"0001": ln})

    ln = blank()
    fill(ln, (10, 30, 29, 32), LINE)
    fill(ln, (35, 30, 54, 32), LINE)  # two strokes 5 px apart, pointing at each other: a gap
    write_cut(out / "strokes_facing", line={"0001": ln})

    write_cut(out / "gap_divider", line={"0001": erase(clean_line(), (31, 46, 33, 48))})  # divider stops 3 px short

    for name, rgb, box in (
        ("trace_red", (255, 0, 0), (18, 20, 25, 22)),  # 8x3 = 24 px
        ("trace_blue", (0, 0, 255), (18, 20, 25, 22)),
        ("trace_near_red", (250, 10, 10), (18, 20, 25, 22)),  # not pure, still within dE 10
        ("trace_short", (255, 0, 0), (18, 20, 22, 22)),  # 5x3 = 15 px: "over 15" is required
        ("trace_dark_brown", (60, 30, 30), (18, 20, 25, 22)),  # a dark line colour variant: not a trace colour
    ):
        ln = clean_line()
        fill(ln, box, rgb)
        write_cut(out / name, line={"0001": ln})

    p = clean_paint()
    erase(p, (38, 28, 43, 33))
    fill(p, (40, 30, 41, 31), SHIRT)  # 2x2 island inside an enclosed, painted cell
    write_cut(out / "island_in_cell", paint={"0001": p})

    ln = clean_line()
    fill(ln, (4, 4, 5, 5), LINE)  # 2x2 speck, ~6.5 px from the outline corner
    write_cut(out / "dust_line", line={"0001": ln})

    ln = clean_line()
    fill(ln, (9, 30, 10, 31), LINE)  # 2x2 mark 2 px from the outline: real art, guarded
    write_cut(out / "mark_near_line", line={"0001": ln})

    p = clean_paint()
    fill(p, (59, 59, 61, 61), SKIN)  # 3x3 paint speck outside the lines
    write_cut(out / "dust_paint", paint={"0001": p})


if __name__ == "__main__":
    build_all(Path(__file__).parent / "cuts")
