"""The episode dashboard backend: an episode folder (cut folders inside) or one video, checked in the background, one row per cut or per shot with its 合格 / 要修正 counts,
a progress fraction and the time that is left (SPEC 17).

Cuts run one after the other (light on the machine: another program may be running). The time left is the time so far per frame of the finished cuts times the frames still to do, so it
firms up as cuts finish; for a clip it is the check's own progress. A cut that cannot be loaded or checked becomes a row with its error and never stops the run. Nothing is modified.
"""

from __future__ import annotations

import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from animecheck import config
from animecheck import settings as settings_mod

VIDEO_SUFFIXES = (".mp4", ".mov")
STATUS_ORDER = {"error": 0, "running": 1, "queued": 2, "done": 3}


class EpisodeError(ValueError):
    """Bilingual message."""


class Row(BaseModel):
    id: int
    name: str
    kind: Literal["cut", "shot"]
    path: str = ""
    status: Literal["queued", "running", "done", "error"] = "queued"
    frames: int = 0
    seconds: float = 0.0
    high: int = 0
    medium: int = 0
    low: int = 0
    hidden: int = 0  # findings below the display line (not counted)
    error: str = ""
    start: str = ""
    end: str = ""

    @property
    def total(self) -> int:
        return self.high + self.medium + self.low


def discover_cuts(root: Path) -> list[Path]:
    """The cut folders of an episode folder (or the folder itself when it is one cut), in name order."""
    if (root / "cut.json").is_file():
        return [root]
    return [d for d in sorted(root.iterdir(), key=lambda p: p.name.lower()) if d.is_dir() and not d.name.startswith(".") and (d / "cut.json").is_file()]


