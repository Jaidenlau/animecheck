"""Demo v4, step 1: the real data and pictures the motion-graphics scene is built from. Run it with the project's Python (it needs animecheck, OpenCV, numpy, scikit-image):

    .venv/bin/python tools/demo_v4/prepare.py --assets ~/Desktop/passato-data/demo_v4/assets --out ~/Desktop/passato-data/demo_v4/media

``assets`` is the output of ``animecheck demo-assets --bold --kinds ...`` (planted.mp4, fixed.mp4, assets.json). Nothing is invented: the detections are the app's own check of
planted.mp4 (``check_video``), the verification is the app's own (``verify_video`` against fixed.mp4), the colour difference is CIEDE2000 of the real mean colours, the jump in
pixels is a phase correlation of the real frames, the cadence bars are the real frame differences, the optical flow is Farneback on the real shot. Output: JPEG/PNG pictures and
data.json, all in --out (never in the repository: the pictures are frames of the footage).
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
from skimage import color

from animecheck import config, i18n
from animecheck.video.clip import Clip
from animecheck.video.runner import check_video
from animecheck.verify import verify_video

THUMB_STEP = 4  # every 4th frame of the clip goes into the scan strip
FLOW_FRAMES = 200  # the shot shown in "how it thinks": about 8 seconds at 24 fps


def read_frame(cap: cv2.VideoCapture, n: int) -> np.ndarray:
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, n))
    ok, f = cap.read()
    if not ok:
        raise RuntimeError(f"cannot read frame {n}")
    return f


def jpg(path: Path, img: np.ndarray, q: int = 90) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, q])


def crop_box(bbox: list[int], size: tuple[int, int], grow: float = 1.7, aspect: float = 16 / 9) -> tuple[int, int, int, int]:
    """A window around ``bbox`` of the given aspect, ``grow`` times as wide as the box (at least 480 px), kept inside the frame."""
    W, H = size
    x, y, w, h = bbox
    cw = max(w * grow, 480.0)
    ch = cw / aspect
    if ch < h * grow:
        ch = h * grow
        cw = ch * aspect
    cw, ch = min(cw, W), min(ch, H)
    x0 = int(min(max(0, x + w / 2 - cw / 2), W - cw))
    y0 = int(min(max(0, y + h / 2 - ch / 2), H - ch))
    return x0, y0, int(cw), int(ch)


def mean_rgb(img: np.ndarray, bbox: list[int]) -> list[int]:
    x, y, w, h = bbox
    reg = img[y : y + h, x : x + w].reshape(-1, 3).mean(axis=0)
    return [int(round(v)) for v in reg[::-1]]  # BGR -> RGB


def delta_e(a: list[int], b: list[int]) -> float:
    la = color.rgb2lab(np.array([[a]], dtype=np.float64) / 255.0)
    lb = color.rgb2lab(np.array([[b]], dtype=np.float64) / 255.0)
    return float(color.deltaE_ciede2000(la, lb)[0, 0])


def gray_small(img: np.ndarray, w: int = 320) -> np.ndarray:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (w, round(g.shape[0] * w / g.shape[1])), interpolation=cv2.INTER_AREA).astype(np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--assets", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    assets, out = a.assets.expanduser(), a.out.expanduser()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    meta = json.loads((assets / "assets.json").read_text(encoding="utf-8"))
    planted_mp4, fixed_mp4 = assets / "planted.mp4", assets / "fixed.mp4"

    print("checking the planted clip with the app's own checks ...", flush=True)
    rep_dir = out / "_report"
    rep = check_video(planted_mp4, rep_dir, crops=False)
    info = rep.info
    W, H, N, fps = info.width, info.height, info.frame_count, info.fps
    shown = [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]

    def planted_for(f) -> dict | None:  # type: ignore[no-untyped-def]
        for e in meta["planted"]:
            if e["code"] == f.code and set(f.frames) & set(range(e["frames"][0] - 1, e["frames"][-1] + 2)):
                return e
        return None

    catches_src = []
    for f in shown:
        e = planted_for(f)
        if e is not None and all(e is not planted_for(g) or g is f or g.confidence < f.confidence for g in catches_src):
            catches_src.append(f)
    # one flag per planted mistake (the one with the highest confidence)
    best: dict[int, object] = {}
    for f in shown:
        e = planted_for(f)
        if e is None:
            continue
        k = id(e)
        if k not in best or f.confidence > best[k].confidence:  # type: ignore[attr-defined]
            best[k] = f
    catches_src = sorted(best.values(), key=lambda f: f.frame)  # type: ignore[attr-defined]
    print(f"{len(shown)} shown, {len(catches_src)} planted mistakes found of {len(meta['planted'])}", flush=True)

    cap = cv2.VideoCapture(str(planted_mp4))
    capf = cv2.VideoCapture(str(fixed_mp4))
    with Clip(planted_mp4) as clip:
        tc = {f.frame: clip.tc(f.frame) for f in rep.flags}
        diff = [float(x) for x in clip.diff]

    # ---- the catches ------------------------------------------------------------------------------------------------------------------
    catches = []
    for idx, f in enumerate(catches_src):
        n = f.frame
        prev, cur, fixed = read_frame(cap, n - 1), read_frame(cap, n), read_frame(capf, n)
        d = out / f"c{idx}"
        jpg(d / "prev.jpg", prev, 90)
        jpg(d / "cur.jpg", cur, 90)
        jpg(d / "fixed.jpg", fixed, 90)
        bbox = list(f.bbox) if f.bbox else None
        item: dict = {"i": idx, "code": f.code, "frame": n, "frames": f.frames, "tc": tc.get(n, ""), "bbox": bbox, "confidence": f.confidence,
                      "label": i18n.label(f.code, "ja"), "what": i18n.what(f.code, "ja"), "label_en": i18n.label(f.code, "en"), "dir": f"c{idx}"}
        if bbox:
            x0, y0, cw, ch = crop_box(bbox, (W, H))
            item["crop"] = [x0, y0, cw, ch]
            for name, img in (("prev", prev), ("cur", cur), ("fixed", fixed)):
                jpg(d / f"{name}_crop.jpg", cv2.resize(img[y0 : y0 + ch, x0 : x0 + cw], (640, round(640 * ch / cw)), interpolation=cv2.INTER_AREA), 88)
        if f.code == "COLOR_POP" and bbox:
            exp, fnd = mean_rgb(prev, bbox), mean_rgb(cur, bbox)
            item.update(expected=exp, found=fnd, delta_e=round(delta_e(exp, fnd), 1))
        elif f.code == "ELEMENT_DROP" and bbox:
            x, y, w, h = bbox
            g = cv2.cvtColor(prev[y : y + h, x : x + w], cv2.COLOR_BGR2GRAY)
            edges = cv2.dilate(cv2.Canny(g, 70, 150), np.ones((3, 3), np.uint8))
            ghost = np.zeros((h, w, 4), np.uint8)
            ghost[edges > 0] = (255, 255, 255, 255)
            cv2.imwrite(str(d / "ghost.png"), ghost)
            item["ghost"] = f"c{idx}/ghost.png"
        elif f.code == "JITTER" and bbox:
            x, y, w, h = bbox
            a_ = cv2.cvtColor(prev[y : y + h, x : x + w], cv2.COLOR_BGR2GRAY).astype(np.float32)
            b_ = cv2.cvtColor(cur[y : y + h, x : x + w], cv2.COLOR_BGR2GRAY).astype(np.float32)
            (sx, sy), resp = cv2.phaseCorrelate(a_, b_, cv2.createHanningWindow((w, h), cv2.CV_32F))
            item.update(shift=[round(float(sx), 1), round(float(sy), 1)], shift_px=round(float(np.hypot(sx, sy)), 1), shift_analysis=round(float(np.hypot(sx, sy)) * 320 / W, 1))
        elif f.code == "FRAME_DUP_DROP":
            lo, hi = max(1, n - 11), min(N - 1, n + 11)
            seq = []
            cur_g = gray_small(read_frame(cap, lo - 1))
            for k in range(lo, hi + 1):
                g = gray_small(read_frame(cap, k))
                seq.append(round(float(np.abs(g - cur_g).mean()), 2))
                cur_g = g
            item.update(cadence=seq, cadence_first=lo, cadence_hit=n - lo)
        elif f.code == "BLANK_FRAME":
            lum = []
            for k in range(n - 4, n + 5):
                lum.append(round(float(cv2.cvtColor(read_frame(cap, k), cv2.COLOR_BGR2GRAY).mean()) / 255 * 100, 1))
            item.update(lum=lum, lum_first=n - 4)
        catches.append(item)

    # ---- verification (the app's own) -----------------------------------------------------------------------------------------------
    print("verifying against the fixed clip ...", flush=True)
    only = {(c["code"], c["frame"]) for c in catches}
    vres = verify_video(planted_mp4, fixed_mp4, rep_dir, with_pictures=False, only=only)
    status = {(it.code, it.frame): it.status for it in vres.items}
    for c in catches:
        c["status"] = status.get((c["code"], c["frame"]), "fixed")

    # ---- the scan strip and the heat ------------------------------------------------------------------------------------------------------
    print("thumbnails ...", flush=True)
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    thumbs = 0
    for n in range(0, N, THUMB_STEP):
        jpg(out / "thumbs" / f"{n // THUMB_STEP:04d}.jpg", cv2.resize(read_frame(cap, n), (256, 144), interpolation=cv2.INTER_AREA), 72)
        thumbs += 1
    heat = [0] * N
    for f in rep.flags:
        for n in f.frames:
            if 0 <= n < N:
                heat[n] += 1

    # ---- "how it thinks": the optical flow of a real shot -----------------------------------------------------------------------------------
    print("optical flow ...", flush=True)
    # the shot to show: the stretch of FLOW_FRAMES frames with the most steady movement (cuts and flashes count against it)
    d_ = np.minimum(np.array(diff[:N], dtype=np.float32), 35.0)
    cuts = (np.array(diff[:N], dtype=np.float32) > 60.0).astype(np.float32)
    NF = int(capf.get(cv2.CAP_PROP_FRAME_COUNT))  # the fixed clip has no inserted duplicate: one frame shorter
    lum = np.array([float(cv2.cvtColor(read_frame(capf, n), cv2.COLOR_BGR2GRAY).mean()) for n in range(0, NF, 2)], dtype=np.float32)  # every 2nd frame is enough to find dark stretches
    dark = np.zeros(N, np.float32)
    dark[: min(N, len(lum) * 2)] = np.repeat((lum < 30).astype(np.float32), 2)[:N]
    best, start = -1e9, 0
    for s0 in range(0, NF - FLOW_FRAMES - 2, 12):
        sc = float(d_[s0 : s0 + FLOW_FRAMES].sum() - 90.0 * cuts[s0 : s0 + FLOW_FRAMES].sum() - 60.0 * dark[s0 : s0 + FLOW_FRAMES].sum())
        if sc > best:
            best, start = sc, s0
    print(f"flow shot: frames {start}-{start + FLOW_FRAMES}", flush=True)
    prev_g = None
    flow_meta = {"start": start, "count": FLOW_FRAMES, "arrows": [], "palette": []}
    for k in range(FLOW_FRAMES):
        img = read_frame(capf, start + k)
        small = cv2.resize(img, (480, 270), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        jpg(out / "flow" / f"b{k:03d}.jpg", cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA), 84)
        if prev_g is not None:
            fl = cv2.calcOpticalFlowFarneback(prev_g, g, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            mag, ang = cv2.cartToPolar(fl[..., 0], fl[..., 1])
            hsv = np.zeros((270, 480, 3), np.uint8)
            hsv[..., 0] = (ang * 180 / np.pi / 2).astype(np.uint8)
            hsv[..., 1] = 255
            hsv[..., 2] = 255
            rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
            alpha = np.clip(mag * 38, 0, 215).astype(np.uint8)
            cv2.imwrite(str(out / "flow" / f"f{k:03d}.png"), np.dstack([rgb, alpha]))
            dh = cv2.applyColorMap(np.clip(np.abs(g.astype(np.int16) - prev_g.astype(np.int16)) * 4, 0, 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
            da = np.clip(np.abs(g.astype(np.int16) - prev_g.astype(np.int16)) * 6, 0, 235).astype(np.uint8)
            cv2.imwrite(str(out / "flow" / f"d{k:03d}.png"), np.dstack([dh, da]))
            gy, gx = np.mgrid[8:270:24, 8:480:24]
            vec = fl[gy, gx]
            flow_meta["arrows"].append([[round(float(v), 1) for v in row] for row in vec.reshape(-1, 2)])
        else:
            flow_meta["arrows"].append([])
        px = cv2.resize(small, (64, 36), interpolation=cv2.INTER_AREA).reshape(-1, 3).astype(np.float32)
        _, labels, centers = cv2.kmeans(px, 5, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 8, 1.0), 2, cv2.KMEANS_PP_CENTERS)
        counts = np.bincount(labels.ravel(), minlength=5) / len(labels)
        order = np.argsort(-counts)
        flow_meta["palette"].append([[*[int(v) for v in centers[o][::-1]], round(float(counts[o]), 3)] for o in order])
        prev_g = g

    data = {"fps": fps, "frames": N, "width": W, "height": H, "thumbs": thumbs, "thumb_step": THUMB_STEP, "heat": heat, "shown": len(shown), "flags_total": len(rep.flags),
            "catches": catches, "flow": flow_meta, "verify": {"fixed": sum(c["status"] == "fixed" for c in catches), "total": len(catches), "headline": vres.headline_ja},
            "check_seconds": round(float(rep.seconds), 1), "source": meta.get("source", ""), "seconds": round(N / fps, 1)}
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out / 'data.json'}: {len(catches)} catches, {thumbs} thumbnails, {FLOW_FRAMES} flow frames", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
