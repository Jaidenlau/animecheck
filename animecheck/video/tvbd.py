"""TV-vs-BD harness (SPEC 15.10): two versions of the same footage (a broadcast and its corrected release) give ground truth for free. Every place the two differ
beyond encoding noise is a fix somebody made, so what Passato shows on the TV version can be scored against it. Local only; nothing is written to either file.

Steps: (1) match each TV frame to its BD frame (a constant offset, then a monotonic refinement of one frame either way); (2) per pair, shift the BD frame onto the TV
frame (phase correlation, for a slightly different crop) and find the blocks that differ by more than ``TVBD_DE`` in Lab; (3) merge the same place over consecutive frames
into one *fix*; (4) score the flags of ``check-video`` on the TV version against the fixes. Not handled: a different frame rate, or a different cut of the film."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from animecheck import config
from animecheck.video import align
from animecheck.video.clip import Clip
from animecheck.video.schemas import VideoFlag


class Fix(BaseModel):
    frames: list[int]  # TV frame numbers
    bbox: tuple[int, int, int, int]  # x, y, w, h in the TV file's pixels
    delta_e: float  # mean ΔE inside the region


class TvBdResult(BaseModel):
    tv: str
    bd: str
    offset: int  # BD frame = TV frame + offset
    matched: int
    fixes: list[Fix]
    caught: int
    shown: int
    unexplained: int
    by_code: dict[str, int]
    missed: list[Fix]


def _thumbs(clip: Clip) -> np.ndarray:
    return np.stack([cv2.resize(clip.gray(i), (32, 18), interpolation=cv2.INTER_AREA) for i in range(clip.count)]).astype(np.float32)


def match_frames(tv: Clip, bd: Clip) -> tuple[list[tuple[int, int]], int]:
    """(TV frame, BD frame) pairs and the constant offset. The offset is the shift with the smallest thumbnail difference over the frames both have; each pair is then
    refined to the best of three neighbouring BD frames, never going backwards."""
    a, b = _thumbs(tv), _thumbs(bd)
    best, offset = 1e18, 0
    for off in range(-config.TVBD_MAX_OFFSET, config.TVBD_MAX_OFFSET + 1):
        lo, hi = max(0, -off), min(len(a), len(b) - off)
        if hi - lo < min(len(a), len(b)) // 2:
            continue
        step = max(1, (hi - lo) // 60)
        d = float(np.abs(a[lo:hi:step] - b[lo + off:hi + off:step]).mean())
        if d < best:
            best, offset = d, off
    pairs, last = [], -1
    for i in range(len(a)):
        c = i + offset
        cands = [j for j in (c - 1, c, c + 1) if 0 <= j < len(b) and j >= last]
        if not cands:
            continue
        j = min(cands, key=lambda k: float(np.abs(a[i] - b[k]).mean()))
        pairs.append((i, j))
        last = j
    return pairs, offset


def _register(tv_gray: np.ndarray, bd_bgr: np.ndarray) -> np.ndarray:
    """The BD frame moved onto the TV frame (a sub-pixel shift; a different crop beyond ``TVBD_MAX_SHIFT_PX`` is left alone)."""
    g = cv2.cvtColor(bd_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    (dx, dy), _ = cv2.phaseCorrelate(tv_gray.astype(np.float32), g)
    if abs(dx) > config.TVBD_MAX_SHIFT_PX or abs(dy) > config.TVBD_MAX_SHIFT_PX or (abs(dx) < 0.05 and abs(dy) < 0.05):
        return bd_bgr
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(bd_bgr, m, (bd_bgr.shape[1], bd_bgr.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def differences(tv: Clip, bd: Clip, pairs: list[tuple[int, int]]) -> list[Fix]:
    """The places where the two versions differ, merged over consecutive frames."""
    open_: list[dict] = []  # fixes still growing
    done: list[Fix] = []
    b, s = config.VIDEO_BLOCK_PX, tv.scale
    for i, j in pairs:
        n = tv.bgr(i)
        m = _register(tv.gray(i), bd.bgr(j))
        if m.shape != n.shape:
            m = cv2.resize(m, (n.shape[1], n.shape[0]), interpolation=cv2.INTER_AREA)
        de = align.delta_e(align.lab_blocks(n), align.lab_blocks(m))
        mask = de > config.TVBD_DE
        found = [(x0, y0, x1, y1, float(de[y0:y1, x0:x1][mask[y0:y1, x0:x1]].mean())) for x0, y0, x1, y1, _ in align.regions(mask, config.TVBD_MIN_REGION_SHARE)]
        still_open = []
        for f in open_:
            hit = next((r for r in found if _iou(f["box"], r[:4]) >= 0.5), None)
            if hit is not None and f["frames"][-1] >= i - 1:
                f["frames"].append(i)
                f["de"].append(hit[4])
                f["box"] = (min(f["box"][0], hit[0]), min(f["box"][1], hit[1]), max(f["box"][2], hit[2]), max(f["box"][3], hit[3]))
                found.remove(hit)
                still_open.append(f)
            else:
                done.append(_close(f, s, b))
        for r in found:
            still_open.append({"frames": [i], "box": r[:4], "de": [r[4]]})
        open_ = still_open
    done += [_close(f, s, b) for f in open_]
    return _merge(sorted(done, key=lambda f: f.frames[0]))


def _merge(fixes: list[Fix]) -> list[Fix]:
    """One mistake can leave two pieces (a part moved: where it was and where it is) or a piece that appears a frame late: pieces that touch in time (within one frame) and
    lie within ``TVBD_MERGE_GAP_PX`` of each other are one fix."""
    out = list(fixes)
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if min(abs(x - y) for x in (a.frames[0], a.frames[-1]) for y in (b.frames[0], b.frames[-1])) > 1 and not set(a.frames) & set(b.frames):
                    continue
                g = config.TVBD_MERGE_GAP_PX
                if a.bbox[0] > b.bbox[0] + b.bbox[2] + g or b.bbox[0] > a.bbox[0] + a.bbox[2] + g or a.bbox[1] > b.bbox[1] + b.bbox[3] + g or b.bbox[1] > a.bbox[1] + a.bbox[3] + g:
                    continue
                x0, y0 = min(a.bbox[0], b.bbox[0]), min(a.bbox[1], b.bbox[1])
                x1, y1 = max(a.bbox[0] + a.bbox[2], b.bbox[0] + b.bbox[2]), max(a.bbox[1] + a.bbox[3], b.bbox[1] + b.bbox[3])
                out[i] = Fix(frames=sorted(set(a.frames) | set(b.frames)), bbox=(x0, y0, x1 - x0, y1 - y0), delta_e=round((a.delta_e + b.delta_e) / 2, 1))
                del out[j]
                changed = True
                break
            if changed:
                break
    return sorted(out, key=lambda f: f.frames[0])


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def _close(f: dict, scale: float, b: int) -> Fix:
    x0, y0, x1, y1 = f["box"]
    return Fix(frames=f["frames"], bbox=(round(x0 * b * scale), round(y0 * b * scale), max(1, round((x1 - x0) * b * scale)), max(1, round((y1 - y0) * b * scale))),
               delta_e=round(float(np.mean(f["de"])), 1))


def explains(flag: VideoFlag, fix: Fix) -> bool:
    """A flag is on a fix when one of its frames lies within one frame of the fix's frames and its box overlaps the fix's (a flag without a box counts on the frame alone)."""
    if not any(abs(a - b) <= 1 for a in flag.frames for b in (fix.frames[0], fix.frames[-1])) and not set(flag.frames) & set(fix.frames):
        return False
    if flag.bbox is None:
        return True
    fx, fy, fw, fh = flag.bbox
    x, y, w, h = fix.bbox
    iw, ih = min(fx + fw, x + w) - max(fx, x), min(fy + fh, y + h) - max(fy, y)
    return iw > 0 and ih > 0 and iw * ih / max(1, min(fw * fh, w * h)) >= 0.3


def score(fixes: list[Fix], flags: list[VideoFlag], min_confidence: float = config.REPORT_MIN_CONFIDENCE) -> TvBdResult:
    shown = [f for f in flags if f.confidence >= min_confidence]
    caught = [fx for fx in fixes if any(explains(f, fx) for f in shown)]
    by_code: dict[str, int] = {}
    for fx in caught:
        for f in shown:
            if explains(f, fx):
                by_code[f.code] = by_code.get(f.code, 0) + 1
                break
    unexplained = sum(1 for f in shown if not any(explains(f, fx) for fx in fixes))
    return TvBdResult(tv="", bd="", offset=0, matched=0, fixes=fixes, caught=len(caught), shown=len(shown), unexplained=unexplained, by_code=by_code,
                      missed=[fx for fx in fixes if fx not in caught])


def run_pair(tv_path: str | Path, bd_path: str | Path, out: str | Path) -> TvBdResult:
    """Align, find the fixes, check the TV version, score, and write ``tvbd_report.json`` into ``out``."""
    from animecheck.video.runner import check_video

    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    with Clip(tv_path) as tv, Clip(bd_path) as bd:
        pairs, offset = match_frames(tv, bd)
        fixes = differences(tv, bd, pairs)
    report = check_video(tv_path, out_dir / "tv_check", crops=False)
    res = score(fixes, report.flags)
    res = res.model_copy(update={"tv": Path(tv_path).name, "bd": Path(bd_path).name, "offset": offset, "matched": len(pairs)})
    (out_dir / "tvbd_report.json").write_text(res.model_dump_json(indent=1), encoding="utf-8")
    return res


def find_pairs(folder: str | Path) -> list[tuple[Path, Path]]:
    """``name_tv.mp4`` with ``name_bd.mp4`` (or ``.mov``) in one folder."""
    root = Path(folder)
    out = []
    for tv in sorted(root.glob("*_tv.*")):
        for bd in root.glob(tv.name.replace("_tv.", "_bd.").rsplit(".", 1)[0] + ".*"):
            out.append((tv, bd))
            break
    return out


def format_result(r: TvBdResult) -> str:
    rate = f"{r.caught}/{len(r.fixes)}" if r.fixes else "0/0"
    codes = ", ".join(f"{k} {v}" for k, v in sorted(r.by_code.items())) or "-"
    return (f"{r.tv} vs {r.bd}: {r.matched} frames matched (offset {r.offset}); {len(r.fixes)} fixes found between the versions; Passato showed {r.shown} flags on the TV version, "
            f"{r.caught} on a fix ({rate}; {codes}), {r.unexplained} on no fix (not necessarily wrong: the studio may have left that one)")


def load(path: str | Path) -> TvBdResult:
    return TvBdResult.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
