"""Free-check cases (SPEC Step 48): one studio cut, checked, reviewed by a person, exported, and the footage deleted afterwards.

A case is a folder under the cases root (``~/Desktop/passato-data/cases``; ``PASSATO_CASES`` or ``--root`` change it), named by date and number (``20261116-01``), so the studio's name is
never in a path. Inside:

    case.json    who (studio name), when, the purge-by date (30 days), what kind of delivery, where the review target is, the status
    delivery/    a COPY of what the studio sent (the original is never touched; delete the original yourself)
    run/         the draft check: converted cut, report.html / report.json / retake lists, crops. Draft = every flag, nothing reviewed. Never sent.
    send/        written by ``export-case``: only the flags a person marked 正しい, as the Japanese report and the retake list
    counts.json  written by ``purge``: how many flags of each check were true and false. No studio name, no file name, no picture. The only thing kept.

The review screen is the app's own (``serve`` for a cel cut, ``serve-video`` for footage); its 正しい / 誤検出 buttons save next to the cut or the report, and everything here reads those
files. Nothing is ever sent anywhere by this module.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from animecheck import config
from animecheck import feedback as fb

PURGE_DAYS = 30
CASE_FILE = "case.json"
COUNTS_FILE = "counts.json"
MARKER = "passato-case"
VIDEO_EXT = (".mp4", ".mov", ".m4v")
ENV_ROOT = "PASSATO_CASES"


def default_root() -> Path:
    env = os.environ.get(ENV_ROOT)
    return Path(env).expanduser() if env else Path.home() / "Desktop" / "passato-data" / "cases"


def _today() -> date:
    return date.today()


class CaseError(ValueError):
    """A refusal or failure with its message in both languages (Japanese first)."""

    def __init__(self, ja: str, en: str) -> None:
        super().__init__(f"{ja}\n{en}")
        self.ja, self.en = ja, en


class Case(BaseModel):
    marker: Literal["passato-case"] = "passato-case"
    version: int = 1
    id: str
    studio: str
    created: str
    purge_by: str
    kind: Literal["cel", "video"]
    format: str
    review: str  # a cel cut: the cut folder; footage: the video file (relative to the case folder)
    shown: int = 0  # flags at or above the display threshold in the draft check
    status: Literal["checked", "exported"] = "checked"
    exported: str | None = None


def load_case(case_dir: Path) -> Case:
    p = case_dir / CASE_FILE
    if not p.is_file():
        done = case_dir / COUNTS_FILE
        if done.is_file() and json.loads(done.read_text(encoding="utf-8")).get("purged"):
            raise CaseError("このケースは消去済みです。", "This case has already been purged.")
        raise CaseError(f"{case_dir} はPassatoのケースフォルダではありません（{CASE_FILE}がありません）。", f"{case_dir} is not a Passato case folder (no {CASE_FILE}).")
    try:
        c = Case(**json.loads(p.read_text(encoding="utf-8")))
    except (ValueError, TypeError) as e:
        raise CaseError(f"{p} を読めません: {str(e).splitlines()[0][:100]}", f"Cannot read {p}: {str(e).splitlines()[0][:100]}") from e
    return c


def _save_case(case_dir: Path, case: Case) -> None:
    (case_dir / CASE_FILE).write_text(case.model_dump_json(indent=1), encoding="utf-8")


def resolve(arg: str | Path, root: Path | None = None) -> Path:
    """A case given as a path, or as its id (``20261116-01``) under the cases root."""
    p = Path(arg).expanduser()
    if p.is_dir():
        return p
    q = (root or default_root()) / str(arg)
    if q.is_dir():
        return q
    raise CaseError(f"ケース {arg} が見つかりません。", f"Case {arg} not found.")


# ---------------------------------------------------------------------------------------------------------- where the footage lives
_SYNC_NAMES = ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "clouddocs", "mobile documents", "box sync", "pcloud", "sync.com")


def sync_warning(root: Path, home: Path | None = None) -> str | None:
    """A warning when the cases folder is inside a folder a cloud service copies elsewhere (OneDrive, Dropbox, iCloud Drive, Google Drive): the studio's footage would leave this computer."""
    home = (home or Path.home()).resolve()
    try:
        r = root.expanduser().resolve()
    except OSError:
        r = root
    named = any(any(part.lower().startswith(n) or n in part.lower() for n in _SYNC_NAMES) for part in r.parts)
    icloud_desktop = (home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "Desktop").exists() and any(r == home / d or (home / d) in r.parents for d in ("Desktop", "Documents"))
    if not (named or icloud_desktop):
        return None
    return (f"警告 / WARNING: {r} はクラウド同期されるフォルダの中にある可能性があります。スタジオの素材がこのPCの外にコピーされるかもしれません。同期されない場所を --root か環境変数 {ENV_ROOT} で指定してください。\n"
            f"  {r} may be inside a cloud-synced folder, which would copy the studio's footage off this computer. Keep cases somewhere that is not synced (--root, or {ENV_ROOT}).")


