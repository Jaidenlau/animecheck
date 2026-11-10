"""Render a sample report from hand-made flags: ``python -m tests.fixtures.sample_report``.

Writes reports/sample_report.html (git-ignored). The cut is the 64x64 fixture drawing enlarged 5x
with nearest-neighbour so the boxes are easy to see. No check is run; every flag is made by hand.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from animecheck.io.cut_folder import load_cut
from animecheck.report.html import write_html
from animecheck.report.json_out import build_report
from animecheck.schemas import Flag
from tests.fixtures.builder import clean_line, clean_paint, clean_shadow, write_cut

SCALE = 5
OUT = Path(__file__).resolve().parents[2] / "reports" / "sample_report.html"


def _upscale(root: Path) -> None:
    for png in root.rglob("*.png"):
        arr = np.asarray(Image.open(png).convert("RGBA"))
        Image.fromarray(np.kron(arr, np.ones((SCALE, SCALE, 1), dtype=np.uint8)), "RGBA").save(png)
    meta = json.loads((root / "cut.json").read_text())
    meta["width"] *= SCALE
    meta["height"] *= SCALE
    (root / "cut.json").write_text(json.dumps(meta))


def box(x: int, y: int, w: int, h: int) -> tuple[int, int, int, int]:
    return x * SCALE, y * SCALE, w * SCALE, h * SCALE


def flag(code, drawing, frames, bbox, conf, sev, ja, en, expected, found) -> Flag:  # type: ignore[no-untyped-def]
    return Flag(code=code, layer="A", drawing=drawing, frames=frames, bbox=bbox, confidence=conf, severity=sev,
                message_ja=ja, message_en=en, expected=expected, found=found)


FLAGS = [
    flag("WRONG_COLOR", "0002", [3, 4], box(36, 17, 11, 30), 0.95, "high",
         "色指定にない色です。最も近いのはシャツ（normal）、ΔE 77.0",
         "Colour is not in the colour model; nearest is shirt (normal), ΔE 77.0",
         "shirt normal RGB(200, 40, 40)", "RGB(60, 200, 60) (ΔE 77.0)"),
    flag("MISSED_PAINT", "0001", [1, 2], box(34, 15, 15, 34), 0.95, "high",
         "線で囲まれた領域が全く塗られていません（510px）",
         "Enclosed area is completely unpainted (510 px)",
         "painted with a colour from the colour model", "510 px unpainted"),
    flag("FRAME_ORDER", "0004", [7, 8], None, 1.0, "high",
         "A_0004 はタイムシートの7〜8コマにありますが、ファイルが見つかりません",
         "A_0004 referenced on frames 7 to 8 but not found.", "A_0004.png", "missing / なし"),
    flag("REGISTRATION", "0002", [3, 4], box(12, 12, 40, 40), 0.85, "high",
         "この動画が前後の動画から約9pxずれています", "This drawing is shifted about 9 px from its neighbours",
         "same position as drawings 0001 and 0003", "shifted 9 px right"),
    flag("FLICKER", "0002", [3, 4], box(36, 17, 11, 30), 0.85, "high",
         "シャツの色が shirt/normal → hair/normal → shirt/normal と変わっています",
         "shirt changes from shirt/normal to hair/normal and back", "shirt/normal", "hair/normal"),
    flag("DUST", "0001", [1, 2], box(4, 4, 2, 2), 0.9, "medium",
         "線レイヤーに不要な点（4px）が残っています", "Stray speck (4 px) on the line layer",
         "no isolated marks away from the line art", "4 px speck at (4, 4)"),
    flag("LINE_GAP", "0001", [1, 2], box(18, 10, 8, 6), 0.8, "medium",
         "線が途切れています（約3px）", "Line is broken: about 3 px gap between two stroke ends",
         "continuous line", "gap of about 3 px"),
    flag("WRONG_LAYER", "0002", [3, 4], box(15, 15, 16, 34), 0.9, "medium",
         "肌の影色が塗りレイヤーに塗られています", "skin shadow colour is on the paint layer",
         "normal colours on the paint layer", "skin shadow RGB(230, 180, 150)"),
    flag("TRACE_LEFT", "0001", [1, 2], box(18, 20, 8, 3), 0.9, "medium",
         "色トレス線（red）が線レイヤーに残っています（24px）", "Leftover red trace line on the line layer (24 px)",
         "line colour only on the line layer", "red trace colour RGB(255, 0, 0), 24 px"),
    flag("MISSED_PAINT", "0002", [3, 4], box(38, 20, 8, 10), 0.75, "low",
         "線で囲まれた領域が一部塗られていません（80px）", "Enclosed area is partly unpainted (80 px)",
         "painted with a colour from the colour model", "80 px unpainted"),
    flag("FLICKER", "0001", [1, 2], box(15, 15, 16, 34), 0.5, "low",
         "肌の色が normal → shadow に変わったままです。意図的な可能性があります",
         "skin changed from skin/normal to skin/shadow and stayed, possibly intentional", "skin/normal", "skin/shadow"),
]


def build(out: Path = OUT) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        root = write_cut(
            Path(tmp) / "sample_cut",
            line={"0001": clean_line(), "0002": clean_line()},
            paint={"0001": clean_paint(), "0002": clean_paint()},
            shadow={"0001": clean_shadow(), "0002": clean_shadow()},
            timesheet="frame,A\n1,0001\n2,0001\n3,0002\n4,0002\n",
        )
        _upscale(root)
        cut = load_cut(root)
        return write_html(out, cut, build_report(cut, FLAGS, seconds=0.38, created="2026-11-11"))


if __name__ == "__main__":
    path = build()
    print(path, f"{path.stat().st_size // 1024} KB")
