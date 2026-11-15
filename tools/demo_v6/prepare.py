"""Demo v5, step 1: the real data and pictures the scene is built from. Run it with the project's Python:

    .venv/bin/python tools/demo_v5/prepare.py --v4 ~/Desktop/passato-data/demo_v4 --out ~/Desktop/passato-data/demo_v5/media

Reuses the v4 preparation (the app's own check of planted.mp4, its own verification against fixed.mp4, the scan thumbnails, the heat) and adds what v5 needs:
the playing frames before each of the three catches (so the footage plays inside the player), the app's own difference boxes (animecheck.compare.difference) for the
version blink, and one real small detection on a cel (a DUST speck planted by the injector, found by the check, box in pixels). Every number written to data5.json is
measured by the code here or by the app; nothing is typed in by hand. Output stays outside the repository (the pictures are frames of the footage).
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from animecheck import config, i18n
from animecheck.checks.runner import ALL_CHECKS
from animecheck.compare import difference
from animecheck.video.runner import ALL_VIDEO_CHECKS

PLAY_BEFORE = 72  # 3 seconds of footage at 24 fps before the mistake
PLAY_AFTER = 14
CATCHES = (("COLOR_POP", 676), ("ELEMENT_DROP", 315), ("JITTER", 472))  # colour, element, jump (frames of planted.mp4): placements whose 3 seconds before are bright, lively footage
DISMISSED = "FRAME_DUP_DROP"  # the lowest-confidence flag: the keyboard-review segment marks it 誤検出 (a reviewer decision shown as a demonstration of the key)
SPECK_CUT = Path.home() / "Desktop" / "passato-data" / "inj" / "dwanko_model_s2_broken"
SPECK_TRUTH = (684, 378, 689, 383)  # a speck the injector placed (truth.json): x0, y0, x1, y1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--v4", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    v4, out = a.v4.expanduser(), a.out.expanduser()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    media4 = v4 / "media"
    for name in ("thumbs", "c0", "c1", "c2", "c3", "c4", "c5", "c6", "c7"):
        shutil.copytree(media4 / name, out / name)
    d = json.loads((media4 / "data.json").read_text(encoding="utf-8"))
    d.pop("flow", None)
    planted, fixed = v4 / "assets" / "planted.mp4", v4 / "assets" / "fixed.mp4"
    cap = cv2.VideoCapture(str(planted))
    by = {(c["code"], c["frame"]): c for c in d["catches"]}

    # ---- the footage that plays before each catch --------------------------------------------------------------------------------------
    play = {}
    for code, n in CATCHES:
        c = by[(code, n)]
        first = n - PLAY_BEFORE
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        folder = out / "play" / c["dir"]
        folder.mkdir(parents=True)
        k = 0
        for f in range(first, n + PLAY_AFTER + 1):
            ok, img = cap.read()
            if not ok:
                break
            cv2.imwrite(str(folder / f"{k:03d}.jpg"), cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 86])
            k += 1
        play[c["dir"]] = {"first": first, "count": k, "hit": n - first}
    d["play"] = play
    d["slots"] = [{"code": code, "frame": n} for code, n in CATCHES]
    rep_dir = media4 / "_report"
    shutil.copy(rep_dir / "video_report.json", out / "video_report.json")
    shutil.copy(rep_dir / "retake_list.csv", out / "retake_list.csv")

    # ---- the version blink: the app's own difference between the planted and the fixed frame ---------------------------------------
    blink = {}
    for code, n in CATCHES:
        c = by[(code, n)]
        a_img = cv2.imread(str(out / c["dir"] / "cur.jpg"))
        b_img = cv2.imread(str(out / c["dir"] / "fixed.jpg"))
        _, boxes, share = difference(a_img, b_img)
        blink[c["dir"]] = {"boxes": [[round(float(v), 4) for v in b] for b in boxes], "share_pct": round(float(share) * 100, 2)}
    d["blink"] = blink

    # ---- a real small detection (cel): the speck the injector placed, found by the check ------------------------------------------------
    from animecheck.checks.runner import run_all
    from animecheck.io.cut_folder import load_cut
    from animecheck.report.overlay import render_frame

    cut = load_cut(SPECK_CUT)
    flags = [f for f in run_all(cut).flags if f.code == "DUST" and f.confidence >= config.REPORT_MIN_CONFIDENCE]
    x0, y0, x1, y1 = SPECK_TRUTH
    hit = None
    for f in flags:
        bx, by_, bw, bh = f.bbox
        if bx < x1 and bx + bw > x0 and by_ < y1 and by_ + bh > y0:
            hit = f
    assert hit is not None, "the check did not find the planted speck"
    img = render_frame(cut, hit.frames[0], None)
    sdir = out / "speck"
    sdir.mkdir()
    img.convert("RGB").save(sdir / "cel.png")
    d["speck"] = {"bbox": list(hit.bbox), "w_px": hit.bbox[2], "h_px": hit.bbox[3], "confidence": hit.confidence, "image": [img.width, img.height], "code": hit.code,
                  "label": i18n.label(hit.code, "ja"), "frame": hit.frames[0], "layer": hit.layer, "drawing": hit.drawing, "flags_shown": len(flags)}

    # ---- the app's own verification of the items the reviewer kept (all but the dismissed one) -----------------------------------------
    from animecheck.verify import verify_video

    keep = {(c["code"], c["frame"]) for c in d["catches"] if c["code"] != DISMISSED}
    vres = verify_video(planted, fixed, rep_dir, with_pictures=False, only=keep)
    d["verify_kept"] = {"headline": vres.headline_ja, "fixed": sum(i.status == "fixed" for i in vres.items), "total": len(vres.items)}

    # ---- the real counts for the captions --------------------------------------------------------------------------------------------------
    codes = list(config.CODES) + list(config.VIDEO_CODES)
    d["checks"] = {"cel": len(config.CODES), "video": len(config.VIDEO_CODES), "total": len(set(codes)), "classes": len(ALL_CHECKS) + len(ALL_VIDEO_CHECKS),
                   "labels": [{"code": c, "ja": i18n.label(c, "ja"), "video": c in config.VIDEO_CODES} for c in codes]}
    d["keys"] = {"next": "J", "prev": "K", "correct": "1", "false_alarm": "2"}
    (out / "data5.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out / 'data5.json'}: play {play}, blink {blink}, speck {d['speck']}, checks {d['checks']['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