# ---------------------------------------------------------------------------------------------------------- intake
def _video_in(src: Path) -> Path | None:
    """The one video file of a delivery (the file itself, or the only video in a folder), else None; several videos are refused (one cut per case)."""
    if src.is_file():
        return src if src.suffix.lower() in VIDEO_EXT else None
    vids = [p for p in sorted(src.rglob("*")) if p.is_file() and p.suffix.lower() in VIDEO_EXT and not any(part.startswith(".") for part in p.relative_to(src).parts)]
    if len(vids) > 1:
        raise CaseError(f"動画が{len(vids)}本あります。1ケースにつき1カットです。", f"There are {len(vids)} video files: a case is one cut.")
    return vids[0] if vids else None


def _new_dir(root: Path, today: date) -> tuple[Path, str]:
    root.mkdir(parents=True, exist_ok=True)
    for n in range(1, 100):
        cid = f"{today:%Y%m%d}-{n:02d}"
        try:
            (root / cid).mkdir()
        except FileExistsError:
            continue
        return root / cid, cid
    raise CaseError("同じ日のケースが多すぎます。", "Too many cases on one day.")


def intake(delivery: Path, studio: str, root: Path | None = None, say: Callable[[str], None] = lambda s: None) -> tuple[Path, Case]:
    """Create the case folder, copy the delivery into it, run the check (a draft), write case.json. Nothing is reviewed or sent. A failure leaves no case folder."""
    from animecheck import pipeline
    from animecheck.video.runner import check_video

    studio = studio.strip()
    delivery = Path(delivery).expanduser()
    if not studio:
        raise CaseError("--studio にスタジオ名を指定してください。", "Give the studio's name with --studio.")
    if not delivery.exists():
        raise CaseError(f"{delivery} が見つかりません。", f"{delivery} does not exist.")
    video = _video_in(delivery)
    if video is None and delivery.is_dir() and not any(delivery.iterdir()):
        raise CaseError("空のフォルダです。", "The folder is empty.")
    today = _today()
    root = root or default_root()
    case_dir, cid = _new_dir(root, today)
    try:
        dst = case_dir / "delivery"
        if delivery.is_dir():
            shutil.copytree(delivery, dst, symlinks=True)
            copied = dst
        else:
            dst.mkdir()
            shutil.copy2(delivery, dst / delivery.name)
            copied = dst / delivery.name
        run_dir = case_dir / "run"
        if video is not None:
            vpath = copied if copied.is_file() else dst / video.relative_to(delivery)
            say("形式 / Format: 完成映像 / finished footage")
            try:
                report = check_video(vpath, run_dir)
            except ValueError as e:
                raise CaseError(str(e).split("\n")[0], str(e).split("\n")[-1]) from e
            kind, fmt, review = "video", "video", str(vpath.relative_to(case_dir))
            shown = sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in report.flags)
        else:
            try:
                res = pipeline.run_pipeline(copied, run_dir, lang="ja", say=say)
            except pipeline.RunError as e:
                raise CaseError(e.ja, e.en) from e
            if len(res.cuts) != 1:
                raise CaseError(f"カットが{len(res.cuts)}個あります。1ケースにつき1カットです。", f"The delivery holds {len(res.cuts)} cuts: a case is one cut.")
            kind, fmt, review = "cel", res.detected.kind, str(res.cuts[0].cut.relative_to(case_dir))
            shown = res.cuts[0].problems
        case = Case(id=cid, studio=studio, created=today.isoformat(), purge_by=(today + timedelta(days=PURGE_DAYS)).isoformat(), kind=kind, format=fmt, review=review, shown=shown)
        _save_case(case_dir, case)
        return case_dir, case
    except BaseException:
        shutil.rmtree(case_dir, ignore_errors=True)
        raise


def reminder(case: Case, case_dir: Path) -> str:
    return (f"削除期限 / Purge by: {case.purge_by}（{PURGE_DAYS}日以内）。送付後は必ず消去してください / Purge within {PURGE_DAYS} days of intake, after sending:\n"
            f"  animecheck purge {case_dir}\n"
            "  （受け取った元のファイル（ダウンロードやメール添付）も、ご自身で削除してください / delete the original download or attachment yourself: only the copy in the case is purged）")


