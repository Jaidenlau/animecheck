"""Synthesised sound effects for the demo video (numpy only, nothing recorded or downloaded): click, key, tick, whoosh, zap, pop, chime.

    .venv/bin/python scripts/demo_sfx.py EVENTS.json OUT.wav [--seconds S]

EVENTS.json is a list of {"t": seconds, "kind": "click" | "key" | "tick" | "whoosh" | "zap" | "pop" | "chime" | "end", "gain": 0..1 (optional)}.
The result is a 48 kHz stereo 16-bit WAV of S seconds (default: the last event plus a tail)."""

from __future__ import annotations

import argparse
import json
import wave
from pathlib import Path

import numpy as np

SR = 48000


def _t(d: float) -> np.ndarray:
    return np.arange(int(SR * d)) / SR


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / decay)


def click(rng: np.random.Generator) -> np.ndarray:
    """A soft mouse click: a short band-limited noise tick over a low thump."""
    n = int(SR * 0.07)
    noise = rng.standard_normal(n)
    noise = np.convolve(noise, np.ones(6) / 6, mode="same") - np.convolve(noise, np.ones(40) / 40, mode="same")
    thump = np.sin(2 * np.pi * 170 * _t(0.07)) * 0.7
    return (noise * 0.9 + thump) * _env(n, 0.0007, 0.012) * 0.9


def key(rng: np.random.Generator) -> np.ndarray:
    """A keyboard key: a slightly higher, drier click."""
    n = int(SR * 0.05)
    noise = rng.standard_normal(n)
    noise = np.convolve(noise, np.ones(3) / 3, mode="same") - np.convolve(noise, np.ones(25) / 25, mode="same")
    tone = np.sin(2 * np.pi * 420 * _t(0.05)) * 0.35
    return (noise * 0.8 + tone) * _env(n, 0.0005, 0.008) * 0.8


def tick(rng: np.random.Generator) -> np.ndarray:
    """A small bright blip for a problem arriving in the list."""
    d = 0.11
    t = _t(d)
    return (np.sin(2 * np.pi * 1320 * t) + 0.4 * np.sin(2 * np.pi * 1980 * t)) * _env(len(t), 0.002, 0.03) * 0.45


def pop(rng: np.random.Generator) -> np.ndarray:
    d = 0.14
    t = _t(d)
    f = 520 + 380 * np.exp(-t / 0.03)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), 0.002, 0.05) * 0.6


def whoosh(rng: np.random.Generator) -> np.ndarray:
    """Filtered noise that sweeps up and fades: a camera move or a change of view."""
    d = 0.55
    n = int(SR * d)
    noise = rng.standard_normal(n)
    out = np.zeros(n)
    lp = 0.0
    t = np.arange(n) / SR
    cut = 0.015 + 0.22 * np.sin(np.pi * np.minimum(1, t / d)) ** 2  # one-pole low-pass whose cutoff rises then falls
    for i in range(n):
        lp += cut[i] * (noise[i] - lp)
        out[i] = lp
    env = np.sin(np.pi * np.minimum(1, t / d)) ** 1.6
    return out * env * 2.2


def zap(rng: np.random.Generator) -> np.ndarray:
    """The auto-fix: a quick rising two-note sparkle."""
    d = 0.34
    t = _t(d)
    f = 520 * 2 ** (t / d * 1.6)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR)
    s += 0.35 * np.sin(2 * np.pi * np.cumsum(f * 2) / SR)
    return s * _env(len(t), 0.004, 0.11) * 0.45


def chime(rng: np.random.Generator) -> np.ndarray:
    """合格: a warm three-note rising chime with a long tail."""
    out = np.zeros(int(SR * 2.4))
    for k, (f, at) in enumerate(((523.25, 0.0), (659.25, 0.11), (783.99, 0.22), (1046.5, 0.36))):
        t = _t(2.0)
        s = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t) + 0.12 * np.sin(2 * np.pi * 3 * f * t)) * _env(len(t), 0.004, 0.55)
        i = int(at * SR)
        out[i : i + len(s)] += s[: len(out) - i] * 0.3
    return out


def end(rng: np.random.Generator) -> np.ndarray:
    t = _t(1.6)
    return (np.sin(2 * np.pi * 261.63 * t) + 0.6 * np.sin(2 * np.pi * 392.0 * t)) * _env(len(t), 0.05, 0.5) * 0.25


def hit(rng: np.random.Generator) -> np.ndarray:
    """An impact: a low sine that drops, a burst of noise, a short bright crack."""
    d = 1.1
    t = _t(d)
    f = 44 + 90 * np.exp(-t / 0.05)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), 0.001, 0.28)
    noise = rng.standard_normal(len(t))
    noise = np.convolve(noise, np.ones(5) / 5, mode="same") * _env(len(t), 0.0005, 0.07)
    crack = np.sin(2 * np.pi * 1900 * t) * _env(len(t), 0.0005, 0.012) * 0.5
    return (boom * 1.0 + noise * 0.55 + crack) * 0.95


def riser(rng: np.random.Generator) -> np.ndarray:
    """A rising swell of filtered noise and a climbing tone, about a second."""
    d = 1.0
    n = int(SR * d)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    out = np.zeros(n)
    lp = 0.0
    cut = 0.01 + 0.5 * (t / d) ** 2
    for i in range(n):
        lp += cut[i] * (noise[i] - lp)
        out[i] = lp
    tone = np.sin(2 * np.pi * np.cumsum(180 * 2 ** (t / d * 3.2)) / SR) * 0.25
    return (out * 2.4 + tone) * (t / d) ** 1.8 * 0.6


def count(rng: np.random.Generator) -> np.ndarray:
    """A very small tick for a fast counter."""
    t = _t(0.03)
    return np.sin(2 * np.pi * 2200 * t) * _env(len(t), 0.0004, 0.006) * 0.35


KINDS = {"hit": hit, "riser": riser, "count": count, "click": click, "key": key, "tick": tick, "pop": pop, "whoosh": whoosh, "zap": zap, "chime": chime, "end": end}


def render(events: list[dict], seconds: float | None = None, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    last = max((e["t"] for e in events), default=0.0)
    total = seconds if seconds is not None else last + 3.0
    buf = np.zeros(int(total * SR) + SR)
    for e in events:
        snd = KINDS[e["kind"]](rng) * float(e.get("gain", 1.0))
        pitch = float(e.get("pitch", 1.0))
        if pitch != 1.0:  # a slightly different pitch for each use of a sound: resample
            snd = np.interp(np.arange(0, len(snd) - 1, pitch), np.arange(len(snd)), snd)
        i = int(max(0.0, e["t"]) * SR)
        buf[i : i + len(snd)] += snd[: max(0, len(buf) - i)]
    buf = buf[: int(total * SR)]
    peak = float(np.abs(buf).max()) or 1.0
    if peak > 0.89:  # keep headroom without squashing a quiet mix
        buf = buf * (0.89 / peak)
    return buf


def write_wav(path: Path, mono: np.ndarray) -> None:
    pcm = (np.clip(mono, -1, 1) * 32767).astype("<i2")
    stereo = np.repeat(pcm[:, None], 2, axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("events", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seconds", type=float, default=None)
    a = ap.parse_args()
    write_wav(a.out, render(json.loads(a.events.read_text(encoding="utf-8")), a.seconds))


if __name__ == "__main__":
    main()
