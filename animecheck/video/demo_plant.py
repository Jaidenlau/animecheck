"""The "demo" planting profile (SPEC 15.9): obvious mistakes, placed where the checks can judge them.

Eight mistakes that are clearly visible at normal size (a wrong-coloured patch, an element gone, a part of the picture jumping, a black frame), two frames each
(one for the black frame), spread evenly over the clip. Each placement is first tried on a short snippet around it and kept only if the checks flag it at 0.6 or
above; the finished clip is then checked as a whole and any mistake that was not found is placed again (up to two more rounds). So the demo reliably catches what
it plants. **This is a presentation tool, not a recall measurement**: the placements were chosen because the checks catch them. The source is only read.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from animecheck import config
from animecheck.video.clip import Clip
from animecheck.video.context import find_transitions, thumbs
from animecheck.video.eval import hits
from animecheck.video.frames import open_writer
from animecheck.video.inject import VideoInjectionError, VideoTruth, VideoTruthError
from animecheck.video.runner import check_video
from animecheck.video.subtle import _busy_point, _fit

KINDS = ("color_patch", "missing_element", "color_patch", "jitter", "missing_element", "color_patch", "jitter", "blank")
KINDS_BOLD = ("color_patch", "missing_element", "jitter", "color_patch", "missing_element", "jitter")  # the "bold" profile: no black frame, larger and brighter mistakes
CODE_OF = {"dup": "FRAME_DUP_DROP", "color_patch": "COLOR_POP", "missing_element": "ELEMENT_DROP", "jitter": "JITTER", "blank": "BLANK_FRAME"}
FALLBACK = ("color_patch", "jitter", "missing_element")
MAX_LEN = {"dup": 3, "color_patch": 3, "missing_element": 3, "jitter": 3, "blank": 2}  # frames of one picture; the mistake covers the whole picture, as a real one does


class Recipe(BaseModel):
    kind: str
    first: int  # first frame of the clip
    box: tuple[int, int, int, int]  # x, y, w, h (file pixels)
    n: int = 1  # frames (one whole picture)
    angle: int = 0  # hue shift for a colour patch
    sat: int = 40  # saturation added to a colour patch
    dx: int = 0
    dy: int = 0


def _plan_recipe(kind: str, frame: np.ndarray, first: int, n: int, rng: np.random.Generator, bold: bool = False) -> Recipe:
    h, w = frame.shape[:2]
    if kind in ("blank", "dup"):
        return Recipe(kind=kind, first=first, n=n, box=(0, 0, w, h))
    if kind == "jitter":
        if bold:  # a smaller region centred where the lines are strongest, so the shifted lines show as a clear double edge
            rw, rh = int(w * rng.uniform(0.24, 0.30)), int(h * rng.uniform(0.34, 0.42))
            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(g, 80, 160)
            best, score = None, -1.0
            for _ in range(60):
                cx, cy = _busy_point(frame, rng, margin=max(80, w // 8))
                x, y, bw, bh = _fit(cx - rw // 2, cy - rh // 2, rw, rh, w, h)
                sc = float(edges[y : y + bh, x : x + bw].mean())
                if sc > score and float(g[y : y + bh, x : x + bw].mean()) > 60:
                    best, score = (x, y, bw, bh), sc
            x, y, rw, rh = best or _fit(w // 2, h // 2, rw, rh, w, h)
            mag = int(w * rng.uniform(0.020, 0.026))  # 6-8 px at the 320 px analysis size (38-50 px of a 1920 px frame)
            ang = float(rng.choice([0.0, np.pi / 2, np.pi / 4, 3 * np.pi / 4]) + rng.uniform(-0.2, 0.2))
        else:
            rw, rh = int(w * rng.uniform(0.30, 0.38)), int(h * rng.uniform(0.38, 0.46))
            cx, cy = _busy_point(frame, rng, margin=max(80, w // 8))
            x, y, rw, rh = _fit(cx - rw // 2, cy - rh // 2, rw, rh, w, h)
            mag = int(w * rng.uniform(0.035, 0.05))
            ang = float(rng.uniform(0, 2 * np.pi))
        dx, dy = int(round(mag * np.cos(ang))), int(round(mag * np.sin(ang)))
        x, y = min(max(x, abs(dx) + 4), w - rw - abs(dx) - 4), min(max(y, abs(dy) + 4), h - rh - abs(dy) - 4)
        return Recipe(kind=kind, first=first, n=n, box=(x, y, rw, rh), dx=dx, dy=dy)
    rw, rh = (int(w * rng.uniform(0.16, 0.20)), int(h * rng.uniform(0.28, 0.34))) if bold else (int(w * rng.uniform(0.12, 0.16)), int(h * rng.uniform(0.20, 0.26)))  # 2 to 4% of the frame: obvious, and big enough for the checks to judge
    best, score = None, -1.0
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(g, 80, 160)
    for _ in range(50):  # a busy, not-too-dark spot: that is where a missing element or a wrong colour shows
        cx, cy = _busy_point(frame, rng, margin=max(80, w // 8))
        x, y, bw, bh = _fit(cx - rw // 2, cy - rh // 2, rw, rh, w, h)
        reg = frame[y : y + bh, x : x + bw]
        if float(g[y : y + bh, x : x + bw].mean()) < (60 if bold else 70):
            continue
        s = float(edges[y : y + bh, x : x + bw].mean())
        if s > score:
            best, score = (x, y, bw, bh), s
    x, y, bw, bh = best or _fit(w // 2, h // 2, rw, rh, w, h)
    return Recipe(kind=kind, first=first, n=n, box=(x, y, bw, bh), angle=int(rng.integers(85, 121) if bold else rng.integers(70, 111)), sat=80 if bold else 40)


def apply_recipe(r: Recipe, frames: list[np.ndarray], prev: np.ndarray | None = None) -> list[np.ndarray]:
    x, y, w, h = r.box
    out = []
    for f in frames:
        g = f.copy()
        if r.kind == "blank":
            g[:] = 0
        elif r.kind == "color_patch":
            hsv = cv2.cvtColor(g[y : y + h, x : x + w], cv2.COLOR_BGR2HSV)
            hsv[..., 0] = (hsv[..., 0].astype(np.int16) + r.angle) % 180
            hsv[..., 1] = np.clip(hsv[..., 1].astype(np.int16) + r.sat, 0, 255).astype(np.uint8)
            if r.sat > 40:  # the bold profile: a vivid, bright patch, not a dark one
                hsv[..., 2] = np.clip(hsv[..., 2].astype(np.float32) * 1.35 + 55, 0, 255).astype(np.uint8)
            g[y : y + h, x : x + w] = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        elif r.kind == "missing_element":
            mask = np.zeros(g.shape[:2], np.uint8)
            mask[y : y + h, x : x + w] = 255
            g = cv2.inpaint(g, mask, 9, cv2.INPAINT_TELEA)
        elif r.kind == "jitter":
            g[y : y + h, x : x + w] = f[y - r.dy : y - r.dy + h, x - r.dx : x - r.dx + w]
        out.append(g)
    if r.kind == "dup" and out:  # a picture held one frame too long: its last frame once more (the clip gets one frame longer)
        out.append(out[-1].copy())
    return out


def _read(cap: cv2.VideoCapture, start: int, n: int) -> list[np.ndarray]:
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    frames = []
    for _ in range(n):
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    return frames


def _caught(frames: list[np.ndarray], r: Recipe, offset: int, fps: float, size: tuple[int, int], tmp: Path) -> bool:
    """Plant ``r`` into a snippet (``offset`` frames before it, 20 after) and see whether the checks flag it at 0.6 or above."""
    path = tmp / "snippet.mp4"
    path.unlink(missing_ok=True)
    w = open_writer(path, fps, size)
    planted = list(frames)
    planted[offset : offset + r.n] = apply_recipe(r, frames[offset : offset + r.n], frames[offset - 1])  # a dup is one frame longer than the picture it replaces
    for f in planted:
        w.write(f)
    w.release()
    rep = check_video(path, tmp / "snip_report", crops=False)
    truth = VideoTruthError(code=CODE_OF[r.kind], frames=list(range(offset, offset + r.n + (1 if r.kind == "dup" else 0))), bbox=None if r.kind in ("blank", "dup") else r.box)  # type: ignore[arg-type]
    return any(f.confidence >= config.REPORT_MIN_CONFIDENCE and hits(f, truth) for f in rep.flags)


def inject_demo(src: str | Path, out: str | Path, count: int = 8, seed: int = 7, codec: str | None = None, rounds: int = 3, bold: bool = False, kinds_list: list[str] | None = None) -> VideoTruth:
    src_p, out_p = Path(src), Path(out)
    if out_p.exists():
        raise FileExistsError(f"{out_p} already exists; refusing to overwrite")
    rng = np.random.default_rng(seed)
    with Clip(src_p) as clip:
        info = clip.info
        trans = find_transitions(thumbs(clip))
        shot_of = [clip.shot_of(i) for i in range(clip.count)]
        diff = clip.diff
        pic_of: dict[int, tuple[int, int]] = {}
        for shot in clip.shots:
            for pic in clip.pictures(shot):
                for fr in pic.frames:
                    pic_of[fr] = (pic.first, pic.last)
    base = KINDS_BOLD if bold else KINDS
    kinds = list(kinds_list) if kinds_list else (list(base[:count]) if count <= len(base) else [base[i % len(base)] for i in range(count)])
    count = len(kinds)
    slot = info.frame_count / count
    cap = cv2.VideoCapture(str(src_p))
    tmp = Path(tempfile.mkdtemp(prefix="animecheck-demo-plant-"))
    try:
        def usable(f: int, n: int) -> bool:
            lo, hi = f - 22, f + n + 22
            if lo < 0 or hi >= info.frame_count:
                return False
            if len({shot_of[j] for j in range(f - 6, f + n + 6)}) != 1 or trans[f - 4 : f + n + 4].any():
                return False
            return float(diff[f - 3 : f + n + 3].max()) < 28  # not in a flash, a cut or a violent frame: the demo shows the mistake, not the action

        recipes: dict[int, Recipe] = {}
        for rnd in range(rounds):
            for i, kind in enumerate(kinds):
                if i in recipes:
                    continue
                for attempt in range(70 if kinds_list else 28):
                    kind_now = kind if (attempt < 14 or kinds_list) else FALLBACK[attempt % len(FALLBACK)]  # a stretch where this kind is never caught gets another kind
                    f, n = _pick(int((i + rng.uniform(0.15, 0.85)) * slot), kind_now, pic_of)
                    if not usable(f, n) or any(abs(f - r.first) < 24 for r in recipes.values()):
                        continue
                    snippet = _read(cap, f - 20, 20 + n + 20)
                    if len(snippet) < 20 + n + 20:
                        continue
                    r = _plan_recipe(kind_now, snippet[20], f, n, rng, bold)
                    if _caught(snippet, r, 20, info.fps, (info.width, info.height), tmp):
                        recipes[i] = r
                        break
            missing = [i for i in range(count) if i not in recipes]
            if missing and rnd == rounds - 1:
                raise VideoInjectionError(f"could not place a mistake that the checks catch for slots {missing}; try another stretch of the clip")
            if not missing:
                break
        # the finished clip, then one check of the whole: a mistake that is not found there is placed again
        plan = sorted(recipes.values(), key=lambda r: r.first)
        for attempt in range(3):
            _write(cap, src_p, out_p, plan, info, codec)
            rep = check_video(out_p, tmp / "full_report", crops=False)
            truth = _truth(plan)
            lost = [r for r, t in zip(plan, truth.errors) if not any(f.confidence >= config.REPORT_MIN_CONFIDENCE and hits(f, t) for f in rep.flags)]
            if not lost:
                break
            keep = [r for r in plan if r not in lost]
            for r in lost:  # a new place for the same kind, tested on a snippet again
                for _ in range(20):
                    f, n = _pick(int((kinds_slot(r, kinds, slot) + rng.uniform(0.2, 0.8)) * slot), r.kind, pic_of)
                    if not usable(f, n) or any(abs(f - k.first) < 24 for k in keep):
                        continue
                    snippet = _read(cap, f - 20, 20 + n + 20)
                    nr = _plan_recipe(r.kind, snippet[20], f, n, rng, bold)
                    if _caught(snippet, nr, 20, info.fps, (info.width, info.height), tmp):
                        keep.append(nr)
                        break
            plan = sorted(keep, key=lambda r: r.first)
        else:  # three rounds of re-placing and the whole clip still misses one: say so rather than present a mistake the checks do not find
            _write(cap, src_p, out_p, plan, info, codec)
            rep = check_video(out_p, tmp / "full_report", crops=False)
            still = [r for r, t in zip(plan, _truth(plan).errors) if not any(f.confidence >= config.REPORT_MIN_CONFIDENCE and hits(f, t) for f in rep.flags)]
            if still:
                out_p.unlink(missing_ok=True)
                raise VideoInjectionError(f"{len(still)} planted mistake(s) are not found at {config.REPORT_MIN_CONFIDENCE} or above in the finished clip; try another --seed")
    finally:
        cap.release()
        shutil.rmtree(tmp, ignore_errors=True)
    truth = _truth(plan)
    out_p.with_name(out_p.name + ".truth.json").write_text(json.dumps(truth.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    return truth


def write_copy(src: str | Path, out: str | Path, codec: str | None = None) -> Path:
    """The whole clip re-encoded with the same writer the planted copy goes through (the 'fixed version': same footage, no mistakes, same generation of encoding)."""
    src_p, out_p = Path(src), Path(out)
    if out_p.exists():
        raise FileExistsError(f"{out_p} already exists; refusing to overwrite")
    with Clip(src_p) as clip:
        info = clip.info
    cap = cv2.VideoCapture(str(src_p))
    try:
        _write(cap, src_p, out_p, [], info, codec)
    finally:
        cap.release()
    return out_p


def _pick(frame: int, kind: str, pic_of: dict[int, tuple[int, int]]) -> tuple[int, int]:
    """The first frame and length of the whole picture that ``frame`` belongs to (at most MAX_LEN frames; a longer hold is a deliberate hold: one frame of it)."""
    first, last = pic_of.get(frame, (frame, frame))
    n = last - first + 1
    return (first, min(n, MAX_LEN[kind])) if n <= 4 else (frame, 1)


def kinds_slot(r: Recipe, kinds: list[str], slot: float) -> int:
    return min(len(kinds) - 1, int(r.first // slot))


def _truth(plan: list[Recipe]) -> VideoTruth:
    t = VideoTruth(source="")
    shift = 0  # a dup makes the clip one frame longer: everything after it moves up by one in the planted clip
    for r in sorted(plan, key=lambda r: r.first):
        first = r.first + shift
        n = r.n + (1 if r.kind == "dup" else 0)
        t.errors.append(VideoTruthError(code=CODE_OF[r.kind], frames=list(range(first, first + n)), bbox=None if r.kind in ("blank", "dup") else r.box, note=f"demo {r.kind}"))  # type: ignore[arg-type]
        shift += 1 if r.kind == "dup" else 0
    return t


def _write(cap: cv2.VideoCapture, src: Path, out: Path, plan: list[Recipe], info, codec) -> None:  # type: ignore[no-untyped-def]
    out.unlink(missing_ok=True)
    writer = open_writer(out, info.fps, (info.width, info.height), codec)
    by_first = {r.first: r for r in plan}
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    i = 0
    last = None
    try:
        while i < info.frame_count:
            r = by_first.get(i)
            if r is not None:
                frames = []
                for _ in range(r.n):
                    ok, f = cap.read()
                    if not ok:
                        break
                    frames.append(f)
                for f in apply_recipe(r, frames, last):
                    writer.write(f)
                    last = f
                i += r.n
                continue
            ok, f = cap.read()
            if not ok:
                break
            writer.write(f)
            last = f
            i += 1
    finally:
        writer.release()