# ---------------------------------------------------------------------------------------------------------- reading the review
@dataclass
class Item:
    code: str
    shown: bool  # at or above the display threshold
    verdict: str | None  # "correct", "false_alarm" or None (not reviewed)
    flag: object = field(repr=False, default=None)  # the Flag (cel) or VideoFlag (footage)
    index: int = 0


def cut_folder(case_dir: Path, case: Case) -> Path:
    return case_dir / case.review


def feedback_file(case_dir: Path, case: Case) -> Path:
    return fb.feedback_path(cut_folder(case_dir, case)) if case.kind == "cel" else case_dir / "run" / "video_feedback.json"


def items(case_dir: Path, case: Case | None = None) -> list[Item]:
    """Every flag of the draft check with the person's verdict (None = not reviewed yet)."""
    case = case or load_case(case_dir)
    run = case_dir / "run"
    out: list[Item] = []
    if case.kind == "cel":
        from animecheck.schemas import Report

        report = Report.model_validate_json((run / "report.json").read_text(encoding="utf-8"))
        saved = fb.verdicts(cut_folder(case_dir, case))
        for i, f in enumerate(report.flags):
            out.append(Item(f.code, f.confidence >= config.REPORT_MIN_CONFIDENCE, saved.get(fb.key_of(f)), f, i))
    else:
        from animecheck.video import feedback as vfb
        from animecheck.video.schemas import VideoReport

        vreport = VideoReport.model_validate_json((run / "video_report.json").read_text(encoding="utf-8"))
        marks = vfb.load(run).flags
        for i, vf in enumerate(vreport.flags):
            e = marks.get(vfb.flag_key(vf.code, vf.frame, vf.bbox))
            out.append(Item(vf.code, vf.confidence >= config.REPORT_MIN_CONFIDENCE, e.verdict if e else None, vf, i))
    return out


def tally(its: list[Item]) -> dict[str, dict[str, int]]:
    """Per check: flags confirmed (true), marked 誤検出 (false) and shown but not reviewed. Counts only."""
    out: dict[str, dict[str, int]] = {}
    for it in its:
        if it.verdict is None and not it.shown:
            continue
        t = out.setdefault(it.code, {"true": 0, "false": 0, "unreviewed": 0})
        t["true" if it.verdict == "correct" else "false" if it.verdict == "false_alarm" else "unreviewed"] += 1
    return dict(sorted(out.items()))


def totals(its: list[Item]) -> tuple[int, int, int]:
    """(confirmed, false alarms, shown but not reviewed)."""
    return (sum(i.verdict == "correct" for i in its), sum(i.verdict == "false_alarm" for i in its), sum(i.verdict is None and i.shown for i in its))


# ---------------------------------------------------------------------------------------------------------- export
@dataclass
class Exported:
    files: list[Path]
    confirmed: int
    false_alarms: int
    unreviewed: int
    warnings: list[str] = field(default_factory=list)
    send: Path | None = None


def export_confirmed(case_dir: Path, lang: str = "ja", formats: tuple[str, ...] = ("xlsx", "html"), skip_unreviewed: bool = False) -> Exported:
    """Write ``send/``: the report and the retake list of the flags a person marked 正しい, and nothing else. Flags not reviewed are not sent; they stop the export unless ``skip_unreviewed``."""
    from animecheck import retake_list as rl
    from animecheck.i18n import LANGS

    case = load_case(case_dir)
    langs = LANGS if lang == "all" else (lang,)
    if any(x not in LANGS for x in langs) or any(x not in ("xlsx", "html", "csv", "pdf") for x in formats):
        raise CaseError("--lang は ja / en / zh / all、--format は xlsx, html, csv, pdf の組み合わせです。", "--lang must be ja, en, zh or all; --format a list of xlsx, html, csv, pdf.")
    its = items(case_dir, case)
    ok, bad, open_ = totals(its)
    if open_ and not skip_unreviewed:
        raise CaseError(f"まだ確認していない指摘が{open_}件あります。review で 正しい / 誤検出 を付けてください（確認済みの指摘だけを送る場合は --skip-unreviewed）。",
                        f"{open_} flag(s) have not been reviewed: mark each 正しい or 誤検出 in the review screen (or pass --skip-unreviewed to send only what is confirmed).")
    send = case_dir / "send"
    if send.exists():
        shutil.rmtree(send)
    send.mkdir()
    confirmed = [i for i in its if i.verdict == "correct"]
    written: list[Path] = []
    warnings: list[str] = []
    run = case_dir / "run"
    if case.kind == "cel":
        from animecheck.io.cut_folder import load_cut
        from animecheck.report.html import write_html
        from animecheck.report.json_out import report_to_json
        from animecheck.schemas import Report

        cut = load_cut(cut_folder(case_dir, case))
        report = Report.model_validate_json((run / "report.json").read_text(encoding="utf-8"))
        filtered = report.model_copy(update={"flags": [i.flag for i in confirmed]})  # type: ignore[misc]
        html_path = write_html(send / "report.html", cut, filtered)
        html_path.with_suffix(".json").write_text(report_to_json(filtered), encoding="utf-8")
        written += [html_path, html_path.with_suffix(".json")]
        rows = rl.cut_rows(cut, filtered, include_low=True)
    else:
        from animecheck.video.retakes import render_html
        from animecheck.video.schemas import VideoReport

        vreport = VideoReport.model_validate_json((run / "video_report.json").read_text(encoding="utf-8"))
        crops = {str(n): vreport.crops[str(i.index)] for n, i in enumerate(confirmed) if str(i.index) in vreport.crops}
        vfiltered = vreport.model_copy(update={"flags": [i.flag for i in confirmed], "crops": crops})  # type: ignore[misc]
        (send / "video_report.html").write_text(render_html(vfiltered, run), encoding="utf-8")
        written.append(send / "video_report.html")
        rows = rl.video_rows(vfiltered, run, include_low=True)
    for lg in langs:
        for fmt in formats:
            try:
                written += rl.export_all(rows, send / f"retake_list_{lg}", lg, (fmt,))
            except ValueError as e:  # a PDF needs a Chrome or Edge on this computer
                warnings.append(str(e))
    case.status, case.exported = "exported", _today().isoformat()
    _save_case(case_dir, case)
    return Exported(written, len(confirmed), bad, open_, warnings, send)


