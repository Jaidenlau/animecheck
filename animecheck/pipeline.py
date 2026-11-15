"""One command from a studio's delivery to the Japanese report and the retake list (SPEC Step 41).

`animecheck run <delivery> --out DIR` looks at what the delivery is (a cut folder of ours, TGA files, PNG / TIFF files, a PSD delivery, an OpenToonz TLV, a PaintBucket-Character folder),
converts it into a NEW cut folder with the adapter for that format, runs every check and writes the report and the retake list. Nothing is drawn, the delivery is never written, and every
refusal says what was found and what to do, in Japanese and in English (never a traceback).

Order when a folder holds several kinds (a PSD delivery often carries a colour model PNG): our cut folder, PaintBucket-Character, TLV, PSD, TGA, PNG / TIFF.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.html import write_html
from animecheck.report.json_out import report_to_json
from animecheck.schemas import Palette

IMAGE_EXT = {".png", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi"}
KINDS = {
    "cut": ("AnimeCheckのカットフォルダ", "an AnimeCheck cut folder"),
    "pbc": ("PaintBucket-Characterフォルダ", "a PaintBucket-Character folder"),
    "tlv": ("OpenToonz TLV", "an OpenToonz TLV level"),
    "psd": ("PSD納品フォルダ", "a PSD delivery"),
    "tga": ("TGA連番", "a TGA sequence"),
    "images": ("PNG / TIFF連番", "a PNG / TIFF sequence"),
}


class RunError(ValueError):
    """A refusal or a failure with its message in both languages (Japanese first)."""

    def __init__(self, ja: str, en: str) -> None:
        super().__init__(f"{ja}\n{en}")
        self.ja, self.en = ja, en


@dataclass
class Detected:
    kind: str
    path: Path  # the folder, or the one .tlv file
    seen: str = ""
    ignored: dict[str, int] = field(default_factory=dict)  # other supported kinds in the same folder, not read in this run


@dataclass
class CutResult:
    name: str
    cut: Path
    folder: Path  # where this cut's report and retake list were written
    report_html: Path
    report_json: Path
    problems: int
    by_severity: dict[str, int]
    low_confidence: int
    retake_files: list[Path]
    skipped_layers: list[str]
    notes: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    detected: Detected
    cuts: list[CutResult]
    out: Path


def _files(src: Path) -> list[Path]:
    return [p for p in sorted(src.rglob("*")) if p.is_file() and not any(part.startswith(".") for part in p.relative_to(src).parts)]


def detect(src: Path) -> Detected:
    """What the delivery is. Raises RunError, saying what was found, when it is none of the supported formats."""
    if not src.exists():
        raise RunError(f"{src} が見つかりません。", f"{src} does not exist.")
    if src.is_file():
        ext = src.suffix.lower()
        if ext == ".tlv":
            return Detected("tlv", src, str(src.name))
        if ext in VIDEO_EXT:
            raise RunError("動画ファイルです。映像の検査は animecheck check-video を使ってください。", "That is a video file: use animecheck check-video for footage.")
        if ext == ".clip":
            raise RunError(".clip は読めません。CLIP STUDIOから PNG / TIFF連番 か PSD に書き出してください。", ".clip files are not read: export a PNG or TIFF sequence or a layered PSD from CLIP STUDIO.")
        raise RunError("フォルダ（または .tlv ファイル）を指定してください。", "Give a folder (or one .tlv file), not a single file.")
    if (src / "cut.json").is_file():
        return Detected("cut", src, "cut.json")
    if (src / "gt").is_dir() and (src / "line").is_dir() and (src / "colorbook.yml").is_file():
        return Detected("pbc", src, "gt/, line/, colorbook.yml")
    files = _files(src)
    by: dict[str, list[Path]] = {"tlv": [], "psd": [], "tga": [], "images": []}
    for p in files:
        ext = p.suffix.lower()
        if ext == ".tlv":
            by["tlv"].append(p)
        elif ext == ".psd":
            by["psd"].append(p)
        elif ext == ".tga":
            by["tga"].append(p)
        elif ext in IMAGE_EXT:
            by["images"].append(p)
    for kind in ("tlv", "psd", "tga", "images"):
        if by[kind]:
            if kind == "tlv" and len(by["tlv"]) > 1:
                names = ", ".join(p.name for p in by["tlv"][:5])
                raise RunError(f"TLVが{len(by['tlv'])}個あります（{names}）。1つずつ指定してください。", f"There are {len(by['tlv'])} TLV levels ({names}): pass one .tlv file at a time.")
            skip = {k: len(v) for k, v in by.items() if k != kind and v and not (kind == "psd" and k == "images")}  # a colour model PNG beside PSDs is normal
            return Detected(kind, by["tlv"][0] if kind == "tlv" else src, f"{len(by[kind])} files", skip)
    others = sorted({p.suffix.lower() for p in files if p.suffix})[:8]
    if any(p.suffix.lower() in VIDEO_EXT for p in files):
        raise RunError("動画ファイルしかありません。映像の検査は animecheck check-video を使ってください。", "Only video files here: use animecheck check-video for footage.")
    found = ", ".join(others) if others else "なし / none"
    raise RunError(
        f"読める形式が見つかりません（見つかった拡張子: {found}）。対応: カットフォルダ、TGA、PNG / TIFF、PSD、TLV、PaintBucket-Character。",
        f"No supported format found (extensions seen: {found}). Supported: a cut folder, TGA, PNG / TIFF, PSD, TLV, PaintBucket-Character.",
    )


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _check_out(src: Path, out: Path) -> None:
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise RunError(f"出力先 {out} は空のフォルダではありません。上書きしません。新しい場所を指定してください。", f"The output folder {out} is not empty; refusing to overwrite. Pass a new folder.")
    src_dir = src if src.is_dir() else src.parent
    if _inside(out, src_dir) or _inside(src_dir, out):
        raise RunError("出力先は納品フォルダの外にしてください（納品データは書き換えません）。", "The output folder must be outside the delivery folder (the delivery is never written).")


def _tidy(out: Path, created: bool) -> None:
    """A run that failed leaves no half-written folder behind (only a folder this run made)."""
    if created:
        import shutil

        shutil.rmtree(out, ignore_errors=True)


def _check_palette(d: Detected, palette: Path | None) -> None:
    """A palette.json that exists but is not a colour model is a message about that file, not an unexpected error."""
    if d.kind not in ("tga", "images", "psd"):
        return
    path = palette or d.path / "palette.json"
    if not path.is_file():
        return
    try:
        Palette(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError) as e:
        where = f" ({e.msg}, {e.lineno}行目 / line {e.lineno})" if isinstance(e, json.JSONDecodeError) else ""
        raise RunError(f"色指定 {path.name} を読めません（色指定のJSONではありません）{where}", f"Cannot read the colour model {path.name}: it is not a colour-model JSON{where}.") from e


def _memory_note(cut_path: Path) -> str | None:
    """A heads-up (never a refusal) when the batch module's deliberately high estimate does not fit the machine's RAM share."""
    from animecheck import batch

    need, have = batch.estimate_folder_mb(cut_path), batch.default_memory_mb()
    if need <= have:
        return None
    return (f"画像が大きいため、メモリ不足になる可能性があります（目安 {need / 1024:.1f} GB、使える目安 {have / 1024:.1f} GB）。他のアプリを閉じてください。 / "
            f"The pictures are large: this may run out of memory (estimate {need / 1024:.1f} GB, about {have / 1024:.1f} GB available). Close other apps.")


def _convert(d: Detected, work: Path, *, palette: Path | None, studio_profile: Path | None, timesheet: Path | None, fps: int, say: Callable[[str], None]) -> list[tuple[str, Path, list[str]]]:
    """Convert into new cut folders under `work`; returns (name, cut folder, notes) for each."""
    if d.kind == "cut":
        return [(d.path.name, d.path, [])]
    if d.kind == "tga":
        from animecheck.io.adapters import tga

        r = tga.convert_tga_folder(d.path, work / "cut", palette=palette, timesheet=timesheet, fps=fps)
        return [(d.path.name, r.out, list(r.notes))]
    if d.kind == "images":
        from animecheck.io.adapters import image_seq

        r2 = image_seq.convert_image_folder(d.path, work / "cut", palette=palette, timesheet=timesheet, fps=fps)
        return [(d.path.name, r2.out, list(r2.notes))]
    if d.kind == "tlv":
        from animecheck.io.adapters import tlv

        r3 = tlv.convert_tlv(d.path, work / "cut", palette=palette, fps=fps)
        return [(d.path.stem, r3.out, list(r3.notes))]
    if d.kind == "pbc":
        from animecheck.io.adapters import pbc

        r4 = pbc.convert_character(d.path, work / "cuts")
        return [(Path(c).name, Path(c) if Path(c).is_absolute() else work / "cuts" / Path(c).name, []) for c in r4.cuts]
    # PSD delivery: needs the studio's layer mapping and a colour model
    try:
        from animecheck.io.adapters.psd import load_profile
    except ImportError as e:
        raise RunError('PSDの読み込みには追加パッケージが必要です: pip install -e ".[psd]"', 'Reading PSDs needs its optional package: pip install -e ".[psd]"') from e
    from animecheck.io.importer import import_delivery

    prof = studio_profile or d.path / "studio_profile.json"
    if not prof.is_file():
        raise RunError(f"スタジオ設定ファイルがありません（探した場所: {prof}）。--studio-profile で studio_profile.json を指定してください。", f"No studio profile (looked for {prof}): pass --studio-profile studio_profile.json.")
    pal = palette or d.path / "palette.json"
    if not pal.is_file():
        raise RunError(f"色指定（palette.json）がありません（探した場所: {pal}）。--palette で指定してください。", f"No colour model (looked for {pal}): pass --palette palette.json.")
    try:
        colour_model = Palette(**json.loads(pal.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        raise RunError(f"色指定 {pal} を読めません: {e}", f"Cannot read the colour model {pal}: {e}") from e
    res = import_delivery(d.path, work / "cut", profile=load_profile(prof), palette=colour_model, fps=fps)
    return [(d.path.name, work / "cut", list(res.notes))]


def run_pipeline(
    src: Path,
    out: Path,
    *,
    palette: Path | None = None,
    studio_profile: Path | None = None,
    timesheet: Path | None = None,
    fps: int = 24,
    lang: str = "ja",
    formats: tuple[str, ...] = ("xlsx", "html"),
    say: Callable[[str], None] = lambda s: None,
) -> RunResult:
    """Detect, convert, check, write the report and the retake list. Raises RunError with a bilingual message for every refusal and for an unreadable file."""
    from animecheck import applog
    from animecheck import retake_list as rl
    from animecheck.i18n import LANGS
    from animecheck.io.adapters import image_seq, pbc, tga, tlv
    langs = LANGS if lang == "all" else (lang,)
    if any(x not in LANGS for x in langs) or any(x not in ("xlsx", "html", "csv", "pdf") for x in formats):
        raise RunError("--lang は ja / en / zh / all、--format は xlsx, html, csv, pdf の組み合わせです。", "--lang must be ja, en, zh or all; --format a list of xlsx, html, csv, pdf.")
    src, out = Path(src), Path(out)
    d = detect(src)
    _check_out(src, out)
    _check_palette(d, palette)
    say(f"形式 / Format: {KINDS[d.kind][0]} / {KINDS[d.kind][1]}")
    made_out = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    expected: tuple[type[BaseException], ...] = (tga.TgaError, image_seq.ImageSeqError, tlv.TlvError, pbc.PbcError, CutFormatError, FileExistsError)
    try:
        try:  # the PSD side needs the optional psd-tools: without it every other format must still work
            from animecheck.io.adapters.psd import PsdImportError
            from animecheck.io.importer import DeliveryError

            expected = expected + (PsdImportError, DeliveryError)
        except ImportError:
            pass
        say("変換 / Converting ..." if d.kind != "cut" else "カットフォルダをそのまま検査 / Checking the cut folder in place")
        made = _convert(d, out, palette=palette, studio_profile=studio_profile, timesheet=timesheet, fps=fps, say=say)
        results: list[CutResult] = []
        names = {"tlv": "TLV", "psd": "PSD", "tga": "TGA", "images": "PNG / TIFF"}
        for name, cut_path, notes in made:
            notes = list(notes)
            for kind, n in d.ignored.items():
                notes.append(f"同じフォルダにある {names[kind]} {n}個は使っていません（1回に読む形式は1つだけです）。 / {n} {names[kind]} file(s) in the same folder were not used (one format is read per run).")
            mem = _memory_note(cut_path)
            if mem:
                notes.append(mem)
                say(mem)
            folder = out if len(made) == 1 else out / name
            folder.mkdir(parents=True, exist_ok=True)
            say(f"検査 / Checking {name} ...")
            cut = load_cut(cut_path)
            report = run_all(cut)
            html_path = write_html(folder / "report.html", cut, report)
            json_path = html_path.with_suffix(".json")
            json_path.write_text(report_to_json(report), encoding="utf-8")
            shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
            rows = rl.cut_rows(cut, report)
            written: list[Path] = []
            for lg in langs:
                written += rl.export_all(rows, folder / f"retake_list_{lg}", lg, formats)
            results.append(CutResult(
                name=name, cut=cut_path, folder=folder, report_html=html_path, report_json=json_path, problems=len(shown),
                by_severity={s: sum(f.severity == s for f in shown) for s in ("high", "medium", "low")}, low_confidence=len(report.flags) - len(shown),
                retake_files=written, skipped_layers=[f"{s.layer + ' ' if s.layer else ''}{s.name}" for s in report.skipped_layers], notes=notes,
            ))
    except RunError:
        _tidy(out, made_out)
        raise
    except KeyboardInterrupt:
        _tidy(out, made_out)
        raise
    except expected as e:
        _tidy(out, made_out)
        applog.logger.error("run failed: %s", e, exc_info=e)
        raise RunError(str(e).split("\n")[0], str(e).split("\n")[-1]) from e
    except OSError as e:  # a read-only or full disk, a path that cannot be written
        _tidy(out, made_out)
        applog.logger.error("run failed: %s", e, exc_info=e)
        raise RunError(f"ファイルを読み書きできませんでした（{e.strerror or type(e).__name__}）。出力先の空き容量と書き込み権限を確認してください。", f"A file could not be read or written ({e.strerror or type(e).__name__}): check the free space and write permission of the output folder.") from e
    except MemoryError as e:
        _tidy(out, made_out)
        applog.logger.error("run failed: out of memory", exc_info=e)
        raise RunError("メモリが足りません。画像が大きすぎるか、他のアプリを閉じてください。", "Out of memory: the pictures are very large; close other apps and try again.") from e
    except Exception as e:  # an odd file must never end in a stack trace
        _tidy(out, made_out)
        applog.logger.error("run failed: %s", e, exc_info=e)
        raise RunError(
            f"予期しないエラーで検査できませんでした（{type(e).__name__}）。animecheck log-path のログとデータを確認してください。",
            f"The check stopped on an unexpected error ({type(e).__name__}). Details are in the log (animecheck log-path).",
        ) from e
    return RunResult(detected=d, cuts=results, out=out)