class Episode:
    def __init__(self, source: Path, kind: Literal["cuts", "video"]) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.source, self.kind = source, kind
        self.name = source.name
        self.rows: list[Row] = []
        self.state: Literal["running", "done", "error"] = "running"
        self.error = ""
        self.started = time.time()
        self.finished = 0.0
        self.fraction = 0.0  # a clip: the check's own progress
        self._weights: dict[int, float] = {}
        self._done_seconds = 0.0
        self._tmp = Path(tempfile.mkdtemp(prefix="animecheck-episode-"))

    # -- running -------------------------------------------------------------------------------------------------
    def start(self) -> "Episode":
        if self.kind == "cuts":
            from animecheck.io.cut_folder import load_cut

            for i, d in enumerate(discover_cuts(self.source)):
                row = Row(id=i, name=d.name, kind="cut", path=str(d))
                try:
                    row.frames = len(load_cut(d).timesheet.frames)
                except Exception:  # noqa: BLE001  # a cut that does not load is a row with its error when its turn comes
                    row.frames = 0
                self.rows.append(row)
                self._weights[i] = float(max(1, row.frames))
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def _run(self) -> None:
        try:
            self._run_cuts() if self.kind == "cuts" else self._run_video()
            self.state = "done"
        except BaseException as e:  # noqa: BLE001
            self.error, self.state = str(e), "error"
        self.finished = time.time()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _run_cuts(self) -> None:
        from animecheck.checks.runner import run_all
        from animecheck.io.cut_folder import load_cut

        cfg = settings_mod.load()
        for row in self.rows:
            row.status = "running"
            t0 = time.perf_counter()
            try:
                report = run_all(load_cut(Path(row.path)))
                shown = [f for f in report.flags if f.confidence >= cfg.min_confidence(f.code)]
                row.high, row.medium, row.low = (sum(f.severity == s for f in shown) for s in ("high", "medium", "low"))
                row.hidden = len(report.flags) - len(shown)
                row.frames = report.frame_count
                row.status = "done"
            except Exception as e:  # noqa: BLE001
                row.status, row.error = "error", str(e)
            row.seconds = round(time.perf_counter() - t0, 2)
            self._done_seconds += row.seconds
            self._weights[row.id] = float(max(1, row.frames))

    def _run_video(self) -> None:
        from animecheck.video.runner import check_video

        def cb(phase: str, done: int, total: int) -> None:
            lo, hi = {"decode": (0.0, 0.30), "context": (0.30, 0.45), "analysis": (0.45, 0.95), "finish": (0.95, 1.0)}.get(phase, (0.0, 1.0))
            self.fraction = max(self.fraction, lo + (hi - lo) * (min(done, total) / max(1, total)))

        rep = check_video(self.source, self._tmp / "report", crops=False, progress=cb)
        shown = [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        for s in rep.shots:
            mine = [f for f in shown if f.shot == s.index]
            self.rows.append(Row(id=s.index, name=f"{s.index + 1}", kind="shot", status="done", frames=s.end - s.start + 1, start=s.start_tc, end=s.end_tc,
                                 high=sum(f.severity == "high" for f in mine), medium=sum(f.severity == "medium" for f in mine), low=sum(f.severity == "low" for f in mine),
                                 hidden=sum(1 for f in rep.flags if f.shot == s.index) - len(mine)))
        self.fraction = 1.0
        self._done_seconds = rep.seconds

    # -- reading -------------------------------------------------------------------------------------------------
    def progress(self) -> tuple[float, float | None]:
        """(fraction done, seconds left or None while it cannot be told yet)."""
        elapsed = (self.finished or time.time()) - self.started
        if self.state != "running":
            return 1.0, 0.0
        if self.kind == "video":
            f = self.fraction
            return f, (elapsed * (1 - f) / f if f >= 0.05 else None)
        total = sum(self._weights.values()) or 1.0
        done = sum(self._weights[r.id] for r in self.rows if r.status in ("done", "error"))
        done_time = sum(r.seconds for r in self.rows if r.status in ("done", "error"))
        if done <= 0 or done_time <= 0:
            return 0.0, None
        return done / total, done_time / done * (total - done)

    def status(self) -> dict[str, Any]:
        frac, eta = self.progress()
        rows = [{**r.model_dump(), "total": r.total} for r in self.rows]
        done = [r for r in self.rows if r.status == "done"]
        return {"id": self.id, "kind": self.kind, "name": self.name, "source": str(self.source), "state": self.state, "error": self.error, "rows": rows,
                "fraction": round(frac, 4), "eta": None if eta is None else round(eta, 1), "elapsed": round((self.finished or time.time()) - self.started, 1),
                "counts": {"pass": sum(r.total == 0 for r in done), "needs": sum(r.total > 0 for r in done), "running": sum(r.status == "running" for r in self.rows),
                           "queued": sum(r.status == "queued" for r in self.rows), "error": sum(r.status == "error" for r in self.rows), "all": len(self.rows)},
                "findings": {"high": sum(r.high for r in self.rows), "medium": sum(r.medium for r in self.rows), "low": sum(r.low for r in self.rows)}}


class EpisodeManager:
    """The episodes of one running app. Uploaded clips live in a throwaway folder that is removed with the manager."""

    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="animecheck-episodes-"))
        self.jobs: dict[str, Episode] = {}
        self.uploads: dict[str, Path] = {}

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def new_upload(self, name: str) -> Path:
        suffix = Path(name).suffix.lower()
        if suffix not in VIDEO_SUFFIXES:
            raise EpisodeError("mp4またはmovの動画だけ受け付けます / Only .mp4 and .mov clips are accepted")
        p = self.root / f"upload_{uuid.uuid4().hex[:10]}{suffix}"
        self.uploads[p.name] = p
        return p

    def start(self, path: str | Path) -> Episode:
        p = Path(path).expanduser()
        try:
            p = p.resolve()
        except OSError as e:
            raise EpisodeError(f"開けません / cannot open: {e}") from e
        if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES:
            ep = Episode(p, "video")
        elif p.is_dir():
            if not discover_cuts(p):
                raise EpisodeError("このフォルダにはカット（cut.json のあるフォルダ）がありません / No cut folders (with a cut.json) in this folder")
            ep = Episode(p, "cuts")
        else:
            raise EpisodeError("フォルダか、mp4・movの動画を指定してください / Give an episode folder or an .mp4 / .mov clip")
        self.jobs[ep.id] = ep
        return ep.start()

    def get(self, jid: str) -> Episode:
        ep = self.jobs.get(jid)
        if ep is None:
            raise EpisodeError("見つかりません / Not found")
        return ep