# ---------------------------------------------------------------------------------------------------------- purge
@dataclass
class Inventory:
    files: int
    bytes: int


def inventory(case_dir: Path) -> Inventory:
    n = size = 0
    for p in case_dir.rglob("*"):
        if p.name == COUNTS_FILE and p.parent == case_dir:
            continue
        if p.is_file() or p.is_symlink():
            n += 1
            if p.is_file() and not p.is_symlink():
                size += p.stat().st_size
    return Inventory(n, size)


def purge(case_dir: Path, force: bool = False) -> Inventory:
    """Delete everything in the case folder except an anonymous ``counts.json`` (how many flags of each check were true and false). Only a folder with a case.json is touched.

    Refuses a case that has not been exported (the report was never written), unless ``force``. Links are removed, never followed.
    """
    case = load_case(case_dir)
    root = case_dir.resolve()
    if len(root.parts) < 3 or root == Path.home().resolve():
        raise CaseError("安全のため、この場所は消去しません。", "Refusing to purge this location.")
    if case.status != "exported" and not force:
        raise CaseError("まだ送付用ファイルを書き出していません（export-case）。書き出す前に消すと、結果が残りません。それでも消す場合は --force。",
                        "The case has not been exported yet (export-case): purging now would lose the result. Pass --force to purge anyway.")
    try:
        its = items(case_dir, case)
    except (OSError, ValueError):
        its = []
    counts = {"version": 1, "app_version": config.VERSION, "month": case.created[:7], "kind": case.kind, "shown": case.shown, "counts": tally(its), "purged": _today().isoformat()}
    inv = inventory(case_dir)
    (case_dir / "counts.tmp").write_text(json.dumps(counts, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in sorted(case_dir.iterdir()):
        if p.name == "counts.tmp":
            continue
        if p.is_symlink() or p.is_file():
            p.unlink()
        else:
            shutil.rmtree(p)
    os.replace(case_dir / "counts.tmp", case_dir / COUNTS_FILE)
    return inv


# ---------------------------------------------------------------------------------------------------------- listing
@dataclass
class Row:
    id: str
    studio: str
    created: str
    purge_by: str
    status: str  # checked | exported | purged
    overdue: bool
    detail: str = ""


def list_cases(root: Path | None = None) -> list[Row]:
    root = root or default_root()
    rows: list[Row] = []
    if not root.is_dir():
        return rows
    today = _today().isoformat()
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        if (d / CASE_FILE).is_file():
            try:
                c = load_case(d)
            except CaseError:
                continue
            rows.append(Row(c.id, c.studio, c.created, c.purge_by, c.status, today > c.purge_by, f"{c.kind}, {c.shown} shown"))
        elif (d / COUNTS_FILE).is_file():
            try:
                k = json.loads((d / COUNTS_FILE).read_text(encoding="utf-8"))
            except ValueError:
                continue
            rows.append(Row(d.name, "-", k.get("month", ""), "", "purged", False, f"purged {k.get('purged', '')}"))
    return rows
