"""AnimeCheck command line. Commands are added step by step (SPEC.md Section 12)."""

from __future__ import annotations

from pathlib import Path
import json
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from typing import Annotated, Optional

import typer

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.eval.score import format_table, score_folders
from animecheck.fixes.apply import fix_cut
from animecheck.io.adapters import palette_image as pimg
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.html import write_html
from animecheck.report.json_out import report_to_json
from animecheck.schemas import Flag, Palette

from animecheck.synthetic.evalset import DEFAULT_ROTATION, make_evalset as build_evalset
from animecheck.synthetic.generate import GenerateParams, default_cut_id, generate_cut
from animecheck.synthetic.inject import InjectionError, inject_errors

# pretty_exceptions_enable=False: an uncaught error reaches sys.excepthook, which writes it to the log file (animecheck.applog).
DEMO_FOLDER = Path(__file__).resolve().parent.parent / "demo"  # built by scripts/build_demo.py

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False, help="AnimeCheck checks, it never draws.")


def _safe_streams() -> None:
    """Output goes to a console or a file whose code page may not hold a character (a Windows console set to cp1252, output redirected to a file): show a ? instead of stopping with UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="replace")
            except (OSError, ValueError):
                pass


@app.callback()
def main(ctx: typer.Context) -> None:
    """AnimeCheck: check anime finishing work before delivery."""
    from animecheck import applog

    _safe_streams()

    if ctx.invoked_subcommand and ctx.invoked_subcommand != "log-path":
        applog.install_excepthook()
        applog.start_command(ctx.invoked_subcommand)
    if ctx.invoked_subcommand and not ctx.invoked_subcommand.startswith("update-"):
        from animecheck import updates

        updates.apply_active()  # the installed, signed update's settings (never fatal: one that does not verify is ignored)


def _log_error(command: str, e: Exception) -> None:
    """Write a handled failure (bad cut folder, refused undo) to the log, with its traceback."""
    from animecheck import applog

    applog.logger.error("%s failed: %s", command, e, exc_info=e)


def _licence_gate() -> None:
    """Offline licence check at the start of the commands that do the work: an expired, damaged or forged licence stops them with the message in Japanese, English and Chinese."""
    from animecheck import licence

    allowed, text = licence.gate()
    if text:
        typer.echo(text, err=True)
    if not allowed:
        raise typer.Exit(3)


@app.command()
def generate(
    out: Annotated[Path, typer.Option("--out", help="Output cut folder (must be empty or new).")],
    seed: Annotated[int, typer.Option(help="Random seed.")] = 1,
    width: Annotated[int, typer.Option(help="Frame width in px.")] = 1920,
    height: Annotated[int, typer.Option(help="Frame height in px.")] = 1080,
    drawings: Annotated[int, typer.Option(help="Drawings on layer A (held on 2s).")] = 12,
    line_width: Annotated[int, typer.Option(help="Line width in px.")] = 3,
    shadow_layer: Annotated[bool, typer.Option("--shadow-layer/--no-shadow-layer", help="Shadows on their own layer.")] = True,
    cut_id: Annotated[Optional[str], typer.Option(help="Cut id; default taken from the folder name.")] = None,
    preset: Annotated[Optional[list[str]], typer.Option("--preset", help="Difficulty preset, repeatable: hard, hair_strands, finger_slits, thin_lines, thick_lines, line_mix, close_colors, mixed_holds, overlap_abc.")] = None,
) -> None:
    """Generate a clean synthetic cut with an empty truth.json."""
    try:
        params = GenerateParams(
            seed=seed, width=width, height=height, drawings=drawings, line_width=line_width,
            shadow_layer=shadow_layer, cut_id=cut_id or default_cut_id(out), presets=preset or [],
        )
        generate_cut(out, params)
    except (FileExistsError, ValueError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Generated clean cut at {out} (seed {seed})")


@app.command()
def inject(
    src: Annotated[Path, typer.Argument(help="Clean cut folder (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Output folder for the broken copy (must be empty or new).")],
    errors: Annotated[int, typer.Option(help="Number of errors to inject.")] = 20,
    seed: Annotated[int, typer.Option(help="Random seed.")] = 7,
    max_per_drawing: Annotated[int, typer.Option("--max-per-drawing", help="Most errors one drawing may hold (3 for the synthetic cuts).")] = 3,
    skip: Annotated[Optional[list[str]], typer.Option("--skip", help="Error code to leave out, repeatable (FLICKER, REGISTRATION and FRAME_ORDER need several drawings).")] = None,
    dust_on_paint: Annotated[bool, typer.Option("--dust-on-paint", help="DUST on the line layer over painted areas, for cuts painted edge to edge.")] = False,
) -> None:
    """Copy a clean cut and break it in known ways, writing truth.json."""
    try:
        truth = inject_errors(src, out, n_errors=errors, seed=seed, max_per_drawing=max_per_drawing, skip=skip or (), dust_on_paint=dust_on_paint)
    except (FileExistsError, InjectionError, ValueError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    by_code: dict[str, int] = {}
    for err in truth.errors:
        by_code[err.code] = by_code.get(err.code, 0) + 1
    summary = ", ".join(f"{c} {n}" for c, n in sorted(by_code.items()))
    typer.echo(f"Injected {len(truth.errors)} errors into {out} (seed {seed}): {summary}")


@app.command("make-evalset")
def make_evalset(
    out: Annotated[Path, typer.Option("--out", help="Output folder (must be empty or new).")],
    seeds: Annotated[int, typer.Option(help="Number of clean cuts, with seeds first-seed upward.")] = 10,
    errors: Annotated[int, typer.Option(help="Errors injected into each broken copy.")] = 20,
    first_seed: Annotated[int, typer.Option(help="First generation seed.")] = 1,
    width: Annotated[int, typer.Option(help="Frame width in px.")] = 1920,
    height: Annotated[int, typer.Option(help="Frame height in px.")] = 1080,
    drawings: Annotated[int, typer.Option(help="Drawings on layer A (held on 2s).")] = 12,
    presets: Annotated[Optional[str], typer.Option(help="Difficulty presets dealt to the seeds in turn: 'rotate' (every preset, plain first) or a comma list such as plain,hard. Default: plain art only.")] = None,
) -> None:
    """Write clean cuts and broken versions (cut_NNN, cut_NNN_broken) with truth.json for eval."""
    try:
        chosen = None if presets is None else (list(DEFAULT_ROTATION) if presets == "rotate" else [x.strip() for x in presets.split(",") if x.strip()])
        pairs = build_evalset(
            out, seeds=seeds, errors=errors, width=width, height=height, drawings=drawings,
            first_seed=first_seed, presets=chosen, progress=typer.echo,
        )
    except (FileExistsError, InjectionError, ValueError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Wrote {len(pairs)} clean cuts and {len(pairs)} broken cuts to {out}")


@app.command("check")
def check_cmd(
    cut: Annotated[Path, typer.Argument(help="Cut folder to check (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Report file to write; report.json goes next to it.")] = Path("report.html"),
    false_alarm_filter: Annotated[Optional[Path], typer.Option("--false-alarm-filter", help="OFF by default. A trained filter model (SPEC 18): a shown flag that looks like a false alarm moves to the low-confidence list.")] = None,
) -> None:
    """Run every check on a cut and write the HTML and JSON report."""
    _licence_gate()
    try:
        loaded = load_cut(cut)
    except CutFormatError as e:
        _log_error("check", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    report = run_all(loaded)
    if false_alarm_filter is not None:
        from animecheck import falsealarm

        try:
            model = falsealarm.Model.load(false_alarm_filter)
        except (OSError, ValueError) as e:
            typer.echo(f"{false_alarm_filter}: {e}", err=True)
            raise typer.Exit(1) from e
        cache: dict = {}
        report = report.model_copy(update={"flags": falsealarm.apply(report.flags, model, lambda f: falsealarm.crop_for_flag(loaded, f, cache))})
    html_path = write_html(out, loaded, report)
    json_path = html_path.with_suffix(".json")
    json_path.write_text(report_to_json(report), encoding="utf-8")
    shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    by_sev = {s: sum(f.severity == s for f in shown) for s in ("high", "medium", "low")}
    typer.echo(
        f"{len(shown)} problems found: {by_sev['high']} high, {by_sev['medium']} medium, {by_sev['low']} low "
        f"({len(report.flags) - len(shown)} low-confidence). {report.seconds:.1f}s"
    )
    for s in report.skipped_layers:  # nothing is silently ignored
        typer.echo(f"Not checked / 未検査レイヤー: {s.layer + ' ' if s.layer else ''}{s.name} (list entry: {s.pattern})")
    typer.echo(f"Report: {html_path}  JSON: {json_path}")


@app.command("run")
def run_cmd(
    delivery: Annotated[Path, typer.Argument(help="A studio's delivery: a folder of TGA, PNG / TIFF or PSD files, an OpenToonz .tlv (or a folder with one), a PaintBucket-Character folder, or one of our cut folders. Never modified.")],
    out: Annotated[Path, typer.Option("--out", help="New folder for the converted cut, report.html / report.json and the retake list (must not exist or be empty).")],
    palette: Annotated[Optional[Path], typer.Option("--palette", help="palette.json (the colour model; for a TLV, its .tpl palette); default is the one in the delivery folder.")] = None,
    studio_profile: Annotated[Optional[Path], typer.Option("--studio-profile", help="PSD deliveries: studio_profile.json (layer and file names); default is the one in the delivery folder.")] = None,
    timesheet: Annotated[Optional[Path], typer.Option("--timesheet", help="timesheet.csv for TGA and PNG / TIFF deliveries; default is one frame per drawing number.")] = None,
    lang: Annotated[str, typer.Option("--lang", help="Language of the retake list: ja (default), en, zh or all.")] = "ja",
    fmt: Annotated[str, typer.Option("--format", help="Retake list files: a comma list of xlsx, html, csv, pdf.")] = "xlsx,html",
    fps: Annotated[int, typer.Option(help="Frames per second for deliveries that do not say.")] = 24,
) -> None:
    """One command: detect the format of a delivery, convert it, check every frame and write the Japanese report and the retake list (リテイク表)."""
    from animecheck import pipeline

    _licence_gate()
    formats = tuple(x.strip() for x in fmt.split(",") if x.strip())
    try:
        res = pipeline.run_pipeline(delivery, out, palette=palette, studio_profile=studio_profile, timesheet=timesheet, fps=fps, lang=lang, formats=formats, say=typer.echo)
    except pipeline.RunError as e:
        _log_error("run", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for c in res.cuts:
        for n in c.notes:
            typer.echo(f"  - {n}")
        for s in c.skipped_layers:  # nothing is silently ignored
            typer.echo(f"未検査レイヤー / Not checked: {s}")
        if c.problems == 0:
            typer.echo(f"{c.name}: 合格（0件） / pass: no problems at or above the display line ({c.low_confidence} low-confidence)")
        else:
            sev = c.by_severity
            typer.echo(f"{c.name}: 要修正（{c.problems}件: 高 {sev['high']} / 中 {sev['medium']} / 低 {sev['low']}） / {c.problems} problems ({c.low_confidence} low-confidence)")
        typer.echo(f"  レポート / Report: {c.report_html}")
        typer.echo(f"  リテイク表 / Retake list: {', '.join(str(p) for p in c.retake_files)}")


# ---------------------------------------------------------------------------------------------------- free check (SPEC Step 48)
def _case_error(command: str, e: Exception) -> typer.Exit:
    _log_error(command, e)
    typer.echo(str(e), err=True)
    return typer.Exit(1)


def _open_review(case_dir: Path, port: int | None, open_browser: bool) -> None:
    """The app's own review screen on this case: a cel cut in the web UI, footage in the video player. Their 正しい / 誤検出 buttons save next to the cut or the report. Blocks until Ctrl+C."""
    from animecheck import case as cases

    c = cases.load_case(case_dir)
    if c.kind == "cel":
        cut = cases.cut_folder(case_dir, c)
        serve_cmd(port=port or 8765, start=cut.parent, open_browser=open_browser, demo=False, notes=False, demo_cut=cut)
    else:
        serve_video_cmd(video=case_dir / c.review, report=case_dir / "run", credit="", port=port or 8766, open_browser=open_browser)


def _review_summary(case_dir: Path) -> None:
    from animecheck import case as cases

    its = cases.items(case_dir)
    ok, bad, open_ = cases.totals(its)
    typer.echo(f"確認 / Review: 正しい {ok} · 誤検出 {bad} · 未確認 {open_}")
    if open_:
        typer.echo("  未確認が残っています。もう一度 / Not all reviewed: animecheck review " + str(case_dir))
    else:
        typer.echo("  次は / Next: animecheck export-case " + str(case_dir))


@app.command("intake")
def intake_cmd(
    delivery: Annotated[Path, typer.Argument(help="What the studio sent for the free check: one cut (a cut folder, TGA, PNG / TIFF, PSD, TLV) or one finished clip (mp4, mov). Copied into the case; the original is not touched.")],
    studio: Annotated[str, typer.Option("--studio", help="The studio's name (kept only in case.json, which the purge deletes).")],
    root: Annotated[Optional[Path], typer.Option("--root", help="Where cases are kept (default ~/Desktop/passato-data/cases, or $PASSATO_CASES).")] = None,
    review: Annotated[bool, typer.Option("--review/--no-review", help="Open the review screen when the check is done (default on).")] = True,
    port: Annotated[Optional[int], typer.Option(help="Port of the review screen on 127.0.0.1.")] = None,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the review screen in your browser.")] = True,
) -> None:
    """Free check, step 1: make a case folder, run the check, and open the review screen so a person marks the false alarms before anything is sent. Nothing is sent by this command."""
    from animecheck import case as cases

    _licence_gate()
    try:
        case_dir, c = cases.intake(delivery, studio, root, say=typer.echo)
    except (cases.CaseError, ValueError) as e:
        raise _case_error("intake", e) from e
    typer.echo(f"ケース / Case: {case_dir}")
    warn = cases.sync_warning(case_dir.parent)
    if warn:
        typer.echo(warn)
    typer.echo(f"  {c.studio} · {c.kind} · {c.shown} 件（表示基準以上の指摘） / {c.shown} flag(s) at or above the display line (a draft: nothing is reviewed or sent yet)")
    typer.echo(cases.reminder(c, case_dir))
    typer.echo("次の手順 / Next:  1) review  2) export-case  3) purge")
    if review:
        typer.echo("確認画面を開きます。正しい / 誤検出 を付け終えたら Ctrl+C で閉じてください / Opening the review screen: mark every flag, then press Ctrl+C.")
        try:
            _open_review(case_dir, port, open_browser)
        except KeyboardInterrupt:
            pass
        _review_summary(case_dir)


@app.command("review")
def review_cmd(
    case: Annotated[str, typer.Argument(help="The case folder, or its id (20261116-01).")],
    root: Annotated[Optional[Path], typer.Option("--root", help="Cases root, when CASE is an id.")] = None,
    port: Annotated[Optional[int], typer.Option(help="Port on 127.0.0.1.")] = None,
    open_browser: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Free check: open (again) the review screen of a case. Mark each flag 正しい or 誤検出, then Ctrl+C."""
    from animecheck import case as cases

    _licence_gate()
    try:
        case_dir = cases.resolve(case, root)
        cases.load_case(case_dir)
        _open_review(case_dir, port, open_browser)
    except KeyboardInterrupt:
        pass
    except (cases.CaseError, ValueError) as e:
        raise _case_error("review", e) from e
    _review_summary(case_dir)


@app.command("export-case")
def export_case_cmd(
    case: Annotated[str, typer.Argument(help="The case folder, or its id.")],
    root: Annotated[Optional[Path], typer.Option("--root", help="Cases root, when CASE is an id.")] = None,
    lang: Annotated[str, typer.Option("--lang", help="ja (default), en, zh or all.")] = "ja",
    fmt: Annotated[str, typer.Option("--format", help="Retake list files: a comma list of xlsx, html, csv, pdf.")] = "xlsx,html",
    skip_unreviewed: Annotated[bool, typer.Option("--skip-unreviewed", help="Send only what is confirmed even if some flags were never reviewed (they are left out).")] = False,
) -> None:
    """Free check, step 2: write send/ with only the flags a person confirmed: the Japanese report and the retake list, ready to send."""
    from animecheck import case as cases

    _licence_gate()
    try:
        case_dir = cases.resolve(case, root)
        res = cases.export_confirmed(case_dir, lang, tuple(x.strip() for x in fmt.split(",") if x.strip()), skip_unreviewed)
    except (cases.CaseError, ValueError) as e:
        raise _case_error("export-case", e) from e
    typer.echo(f"送付用 / Ready to send: {res.send}")
    typer.echo(f"  確認済み {res.confirmed} 件を書き出しました（誤検出 {res.false_alarms} 件、未確認 {res.unreviewed} 件は含めていません） / {res.confirmed} confirmed flag(s) exported; {res.false_alarms} false alarm(s) and {res.unreviewed} unreviewed left out")
    for f in res.files:
        typer.echo(f"  {f.name}")
    for w in res.warnings:
        typer.echo(f"  ! {w}")
    typer.echo("送付したら / After sending:  animecheck purge " + str(case_dir))


@app.command("purge")
def purge_cmd(
    case: Annotated[str, typer.Argument(help="The case folder, or its id.")],
    root: Annotated[Optional[Path], typer.Option("--root", help="Cases root, when CASE is an id.")] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Purge even though the case was never exported.")] = False,
) -> None:
    """Free check, step 3: delete the studio's footage and everything made from it. Only an anonymous counts.json (true and false alarms per check) stays. This cannot be undone."""
    from animecheck import case as cases

    _licence_gate()
    try:
        case_dir = cases.resolve(case, root)
        c = cases.load_case(case_dir)
        inv = cases.inventory(case_dir)
        if c.status != "exported" and not force:
            cases.purge(case_dir, force=False)  # raises the "not exported yet" refusal
        typer.echo(f"消去する / Will delete: {inv.files} ファイル / files, {inv.bytes / 1048576:.1f} MB in {case_dir}（残るのは counts.json だけ / only counts.json stays）")
        if not yes and not typer.confirm("消去します。元に戻せません。よろしいですか？ / This cannot be undone. Delete?", default=False):
            typer.echo("中止しました / Cancelled. Nothing was deleted.")
            raise typer.Exit(1)
        done = cases.purge(case_dir, force=force)
    except (cases.CaseError, ValueError) as e:
        raise _case_error("purge", e) from e
    typer.echo(f"消去しました / Purged: {done.files} ファイル / files. 受け取った元のファイル（ダウンロード・メール添付）も削除してください / Delete the original download or attachment yourself.")


@app.command("cases")
def cases_cmd(root: Annotated[Optional[Path], typer.Option("--root", help="Cases root.")] = None) -> None:
    """List the free-check cases: status and the date each must be purged by (overdue ones are marked)."""
    from animecheck import case as cases

    rows = cases.list_cases(root)
    if not rows:
        typer.echo("ケースはありません / No cases.")
        return
    for r in rows:
        late = "  ⚠ 期限超過 / OVERDUE: animecheck purge " + r.id if r.overdue and r.status != "purged" else ""
        typer.echo(f"{r.id}  {r.studio}  {r.status:<8} 受付 {r.created}  期限 {r.purge_by or '-'}  {r.detail}{late}")


@app.command("check-video")
def check_video_cmd(
    video: Annotated[Path, typer.Argument(help="Finished footage, .mp4 or .mov (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Folder for video_report.json and the crops (created).")],
    no_crops: Annotated[bool, typer.Option("--no-crops", help="Skip the side-by-side frame crops.")] = False,
    profile: Annotated[Optional[Path], typer.Option("--profile", help="studio_profile.json with video.ignore_boxes (logos, subtitles, credits to leave out) and, to check the file against the studio's spec, video.width, video.height and video.fps.")] = None,
) -> None:
    """Check finished footage: colour pops, dropped elements, jitter, duplicated or skipped frames, blank frames (SPEC 15)."""
    _licence_gate()
    from animecheck.video.clip import VideoError
    from animecheck.video.runner import check_video

    try:
        report = check_video(video, out, crops=not no_crops, profile=profile)
    except (VideoError, ValueError) as e:
        _log_error("check-video", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    info = report.info
    typer.echo(f"{info.name}: {info.width}x{info.height} {info.fps:g} fps, {info.frame_count} frames, {len(report.shots)} shot(s)")
    for s in report.shots:
        typer.echo(f"  shot {s.index + 1}: {s.start_tc} - {s.end_tc} (frames {s.start}-{s.end})")
    shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    typer.echo(f"{len(shown)} problems found ({len(report.flags) - len(shown)} low-confidence). {report.seconds:.1f}s")
    for f in report.flags:
        ja = config.VIDEO_CODE_LABELS["ja"][f.code]
        typer.echo(f"  {f.time} #{f.frame} {f.code} {ja} {f.confidence:.2f}{'' if f.confidence >= config.REPORT_MIN_CONFIDENCE else ' (low)'}: {f.message_en}")
    typer.echo(f"Report: {out / 'video_report.json'}")


@app.command("make-clips")
def make_clips_cmd(
    out: Annotated[Path, typer.Option("--out", help="Folder for the clips (created).")],
    count: Annotated[int, typer.Option("--count", help="How many clips.")] = 3,
    seed: Annotated[int, typer.Option("--seed", help="First seed; clip i uses seed + i.")] = 1,
    seconds: Annotated[float, typer.Option("--seconds", help="Seconds per shot (three shots per clip).")] = 6.0,
) -> None:
    """Make clean synthetic test clips from the production cel generator (SPEC 15.6). Nothing is downloaded."""
    from animecheck.video.clips import make_clip

    for i in range(count):
        path = make_clip(out / f"clean_{seed + i:03d}.mp4", seed=seed + i, seconds_per_shot=seconds)
        typer.echo(f"wrote {path}")


@app.command("inject-video")
def inject_video_cmd(
    clip: Annotated[Path, typer.Argument(help="Clean clip (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Damaged clip to write; the answer key goes next to it as <name>.truth.json.")],
    errors: Annotated[int, typer.Option("--errors", help="How many errors to plant.")] = 20,
    seed: Annotated[int, typer.Option("--seed")] = 7,
) -> None:
    """Plant known video errors in a clean clip, with an answer key (SPEC 15.9)."""
    from animecheck.video.clip import VideoError
    from animecheck.video.inject import VideoInjectionError, inject_video

    try:
        truth = inject_video(clip, out, errors=errors, seed=seed)
    except (VideoError, VideoInjectionError, FileExistsError) as e:
        _log_error("inject-video", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"wrote {out} with {len(truth.errors)} errors; answers in {out.with_name(out.name + '.truth.json')}")


@app.command("eval-video")
def eval_video_cmd(
    clips: Annotated[list[Path], typer.Argument(help="Clean clips. Each is checked as it is (the clean test), then damaged and checked again.")],
    work: Annotated[Path, typer.Option("--work", help="Folder for the damaged clips and reports (created).")],
    errors: Annotated[int, typer.Option("--errors", help="Errors per clip.")] = 20,
    seed: Annotated[int, typer.Option("--seed")] = 7,
) -> None:
    """The clean test and the injected eval on video: flags on clean footage, then recall and precision per code (SPEC 15.8)."""
    from animecheck.video.eval import format_table, merge, score
    from animecheck.video.inject import inject_video
    from animecheck.video.runner import check_video

    work.mkdir(parents=True, exist_ok=True)
    parts, clean_shown, clean_low = [], 0, 0
    for path in clips:
        clean = check_video(path, work / f"{path.stem}_clean", crops=False)
        shown = [f for f in clean.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        clean_shown, clean_low = clean_shown + len(shown), clean_low + len(clean.flags) - len(shown)
        for f in shown:
            typer.echo(f"  clean-footage false alarm: {path.name} {f.time} #{f.frame} {f.code} {f.confidence:.2f}")
        damaged = work / f"{path.stem}_injected.mp4"
        if damaged.exists():
            damaged.unlink()
        truth = inject_video(path, damaged, errors=errors, seed=seed)
        rep = check_video(damaged, work / f"{path.stem}_injected", crops=False)
        parts.append(score(truth, rep.flags))
    typer.echo(f"clean footage: {len(clips)} clip(s), flags at or above {config.REPORT_MIN_CONFIDENCE}: {clean_shown}, below: {clean_low}")
    typer.echo(format_table(merge(parts)))


@app.command("tvbd")
def tvbd_cmd(
    tv: Annotated[Path, typer.Argument(help="The TV (broadcast) version, or a folder holding name_tv.mp4 / name_bd.mp4 pairs.")],
    bd: Annotated[Path | None, typer.Argument(help="The BD (corrected) version of the same footage. Not needed when the first argument is a folder.")] = None,
    out: Annotated[Path, typer.Option("--out", help="Folder for the report (created).")] = Path("tvbd_out"),
) -> None:
    """TV-vs-BD harness: the differences between two versions are the fixes somebody made; score what Passato shows on the TV version against them (SPEC 15.10)."""
    from animecheck.video import tvbd

    if tv.is_dir():
        pairs = tvbd.find_pairs(tv)
        if not pairs:
            typer.echo(f"no name_tv.mp4 / name_bd.mp4 pairs in {tv}")
            raise typer.Exit(1)
    elif bd is not None:
        pairs = [(tv, bd)]
    else:
        typer.echo("give the BD version too, or a folder of pairs")
        raise typer.Exit(1)
    for a, b in pairs:
        typer.echo(tvbd.format_result(tvbd.run_pair(a, b, out / a.stem)))


@app.command("import-timesheet")
def import_timesheet_cmd(
    src: Annotated[Path, typer.Argument(help="A timesheet: .csv, .tsv, .xlsx, or the text .xdts / .tdts (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Where to write timesheet.csv (a file, or a cut folder).")],
    sheet: Annotated[str | None, typer.Option("--sheet", help="Worksheet name of an .xlsx (default: the first).")] = None,
    blank: Annotated[str | None, typer.Option("--blank", help="What a blank cell means: empty or hold (default: decided from the sheet).")] = None,
) -> None:
    """Read a timesheet from CSV, Excel, TDTS or XDTS (flexible columns) and write our timesheet.csv; the mapping and every decision are printed (SPEC Step 39)."""
    from animecheck.io.adapters.colour_sheet import SheetError
    from animecheck.io.adapters.timesheet_import import import_timesheet
    from animecheck.io.adapters.xdts import timesheet_csv

    if blank not in (None, "empty", "hold"):
        typer.echo("--blank is empty or hold")
        raise typer.Exit(2)
    try:
        r = import_timesheet(src, sheet=sheet, blank=blank)
    except SheetError as e:
        typer.echo(str(e))
        raise typer.Exit(1) from e
    dest = out / "timesheet.csv" if out.is_dir() else out
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(timesheet_csv(r.sheet), encoding="utf-8")
    cols = ", ".join(f"{k}=列{v + 1}" for k, v in r.layer_cols.items()) or "(xdts)"
    typer.echo(f"{len(r.sheet.frames)} frames, layers {', '.join(r.sheet.layers)} ({cols}) -> {dest}")
    for w in r.warnings:
        typer.echo(f"  note: {w}")


@app.command("batch")
def batch_cmd(
    episode: Annotated[Path, typer.Argument(help="Folder whose sub-folders are cut folders (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Reports folder: one report per cut plus index.html.")],
    jobs: Annotated[int, typer.Option(help="Cuts checked in parallel at most; 0 uses every core, 1 runs them one by one.")] = 0,
    memory_gb: Annotated[float, typer.Option("--memory-gb", help="Memory the run may plan to use; fewer cuts run at once when they are big. 0 means 60% of this machine's RAM.")] = 0.0,
) -> None:
    """Check every cut in an episode folder; write a report per cut and a summary page, worst cut first."""
    _licence_gate()
    from animecheck.batch import run_batch

    if not episode.is_dir():
        typer.echo(f"not a folder: {episode}", err=True)
        raise typer.Exit(1)
    start = time.perf_counter()
    rows = run_batch(episode, out, jobs=jobs, memory_mb=memory_gb * 1024, progress=lambda r: typer.echo(f"  {r.cut}: " + (f"FAILED {r.error}" if r.error else f"{r.high} high, {r.medium} medium, {r.low} low")))
    failed = sum(r.error is not None for r in rows)
    typer.echo(f"{len(rows)} cuts, {failed} failed, {time.perf_counter() - start:.1f}s. Summary: {out / 'index.html'}")


@app.command("feedback-summary")
def feedback_summary_cmd(
    folder: Annotated[Path, typer.Argument(help="A cut folder, or the folder holding feedback.json (an episode folder).")],
) -> None:
    """Print, per check, how many flags inspectors accepted and rejected, and the resulting precision."""
    from animecheck import feedback as fb

    if not folder.is_dir():
        typer.echo(f"not a folder: {folder}", err=True)
        raise typer.Exit(1)
    is_cut = (folder / "cut.json").is_file()
    path = fb.feedback_path(folder) if is_cut else folder / fb.FILE_NAME
    if not path.is_file():
        typer.echo(f"no {fb.FILE_NAME} at {path}: nothing has been marked yet", err=True)
        raise typer.Exit(1)
    try:
        data = fb.load(path)
    except (ValueError, OSError) as e:
        typer.echo(f"cannot read {path}: {e}", err=True)
        raise typer.Exit(1) from e
    typer.echo(fb.format_summary(fb.summarize(data, folder.resolve().name if is_cut else None)))


def _flags_for(folder: Path, use_masks: bool = True) -> list[Flag]:
    return run_all(load_cut(folder, use_masks=use_masks)).flags


def _all_flags(folders: list[Path], jobs: int, use_masks: bool = True) -> dict[Path, list[Flag]]:
    """Run every check on each cut. The cuts are independent, so they run in parallel (SPEC 11)."""
    workers = max(1, min(jobs or os.cpu_count() or 1, len(folders)))
    if workers == 1:
        return {f: _flags_for(f, use_masks) for f in folders}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return dict(zip(folders, pool.map(_flags_for, folders, [use_masks] * len(folders))))


@app.command("eval")
def eval_cmd(
    dir: Annotated[Path, typer.Option("--dir", help="Folder holding *_broken cuts with truth.json (and clean siblings).")],
    jobs: Annotated[int, typer.Option(help="Cuts checked in parallel; 0 uses every core, 1 runs them one by one.")] = 0,
    details: Annotated[bool, typer.Option("--details", help="Also list every false alarm and every flag on a clean cut.")] = False,
    no_masks: Annotated[bool, typer.Option("--no-masks", help="Ignore transparent-region masks: the heuristics alone.")] = False,
) -> None:
    """Check every *_broken cut, score against truth.json, and print precision and recall."""
    broken = sorted(dir.glob("*_broken"))
    if not broken:
        typer.echo(f"no *_broken folders under {dir}", err=True)
        raise typer.Exit(1)
    clean = [p for p in sorted(dir.glob("cut_*")) if p.is_dir() and not p.name.endswith("_broken")]
    flags = _all_flags(broken + clean, jobs, use_masks=not no_masks)
    typer.echo(format_table(score_folders(dir, lambda folder: flags[folder])))
    if details:
        _print_false_alarms(dir, broken, clean, flags)
    if clean:
        noisy = {p.name: n for p in clean if (n := sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in flags[p]))}
        total = sum(noisy.values())
        typer.echo(f"\nClean cuts: {total} flags across {len(clean)} cuts" + (f" {noisy}" if noisy else " (required: 0)"))
        low = sum(1 for p in clean for f in flags[p] if f.confidence < config.REPORT_MIN_CONFIDENCE)
        typer.echo(f"Low-confidence flags on clean cuts (below {config.REPORT_MIN_CONFIDENCE}, not shown in reports): {low}")


def _print_false_alarms(dir: Path, broken: list[Path], clean: list[Path], flags: dict[Path, list[Flag]]) -> None:
    from animecheck.eval.score import false_alarm_flags, load_truth

    index_file = dir / "presets.json"
    presets = json.loads(index_file.read_text(encoding="utf-8")) if index_file.is_file() else {}
    typer.echo("\nFalse alarms (flags that hit no injected error) and flags on clean cuts:")
    shown = 0
    for folder in broken + clean:
        base = folder.name.removesuffix("_broken")
        truth = load_truth(folder / "truth.json") if (folder / "truth.json").is_file() else None
        bad = false_alarm_flags(truth, flags[folder]) if truth else [f for f in flags[folder] if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        for f in bad:
            shown += 1
            typer.echo(f"  {folder.name} [{presets.get(base, '?')}] {f.code} {f.layer}_{f.drawing} box={f.bbox} conf={f.confidence:.2f}: {f.found}")
    if not shown:
        typer.echo("  none")


@app.command("from-frame")
def from_frame_cmd(
    out: Annotated[Path, typer.Option("--out", help="New cut folder; with --frames, the folder that gets one cut_<name> per image.")],
    image: Annotated[Optional[Path], typer.Argument(help="A screenshot to turn into a one-drawing cut (never modified).")] = None,
    frames: Annotated[Optional[Path], typer.Option("--frames", help="Convert every image in this folder instead of one image.")] = None,
    colors: Annotated[int, typer.Option(help="Colour clusters before near-identical ones are merged.")] = 12,
) -> None:
    """Turn a real anime screenshot into an approximate cel cut (a test-data adapter: lines, flat paint, palette, timesheet)."""
    from animecheck.io.adapters import frame_image as fi

    if (image is None) == (frames is None):
        typer.echo("give either one image or --frames <folder>", err=True)
        raise typer.Exit(2)
    try:
        params = fi.FrameParams(colors=colors)
        if frames is None:
            assert image is not None
            fi.frame_to_cut(image, out, params)
            typer.echo(f"Wrote {out} from {image.name}")
            return
        if not frames.is_dir():
            typer.echo(f"not a folder: {frames}", err=True)
            raise typer.Exit(1)
        made, failed = fi.frames_to_cuts(frames, out, params, progress=lambda name, err: typer.echo(f"  {name}: " + (f"FAILED {err}" if err else "ok")))
    except (ValueError, FileExistsError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"{len(made)} cuts written to {out}, {len(failed)} failed")
    if not made:
        raise typer.Exit(1)


@app.command("from-tga")
def from_tga_cmd(
    src: Annotated[Path, typer.Argument(help="Folder of numbered TGAs (A0001.tga, A_0001.tga, A-001.tga, or A/0001.tga). Never modified.")],
    out: Annotated[Path, typer.Option("--out", help="New cut folder (must not exist or be empty).")],
    palette: Annotated[Optional[Path], typer.Option("--palette", help="palette.json; default is palette.json in the source folder.")] = None,
    timesheet: Annotated[Optional[Path], typer.Option("--timesheet", help="timesheet.csv; default is one frame per drawing number.")] = None,
    kind: Annotated[str, typer.Option("--kind", help="Plane for files not in a line/paint/shadow/highlight folder.")] = "paint",
    fps: Annotated[int, typer.Option(help="Frames per second.")] = 24,
) -> None:
    """Convert a folder of numbered TGA files (8-bit RGB/RGBA, RLE or not, any origin) into a v0 cut folder."""
    from animecheck.io.adapters import tga

    try:
        res = tga.convert_tga_folder(src, out, palette=palette, timesheet=timesheet, default_kind=kind, fps=fps)
    except tga.TgaError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for n in res.notes:
        typer.echo(f"  - {n}")
    typer.echo(f"Wrote {res.out}: {res.drawings} drawings, layers {','.join(res.layers)}, {res.frames} frames, {res.size[0]}x{res.size[1]}")


@app.command("from-images")
def from_images_cmd(
    src: Annotated[Path, typer.Argument(help="Folder of numbered PNG or TIFF files (A0001.png, A_0001.tif, A-001.png, or A/0001.png). Never modified.")],
    out: Annotated[Path, typer.Option("--out", help="New cut folder (must not exist or be empty).")],
    palette: Annotated[Optional[Path], typer.Option("--palette", help="palette.json; default is palette.json in the source folder.")] = None,
    timesheet: Annotated[Optional[Path], typer.Option("--timesheet", help="timesheet.csv; default is one frame per drawing number.")] = None,
    kind: Annotated[str, typer.Option("--kind", help="Plane for files not in a line/paint/shadow/highlight folder.")] = "paint",
    fps: Annotated[int, typer.Option(help="Frames per second.")] = 24,
) -> None:
    """Convert a folder of numbered PNG or TIFF files (8 or 16 bits, RGB or RGBA) into a v0 cut folder."""
    from animecheck.io.adapters import image_seq

    try:
        res = image_seq.convert_image_folder(src, out, palette=palette, timesheet=timesheet, default_kind=kind, fps=fps)
    except image_seq.TgaError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for n in res.notes:
        typer.echo(f"  - {n}")
    typer.echo(f"Wrote {res.out}: {res.drawings} drawings, layers {','.join(res.layers)}, {res.frames} frames, {res.size[0]}x{res.size[1]}")


@app.command("from-tlv")
def from_tlv_cmd(
    src: Annotated[Path, typer.Argument(help="An OpenToonz level (.tlv). Its palette (.tpl) is read from the same place. Never modified.")],
    out: Annotated[Path, typer.Option("--out", help="New cut folder (must not exist or be empty).")],
    palette: Annotated[Optional[Path], typer.Option("--palette", help="The .tpl palette; default is the .tpl next to the TLV.")] = None,
    layer: Annotated[str, typer.Option("--layer", help="Cel letter of the level.")] = "A",
    fps: Annotated[int, typer.Option(help="Frames per second.")] = 24,
) -> None:
    """Convert an OpenToonz TLV (ink and paint style ids) and its TPL palette into a v0 cut folder, with the palette's real style names."""
    from animecheck.io.adapters import tlv

    try:
        res = tlv.convert_tlv(src, out, palette=palette, layer=layer, fps=fps)
    except tlv.TlvError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for n in res.notes:
        typer.echo(f"  - {n}")
    typer.echo(f"Wrote {res.out}: {res.drawings} drawings, layer {res.layers[0]}, {res.size[0]}x{res.size[1]}, colour model: {', '.join(res.parts) or 'none'}")


@app.command("from-pbc")
def from_pbc_cmd(
    character: Annotated[Path, typer.Argument(help="One PaintBucket-Character folder (gt/, line/, colorbook.yml). Never modified.")],
    out: Annotated[Path, typer.Option("--out", help="Folder that gets one cut per clip.")],
    frames: Annotated[int, typer.Option("--frames", help="Consecutive frames per cut.")] = 8,
    max_cuts: Annotated[Optional[int], typer.Option("--max-cuts", help="At most this many clips from the character.")] = None,
) -> None:
    """Convert a PaintBucket-Character folder (test data, non-commercial) into v0 cuts, one per clip of frames."""
    from animecheck.io.adapters import pbc

    try:
        res = pbc.convert_character(character, out, frames_per_cut=frames, max_cuts=max_cuts)
    except (pbc.PbcError, FileExistsError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Wrote {len(res.cuts)} cuts ({res.frames} frames, {res.size[0]}x{res.size[1]}) to {out}")


@app.command("fix")
def fix_cmd(
    cut: Annotated[Path, typer.Argument(help="Cut folder to fix (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="New folder for the fixed copy and fixes.json.")],
) -> None:
    """Apply the two safe fixes (dust removal, fill missed paint) to a copy of the cut."""
    try:
        log = fix_cut(cut, out)
    except (CutFormatError, ValueError) as e:
        _log_error("fix", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"{len(log.fixes)} fixes applied, {len(log.unfixed)} left as flags for a person. Wrote {out} (see fixes.json)")


@app.command("demo-assets")
def demo_assets_cmd(
    source: Annotated[Path, typer.Argument(help="Any clip (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Folder for segment.mp4, planted.mp4, fixed.mp4 and assets.json (created).")],
    seconds: Annotated[int, typer.Option("--seconds", help="Use the busiest stretch of this many seconds (the whole clip when it is shorter).")] = 60,
    count: Annotated[int, typer.Option("--count", help="Obvious mistakes to plant (each placement is checked to be caught).")] = 8,
    seed: Annotated[int, typer.Option("--seed")] = 7,
    kinds: Annotated[Optional[str], typer.Option("--kinds", help="Comma list of kinds to plant, in order: color_patch, missing_element, jitter, dup, blank (overrides --count).")] = None,
    bold: Annotated[bool, typer.Option("--bold/--no-bold", help="Larger, brighter mistakes (colour patch, missing element, jump of 4-8 px at 320 px wide), no black frame: for presentations.")] = False,
) -> None:
    """Footage for the scripted product demo: the busiest stretch, a copy with obvious planted mistakes, and the fixed version (same stretch, no mistakes)."""
    import json as _json

    from animecheck.segment import busiest as find_busiest, write_segment
    from animecheck.video.clip import Clip, VideoError
    from animecheck.video.demo_plant import inject_demo, write_copy
    from animecheck.video.inject import VideoInjectionError

    out.mkdir(parents=True, exist_ok=True)
    try:
        with Clip(source) as c:
            total_seconds = c.info.frame_count / c.info.fps
        seg = out / "segment.mp4"
        seg.unlink(missing_ok=True)
        meta: dict = {"source": source.name}
        if total_seconds > seconds + 1:
            w = find_busiest(source, seconds).best
            write_segment(source, w.start_frame, w.end_frame, seg)
            meta.update(start_tc=w.start_tc, end_tc=w.end_tc, start_frame=w.start_frame, end_frame=w.end_frame, detail=w.detail, motion=w.motion)
            typer.echo(f"busiest {seconds} s: {w.start_tc} - {w.end_tc}")
        else:
            import shutil as _sh

            _sh.copyfile(source, seg)
        for name in ("planted.mp4", "fixed.mp4", "planted.mp4.truth.json"):
            (out / name).unlink(missing_ok=True)
        truth = inject_demo(seg, out / "planted.mp4", count=count, seed=seed, bold=bold, kinds_list=[k.strip() for k in kinds.split(',')] if kinds else None)
        write_copy(seg, out / "fixed.mp4")
    except (VideoError, VideoInjectionError, FileExistsError, ValueError) as e:
        _log_error("demo-assets", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    meta["planted"] = [{"code": e.code, "frames": e.frames, "bbox": e.bbox, "note": e.note} for e in truth.errors]
    (out / "assets.json").write_text(_json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(f"{len(truth.errors)} mistakes planted; wrote {out / 'planted.mp4'} and {out / 'fixed.mp4'}")


@app.command("licence-info")
def licence_info_cmd(
    file: Annotated[Optional[Path], typer.Option("--file", help="A licence file (default: the app's own folder, or ANIMECHECK_LICENCE).")] = None,
) -> None:
    """Show whether the licence is valid (Japanese, English, Chinese). Exit code 0 when it is usable, 1 when not."""
    from animecheck import licence

    st = licence.check(file)
    typer.echo(licence.message_all(st))
    raise typer.Exit(0 if st.usable or (st.state == "missing" and not licence.required()) else 1)


@app.command("episode")
def episode_cmd(
    path: Annotated[Optional[Path], typer.Argument(help="An episode folder (cut folders inside) or a clip; omit it to choose on the page.")] = None,
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8772,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = True,
) -> None:
    """The episode dashboard in the browser: every cut (or shot) with its 合格 / 要修正 counts, sortable, with a progress bar and the time left. Nothing is modified."""
    _licence_gate()
    import threading
    import webbrowser

    import uvicorn

    from animecheck.episode import EpisodeError, EpisodeManager
    from animecheck.web.app import create_app

    mgr = EpisodeManager()
    query = ""
    if path is not None:
        try:
            query = "?job=" + mgr.start(path).id
        except EpisodeError as e:
            typer.echo(str(e), err=True)
            raise typer.Exit(1) from e
    url = f"http://127.0.0.1:{port}/episode{query}"
    typer.echo(f"Passato episode dashboard on {url} (this computer only). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        uvicorn.Server(uvicorn.Config(create_app(episodes=mgr), host="127.0.0.1", port=port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass
    finally:
        mgr.close()


@app.command("compare")
def compare_cmd(
    a: Annotated[Path, typer.Argument(help="Version A: a cut folder or a video file (only read).")],
    b: Annotated[Path, typer.Argument(help="Version B: the same kind of thing (only read).")],
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8773,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = True,
    list_only: Annotated[bool, typer.Option("--list", help="Print the frames that differ and stop (no page).")] = False,
) -> None:
    """Two versions of a cut or shot side by side, overlaid, blinking, with the differences boxed (Step 40). Nothing is modified."""
    _licence_gate()
    from animecheck.compare import CompareError, Version, compare

    try:
        va, vb = Version(a), Version(b)
        if list_only:
            res = compare(va, vb)
            typer.echo(f"{res.a} vs {res.b}: {len(res.changes)} of {len(res.frames)} frames differ")
            for c in res.changes:
                typer.echo(f"  frame {c.frame}: " + (f"only in {c.only_in.upper()}" if c.only_in else f"{c.share * 100:.1f}% of the picture, {len(c.boxes)} place(s)"))
            return
    except CompareError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    import threading
    import urllib.parse
    import webbrowser

    import uvicorn

    from animecheck.web.app import create_app

    url = f"http://127.0.0.1:{port}/compare#a={urllib.parse.quote(str(a.resolve()))}&b={urllib.parse.quote(str(b.resolve()))}"
    typer.echo(f"Passato version compare on {url} (this computer only). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass


@app.command("import-colour-sheet")
def import_colour_sheet_cmd(
    sheet: Annotated[Path, typer.Argument(help="The 色指定表: a CSV or an .xlsx file (only read).")],
    out: Annotated[Path, typer.Option("--out", help="palette.json to write.")] = Path("palette.json"),
    sheet_name: Annotated[Optional[str], typer.Option("--sheet", help="Which sheet of an .xlsx (default: the first).")] = None,
    character: Annotated[Optional[str], typer.Option(help="Character name (default: the sheet's, else the file name).")] = None,
    line_color: Annotated[Optional[str], typer.Option(help="Line colour as r,g,b or #RRGGBB (default: the sheet's line row, else 20,15,15).")] = None,
    tolerance: Annotated[float, typer.Option(help="Colour tolerance (delta E) written to palette.json.")] = config.DEFAULT_TOLERANCE_DELTA_E,
    header_row: Annotated[Optional[int], typer.Option("--header-row", help="Row number (from 1) of the headings; default: found automatically.")] = None,
    columns: Annotated[Optional[str], typer.Option("--map", help="Column meanings, column numbers from 1: name=1,normal=2,shadow=3,shadow2=4,highlight=5 (roles: name, name_ja, layer, character, normal, shadow, shadow2, highlight; normal.r/.g/.b for split colours). Default: found automatically.")] = None,
    preview: Annotated[bool, typer.Option("--preview", help="Show what would be written and write nothing.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing palette.json.")] = False,
) -> None:
    """Turn a studio's colour sheet (CSV or Excel) into palette.json, saying what it could not read."""
    from animecheck.io.adapters import colour_sheet as cs

    try:
        table = cs.read_table(sheet, sheet=sheet_name)
        mapping = cs.detect(table)
        if header_row is not None:
            mapping.header_row = header_row - 1
        if columns:
            mapping.columns = {int(v) - 1: k.strip() for k, v in (item.split("=", 1) for item in columns.split(",") if "=" in item)}
        line = cs.parse_colour(line_color) if line_color else None
        if line_color and line is None:
            raise cs.SheetError(f"not a colour: {line_color!r}")
        built = cs.build(table, mapping, character, line, tolerance, str(sheet))
    except (cs.SheetError, ValueError, OSError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"sheet {table.sheet!r}: heading row {mapping.header_row + 1}; columns " + ", ".join(f"{j + 1}={r}" for j, r in sorted(mapping.columns.items())))
    for w in built.warnings:
        typer.echo("  ! " + w)
    if built.palette is None:
        typer.echo("No palette could be made from this sheet.", err=True)
        raise typer.Exit(1)
    for p in built.palette.parts:
        typer.echo(f"  {p.name:<18} {p.name_ja:<16} normal {pimg.hex_of(p.normal)}" + (f" shadow {pimg.hex_of(p.shadow)}" if p.shadow else "") + (f" shadow2 {pimg.hex_of(p.shadow2)}" if p.shadow2 else "") + (f" highlight {pimg.hex_of(p.highlight)}" if p.highlight else ""))
    if preview:
        typer.echo(f"{built.used} parts (preview only: nothing written)")
        return
    if out.exists() and not force:
        typer.echo(f"{out} already exists; use --force to overwrite it", err=True)
        raise typer.Exit(1)
    out.write_text(json.dumps(json.loads(built.palette.model_dump_json()), ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(f"Wrote {out}: {built.used} parts for {built.palette.character!r}. Check it before using it on a real cut.")


@app.command("update-install")
def update_install_cmd(
    package: Annotated[Path, typer.Argument(help="An update package (.passato-update) you were given. Checked completely before anything is installed.")],
) -> None:
    """Install a signed update package from a file (offline; thresholds and wording only, never code)."""
    from animecheck import updates

    try:
        item = updates.install(package)
    except (updates.UpdateError, OSError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for lang in updates.LANGS:
        typer.echo(updates.message(item, lang))
    typer.echo("次回の起動から有効です / It takes effect the next time the app starts / 下次启动时生效")


@app.command("update-status")
def update_status_cmd() -> None:
    """Show the installed updates and the one in force."""
    from animecheck import updates

    items = updates.installed()
    cur = updates.active_serial()
    if not items:
        for lang in updates.LANGS:
            typer.echo(updates.message(None, lang))
        return
    for i in items:
        typer.echo(("* " if i.serial == cur else "  ") + updates.message(i, "ja") + " / " + updates.message(i, "en"))


@app.command("update-rollback")
def update_rollback_cmd() -> None:
    """Go back to the update before the active one (or to the app's own settings). Nothing is deleted."""
    from animecheck import updates

    try:
        item = updates.rollback()
    except updates.UpdateError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for lang in updates.LANGS:
        typer.echo(updates.message(item, lang))


@app.command("support-bundle")
def support_bundle_cmd(
    out: Annotated[Path, typer.Option("--out", help="Where to write the zip (サポート用データ). Nothing is sent anywhere.")] = Path("passato-support.zip"),
) -> None:
    """サポート用データを書き出す: a zip of logs and settings (no images, no studio files) you can choose to send us."""
    from animecheck import support

    b = support.build(out)
    typer.echo(f"サポート用データを書き出しました / Wrote the support data: {b.path}")
    for name, size in b.files.items():
        typer.echo(f"  {name}  {size} bytes")
    typer.echo("画像やスタジオのファイルは含まれません。送るかどうかはご自身で決めてください。 / No images or studio files are inside. Whether to send it is up to you.")



@app.command("studio")
def studio_cmd(
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8771,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = True,
    cut: Annotated[Optional[list[Path]], typer.Option("--cut", help="A cut folder to offer on the page as part of the episode (never modified), repeatable.")] = None,
) -> None:
    """The video workflow in the browser: drop a clip, check it, click through the problems, mark them into the retake list, export it, verify the retake."""
    _licence_gate()
    import threading
    import webbrowser

    import uvicorn

    from animecheck.studio import Studio
    from animecheck.web.app import create_app

    st = Studio()
    for c in cut or []:
        st.offer_cut(c)
    url = f"http://127.0.0.1:{port}/studio"
    typer.echo(f"Passato studio on {url} (this computer only). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        uvicorn.Server(uvicorn.Config(create_app(studio=st), host="127.0.0.1", port=port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass
    finally:
        st.close()


@app.command("demo-live")
def demo_live_cmd(
    source: Annotated[Path, typer.Argument(help="A cut folder (with cut.json) or an .mp4 / .mov clip. It is never modified: the mistakes are planted in a copy.")],
    count: Annotated[int, typer.Option("--count", help="How many hidden mistakes to plant.")] = 10,
    seed: Annotated[int, typer.Option("--seed")] = 7,
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8769,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = True,
    json_out: Annotated[Optional[Path], typer.Option("--json", help="Write the result to this file and exit (no page).")] = None,
    profile: Annotated[str, typer.Option("--profile", help="mixed (the standard injector) or subtle (small, realistic mistakes of 1 to 3 frames; clips only).")] = "mixed",
    busiest: Annotated[int, typer.Option("--busiest", help="Clips: cut out the busiest stretch of this many seconds (measured detail and motion) and plant in that.")] = 0,
    keep: Annotated[Optional[Path], typer.Option("--keep", help="Folder to keep the cut-out segment and the planted clip in (otherwise they are removed).")] = None,
    review: Annotated[bool, typer.Option("--review", help="Clips: open the review playback (zoom into every found problem) instead of the side-by-side page.")] = False,
) -> None:
    """Plant and catch: plant hidden mistakes in a copy, run the check, then reveal planted vs found with a big counter (Japanese by default)."""
    from animecheck.live import LiveError, LiveSession

    if profile not in ("mixed", "subtle"):
        typer.echo("--profile must be mixed or subtle", err=True)
        raise typer.Exit(1)
    segment_path: Path | None = None
    if busiest and source.is_file():
        from animecheck.segment import busiest as find_busiest, write_segment

        try:
            info = find_busiest(source, busiest)
        except ValueError as e:
            typer.echo(str(e), err=True)
            raise typer.Exit(1) from e
        w = info.best
        typer.echo(f"最も密度の高い{busiest}秒 / busiest {busiest} s: {w.start_tc} - {w.end_tc} (frames {w.start_frame}-{w.end_frame}; detail {w.detail:.1f}, motion {w.motion:.1f})")
        for o in info.others:
            typer.echo(f"  next best: {o.start_tc} - {o.end_tc} (score {o.score:.2f} vs {w.score:.2f})")
        keep_dir = keep or Path(tempfile.mkdtemp(prefix="animecheck-segment-"))
        keep_dir.mkdir(parents=True, exist_ok=True)
        segment_path = keep_dir / "segment.mp4"
        segment_path.unlink(missing_ok=True)
        write_segment(source, w.start_frame, w.end_frame, segment_path)
        source = segment_path
    try:
        session = LiveSession(source, count=count, seed=seed, profile=profile)
    except (LiveError, ValueError) as e:
        _log_error("demo-live", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"{session.result.headline_ja}\n{session.result.headline_en}")
    if keep is not None and getattr(session, "clip_path", None) is not None:
        shutil.copyfile(session.clip_path, keep / "planted.mp4")  # the planted copy, for another look
        shutil.copyfile(session.clip_path.with_name(session.clip_path.name + ".truth.json"), keep / "planted.mp4.truth.json")
    if json_out is not None:
        json_out.write_text(session.result.model_dump_json(indent=2), encoding="utf-8")
        session.close()
        typer.echo(f"Wrote {json_out}")
        return
    try:
        import uvicorn

        from animecheck.web.app import create_app
    except ImportError as e:
        session.close()
        typer.echo('The web UI needs its optional packages: pip install -e ".[web]"', err=True)
        raise typer.Exit(1) from e
    import threading
    import webbrowser

    url = f"http://127.0.0.1:{port}/" + ("review" if review and session.kind == "video" else "live")
    typer.echo(f"Plant-and-catch page on {url} (this computer only). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        uvicorn.Server(uvicorn.Config(create_app(live=session), host="127.0.0.1", port=port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass
    finally:
        session.close()


@app.command("export-retake-list")
def export_retake_list_cmd(
    source: Annotated[Path, typer.Argument(help="A cut folder (it is checked first) or a video report folder written by check-video.")],
    out: Annotated[Path, typer.Option("--out", help="File name stem; files are written as <stem>_<lang>.xlsx / .html / .csv.")] = Path("retake_list"),
    lang: Annotated[str, typer.Option("--lang", help="ja, en, zh, or all.")] = "ja",
    fmt: Annotated[str, typer.Option("--format", help="Comma list of xlsx, html (print view), pdf (printed from the html by a Chrome or Edge on this computer), csv.")] = "xlsx,html",
    include_low: Annotated[bool, typer.Option("--all", help="Also list the low-confidence flags.")] = False,
) -> None:
    """The retake list (リテイク表): one row per problem with cut, frame, timecode, check type, a plain description and a close-up, in Japanese, English and Chinese."""
    from animecheck import retake_list as rl
    from animecheck.i18n import LANGS

    langs = LANGS if lang == "all" else (lang,)
    formats = tuple(x.strip() for x in fmt.split(",") if x.strip())
    if any(x not in LANGS for x in langs) or any(x not in ("xlsx", "html", "csv", "pdf") for x in formats):
        typer.echo("--lang must be ja, en, zh or all; --format a list of xlsx, html, csv, pdf", err=True)
        raise typer.Exit(1)
    if (source / "video_report.json").is_file():
        from animecheck.video.schemas import VideoReport

        rows = rl.video_rows(VideoReport.model_validate_json((source / "video_report.json").read_text(encoding="utf-8")), source, include_low)
    else:
        try:
            cut = load_cut(source)
        except CutFormatError as e:
            _log_error("export-retake-list", e)
            typer.echo(str(e), err=True)
            raise typer.Exit(1) from e
        rows = rl.cut_rows(cut, run_all(cut), include_low=include_low)
    written = []
    for lg in langs:
        written += rl.export_all(rows, out.with_name(f"{out.name}_{lg}"), lg, formats)
    typer.echo(f"{len(rows)} rows. Wrote: " + ", ".join(str(p) for p in written))


@app.command("verify-retake")
def verify_retake_cmd(
    old: Annotated[Path, typer.Argument(help="The old version: a cut folder or a video file (never modified).")],
    new: Annotated[Path, typer.Argument(help="The new version, after the retake (never modified).")],
    report: Annotated[Optional[Path], typer.Option("--report", help="The report made on the old version: report.json (cut) or the check-video folder (video). Checked fresh when omitted.")] = None,
    out: Annotated[Path, typer.Option("--out", help="Folder for verify_report.json and verify_report.html (created).")] = Path("verify_out"),
    lang: Annotated[str, typer.Option("--lang", help="ja, en or zh for the page.")] = "ja",
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = False,
    serve: Annotated[bool, typer.Option("--serve", help="Show the result in the local web UI at /verify instead of a file (Ctrl+C to stop).")] = False,
    port: Annotated[int, typer.Option(help="Port for --serve on 127.0.0.1.")] = 8770,
) -> None:
    """Retake verification: is each flagged problem fixed in the new version, and did anything else change outside the flagged areas?"""
    from animecheck import verify as vf

    if lang not in ("ja", "en", "zh"):
        typer.echo("--lang must be ja, en or zh", err=True)
        raise typer.Exit(1)
    try:
        if old.is_dir():
            from animecheck.schemas import Report

            rep = Report.model_validate_json(report.read_text(encoding="utf-8")) if report is not None and report.is_file() else None
            result = vf.verify_cut(old, new, rep)
        else:
            result = vf.verify_video(old, new, report)
    except (vf.VerifyError, ValueError) as e:
        _log_error("verify-retake", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    out.mkdir(parents=True, exist_ok=True)
    (out / "verify_report.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    page = out / "verify_report.html"
    page.write_text(vf.render_html(result, lang), encoding="utf-8")
    typer.echo({"ja": result.headline_ja, "en": result.headline_en, "zh": result.headline_zh}[lang])
    for it in result.not_fixed:
        typer.echo(f"  not fixed: {it.code} {it.where}" + ("" if it.frame is None else f" #{it.frame}"))
    typer.echo(f"Report: {page}")
    if serve:
        import threading
        import webbrowser

        import uvicorn

        from animecheck.web.app import create_app

        pages = {lg: vf.render_html(result, lg) for lg in ("ja", "en", "zh")}
        url = f"http://127.0.0.1:{port}/verify?lang={lang}"
        typer.echo(f"Verification view on {url} (this computer only). Press Ctrl+C to stop.")
        if open_browser:
            threading.Timer(0.8, webbrowser.open, [url]).start()
        try:
            uvicorn.Server(uvicorn.Config(create_app(verify_pages=pages), host="127.0.0.1", port=port, log_level="warning")).run()
        except KeyboardInterrupt:
            pass
    elif open_browser:
        import webbrowser

        webbrowser.open(page.resolve().as_uri())


@app.command("export-retakes")
def export_retakes_cmd(
    report: Annotated[Path, typer.Argument(help="Report folder written by check-video (has video_report.json).")],
    out: Annotated[Path, typer.Option("--out", help="CSV file to write.")] = Path("retake_list.csv"),
    include_low: Annotated[bool, typer.Option("--all", help="Also list the low-confidence flags.")] = False,
) -> None:
    """Write the retake list (リテイク表) from a video report: timecode, frame, shot, category in Japanese and English, confidence, a blank 判定 column."""
    from animecheck.video.retakes import write_retake_csv
    from animecheck.video.schemas import VideoReport

    path = report / "video_report.json"
    if not path.is_file():
        typer.echo(f"no video_report.json in {report}: run check-video first / check-videoを先に実行してください", err=True)
        raise typer.Exit(1)
    n = write_retake_csv(VideoReport.model_validate_json(path.read_text(encoding="utf-8")), out, include_low)
    typer.echo(f"{n} rows. Wrote {out}")


@app.command("serve-video")
def serve_video_cmd(
    video: Annotated[Path, typer.Argument(help="Clip to open (never modified).")],
    report: Annotated[Optional[Path], typer.Option("--report", help="Folder with video_report.json from check-video; the clip is checked first when there is none.")] = None,
    credit: Annotated[str, typer.Option("--credit", help="Attribution line shown under the player (for example a CC BY-SA credit).")] = "",
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8766,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the player in your browser.")] = True,
) -> None:
    """Open the video player: play, step frames, a timeline with problem markers, frames n-1/n/n+1 side by side (SPEC 15.7). Local only."""
    from animecheck.video.clip import VideoError
    from animecheck.video.runner import check_video
    from animecheck.video.schemas import VideoReport

    report = report or Path.cwd() / f"{video.stem}_video_report"  # feedback is saved here, so it must outlive the run
    try:
        if (report / "video_report.json").is_file():
            data = VideoReport.model_validate_json((report / "video_report.json").read_text(encoding="utf-8"))
        else:
            typer.echo("checking the clip first (this can take a while for a long video)...")
            data = check_video(video, report)
        import uvicorn

        from animecheck.web.app import create_app
    except (VideoError, ValueError) as e:
        _log_error("serve-video", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    except ImportError as e:
        typer.echo('The web UI needs its optional packages: pip install -e ".[web]"', err=True)
        raise typer.Exit(1) from e
    import threading
    import webbrowser

    url = f"http://127.0.0.1:{port}/video"
    typer.echo(f"AnimeCheck video player on {url} (this computer only). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        web = create_app(video=video, video_report=data.model_dump(mode="json"), video_credit=credit, video_report_dir=report)
        uvicorn.Server(uvicorn.Config(web, host="127.0.0.1", port=port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass


@app.command("notes")
def notes_cmd(
    all_: Annotated[bool, typer.Option("--all", help="Include notes already marked done.")] = False,
    file: Annotated[Optional[Path], typer.Option("--file", help="Notes file; default ui_notes.json in the repo root.")] = None,
) -> None:
    """Print the open UI notes left in notes mode (ui_notes.json), one readable block each."""
    from animecheck.web import notes as nm

    store = nm.NoteStore(file or nm.NOTES_FILE)
    try:
        typer.echo(nm.format_notes(store.list(), include_done=all_))
    except (ValueError, OSError) as e:
        typer.echo(f"cannot read {store.path}: {e}", err=True)
        raise typer.Exit(1) from e


@app.command("practice-import")
def practice_import_cmd(
    cut: Annotated[Path, typer.Argument(help="A practice cut folder with an edit/ folder of frame_NNNN.png files you drew on.")],
) -> None:
    """Bring the PNGs you drew on back as a new cut folder (<cut>_edited). Practice and testing only; the cut is never changed."""
    from animecheck import practice

    try:
        res = practice.import_edits(cut)
    except (practice.PracticeError, CutFormatError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Wrote {res.out}: {res.marks} marks on frames {', '.join(map(str, res.frames_edited))} "
               f"(erased {res.erased_px} px, line {res.line_px} px, trace line {res.trace_px} px, paint {res.paint_px} px)")
    typer.echo(f"Now check it: animecheck check {res.out}   (or open the folder in the app)")


@app.command("undo-fix")
def undo_fix_cmd(
    fixed: Annotated[Path, typer.Argument(help="A fixed copy made by `fix` (has fixes.json). Never modified.")],
    fix: Annotated[Optional[list[str]], typer.Option("--fix", help="Fix id from fixes.json (fix-001, ...); repeatable.")] = None,
    all_: Annotated[bool, typer.Option("--all", help="Take back every fix.")] = False,
    out: Annotated[Optional[Path], typer.Option("--out", help="New folder; default <fixed>_undone.")] = None,
) -> None:
    """Write a new folder with the chosen fixes taken back. The fixed copy and the original cut are never touched."""
    from animecheck.fixes.undo import UndoError, undo_fix

    if all_ == bool(fix):
        typer.echo("give --fix <id> (repeatable) or --all, not both and not neither", err=True)
        raise typer.Exit(1)
    target = out or fixed.with_name(fixed.name + "_undone")
    try:
        done = undo_fix(fixed, target, None if all_ else fix)
    except UndoError as e:
        _log_error("undo-fix", e)
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"{len(done)} fixes taken back ({', '.join(f.id for f in done)}). Wrote {target} (see fixes.json)")


@app.command("log-path")
def log_path_cmd() -> None:
    """Print where the local log file is."""
    from animecheck import applog

    typer.echo(applog.log_path())


@app.command("export-feedback")
def export_feedback_cmd(
    folder: Annotated[Path, typer.Argument(help="The folder holding feedback.json (an episode folder), or one cut folder.")],
    out: Annotated[Path, typer.Option("--out", help="JSONL file to write; crops go to <name>_crops/ beside it.")] = Path("feedback.jsonl"),
) -> None:
    """Collect every 正しい / 誤検出 decision into one JSONL file, one line per flag, with crops (never full frames)."""
    from animecheck import feedback as fb

    if (folder / "video_report.json").is_file():  # a video report folder: its decisions are in video_feedback.json
        from animecheck.video import feedback as vfb

        if not (folder / vfb.FILE_NAME).is_file():
            typer.echo(f"no {vfb.FILE_NAME} in {folder}: nothing has been marked yet", err=True)
            raise typer.Exit(1)
        try:
            rows, crops = vfb.export(folder, out)
        except (ValueError, OSError) as e:
            typer.echo(str(e), err=True)
            raise typer.Exit(1) from e
        typer.echo(f"{rows} rows, {crops} crops. Wrote {out}")
        return
    path = fb.feedback_path(folder) if (folder / "cut.json").is_file() else folder / fb.FILE_NAME
    if not path.is_file():
        typer.echo(f"no {fb.FILE_NAME} at {path}: nothing has been marked yet", err=True)
        raise typer.Exit(1)
    try:
        res = fb.export_feedback(folder, out)
    except (ValueError, OSError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for name in res.missing_cuts:
        typer.echo(f"warning: cut {name} not found next to feedback.json; its rows have no crop or hashes", err=True)
    typer.echo(f"{res.rows} rows, {res.crops} crops. Wrote {out}")


@app.command("serve")
def serve_cmd(
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8765,
    start: Annotated[Path, typer.Option("--start", help="Folder the picker opens in.")] = Path("."),
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = True,
    demo: Annotated[bool, typer.Option("--demo/--no-demo", help="Open the bundled demo (demo/ in the repo: a passing cut and a cut with one flag of each kind), in Japanese, the same every run.")] = False,
    notes: Annotated[bool, typer.Option("--notes/--no-notes", help="Developer mode, never for studios: a メモ button to leave notes on any element (saved to ui_notes.json), and the page reloads itself when a UI file changes.")] = False,
    demo_cut: Annotated[Optional[Path], typer.Option("--demo-cut", help="Open straight into this cut, with no folder picker (for screen recordings).")] = None,
) -> None:
    """Start the local web UI. It listens on 127.0.0.1 only and never connects out."""
    _licence_gate()
    demo_alt: Path | None = None
    scratch: Path | None = None
    if demo and demo_cut is not None:
        typer.echo("use --demo or --demo-cut, not both", err=True)
        raise typer.Exit(1)
    if demo:
        folder = DEMO_FOLDER
        if not (folder / "cut_flagged" / "cut.json").is_file() or not (folder / "cut_pass" / "cut.json").is_file():
            typer.echo(f"the demo cuts are missing from {folder}; rebuild them with: python scripts/build_demo.py", err=True)
            raise typer.Exit(1)
        # Fix, undo and feedback write next to the cut they act on, so the demo runs on a throwaway copy: demo/ stays as built.
        scratch = Path(tempfile.mkdtemp(prefix="passato-demo-"))
        folder = shutil.copytree(folder, scratch / "demo")
        demo_cut, demo_alt, start = folder / "cut_flagged", folder / "cut_pass", folder
    if demo_cut is not None and not (demo_cut / "cut.json").is_file():
        typer.echo(f"--demo-cut needs a cut folder (no cut.json in {demo_cut})", err=True)
        raise typer.Exit(1)
    try:
        import uvicorn

        from animecheck.web.app import create_app
    except ImportError as e:
        typer.echo('The web UI needs its optional packages: pip install -e ".[web]"', err=True)
        raise typer.Exit(1) from e
    import threading
    import webbrowser

    url = f"http://127.0.0.1:{port}/"
    typer.echo(f"AnimeCheck web UI on {url} (this computer only). Press Ctrl+C to stop." + (" Notes mode is ON (ui_notes.json)." if notes else ""))
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        web = create_app(start_dir=start, demo=demo_cut, demo_alt=demo_alt, notes=notes)
        server = uvicorn.Server(uvicorn.Config(web, host="127.0.0.1", port=port, log_level="warning"))
        if demo:  # a closed demo page ends the run (the Passato app has no other window to close)
            from animecheck.web.app import demo_closed

            def watch() -> None:
                while not server.should_exit:
                    time.sleep(0.5)
                    if demo_closed(web):
                        server.should_exit = True

            threading.Thread(target=watch, daemon=True).start()
        server.run()
    finally:  # server.run returns on Ctrl+C, on SIGTERM (what the Mac app sends) and on a closed page, so the copy is always removed
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)


def _chip(rgb: tuple[int, int, int]) -> str:
    """A small block of the colour when writing to a real terminal, else nothing."""
    import sys

    return "\x1b[48;2;{};{};{}m  \x1b[0m ".format(*rgb) if sys.stdout.isatty() else ""


def _ask_color(label: str, default: tuple[int, int, int]) -> tuple[int, int, int]:
    while True:
        raw = typer.prompt(label, default=pimg.hex_of(default))
        try:
            return pimg.parse_color(raw)
        except pimg.PaletteImageError as e:
            typer.echo(str(e), err=True)


def _swatch_rows(image: Path, layout: str, min_area: int) -> list[list[pimg.Swatch]]:
    """Find the swatches and group them into parts, or exit with a clear message."""
    try:
        rows = pimg.group_parts(pimg.find_swatches(pimg.load_rgba(image), min_area), layout)
    except pimg.PaletteImageError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    if not rows:
        typer.echo(
            f"No flat colour swatches found in {image}. Swatches must be single-colour regions of at least "
            f"{min_area} px (a PNG, not a JPEG); try --min-area with a smaller number.", err=True)
        raise typer.Exit(1)
    too_big = [i + 1 for i, r in enumerate(rows) if len(r) > pimg.MAX_PER_PART]
    if too_big:
        typer.echo(f"{'Row' if layout == 'rows' else 'Column'} {too_big[0]} has {len(rows[too_big[0] - 1])} swatches; "
                   f"a part has at most {pimg.MAX_PER_PART} (normal, shadow, highlight). Check --layout.", err=True)
        raise typer.Exit(1)
    return rows


def _ask_parts(rows: list[list[pimg.Swatch]], unit: str) -> list[tuple[str, str, list[pimg.Swatch]]]:
    typer.echo(f"Found {sum(len(r) for r in rows)} swatches in {len(rows)} {unit}s. Each {unit} is one part: "
               f"{', '.join(pimg.SLOTS)} in that order.\n")
    taken: set[str] = set()
    parts: list[tuple[str, str, list[pimg.Swatch]]] = []
    for i, row in enumerate(rows, start=1):
        typer.echo(f"{unit.capitalize()} {i}:")
        for slot, sw in zip(pimg.SLOTS, row):
            x, y, _, _ = sw.bbox
            typer.echo(f"  {_chip(sw.rgb)}{slot:<9} RGB{sw.rgb}  {pimg.hex_of(sw.rgb)}  at ({x}, {y})")
        while True:
            name = typer.prompt("  Part name (blank to skip)", default="", show_default=False).strip()
            if not name:
                break
            if name.lower() in taken:
                typer.echo(f"  {name!r} is already used; pick another name", err=True)
                continue
            break
        if not name:
            typer.echo("  skipped\n")
            continue
        taken.add(name.lower())
        name_ja = typer.prompt("  Japanese name (name_ja)", default=name).strip() or name
        parts.append((name, name_ja, row))
        typer.echo("")
    return parts


def _parse_parts(text: str, rows: list[list[pimg.Swatch]], unit: str) -> list[tuple[str, str, list[pimg.Swatch]]]:
    """--parts 'skin=肌,hair=髪': one name per row, top to bottom."""
    names = [item.strip() for item in text.split(",") if item.strip()]
    if len(names) != len(rows):
        typer.echo(f"--parts names {len(names)} parts but the image has {len(rows)} {unit}s", err=True)
        raise typer.Exit(1)
    parts = []
    for item, row in zip(names, rows):
        name, _, name_ja = item.partition("=")
        parts.append((name.strip(), name_ja.strip() or name.strip(), row))
    return parts


@app.command("palette-from-image")
def palette_from_image_cmd(
    image: Annotated[Path, typer.Argument(help="Colour model image (PNG) with flat colour swatches.")],
    out: Annotated[Path, typer.Option("--out", help="palette.json to write.")] = Path("palette.json"),
    layout: Annotated[str, typer.Option(help="'rows': one part per row, left to right normal, shadow, highlight. 'columns': one part per column, top to bottom.")] = "rows",
    min_area: Annotated[int, typer.Option(help="Smallest swatch in pixels.")] = pimg.MIN_AREA_DEFAULT,
    character: Annotated[Optional[str], typer.Option(help="Character name; asked if not given.")] = None,
    line_color: Annotated[Optional[str], typer.Option(help="Line colour as r,g,b or #RRGGBB; asked if not given.")] = None,
    tolerance: Annotated[float, typer.Option(help="Colour tolerance (delta E) written to palette.json.")] = config.DEFAULT_TOLERANCE_DELTA_E,
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing palette.json.")] = False,
) -> None:
    """Find the swatches in a colour model image and write palette.json, asking you to name each part."""
    if out.exists() and not force:
        typer.echo(f"{out} already exists; use --force to overwrite it", err=True)
        raise typer.Exit(1)
    rows = _swatch_rows(image, layout, min_area)
    unit = "row" if layout == "rows" else "column"
    name_of_character = character or typer.prompt("Character name", default=image.stem)
    parts = _ask_parts(rows, unit)
    line = pimg.parse_color(line_color) if line_color else _ask_color("Line colour", pimg.DEFAULT_LINE_COLOR)
    try:
        palette = pimg.build_palette(parts, character=name_of_character, line_color=line, tolerance_delta_e=tolerance)
    except pimg.PaletteImageError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    out.write_text(json.dumps(palette.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(f"Wrote {out}: {len(palette.parts)} parts for {palette.character!r}. Check it before using it on a real cut.")


def _palette_for_import(
    src: Path, palette_json: Optional[Path], image: Optional[Path], parts: Optional[str], character: Optional[str],
    line_color: Optional[str], layout: str, tolerance: float,
) -> Palette:
    if image is not None:
        rows = _swatch_rows(image, layout, pimg.MIN_AREA_DEFAULT)
        unit = "row" if layout == "rows" else "column"
        name_of_character = character or typer.prompt("Character name", default=image.stem)
        chosen = _parse_parts(parts, rows, unit) if parts else _ask_parts(rows, unit)
        line = pimg.parse_color(line_color) if line_color else _ask_color("Line colour", pimg.DEFAULT_LINE_COLOR)
        try:
            return pimg.build_palette(chosen, character=name_of_character, line_color=line, tolerance_delta_e=tolerance)
        except pimg.PaletteImageError as e:
            typer.echo(str(e), err=True)
            raise typer.Exit(1) from e
    path = palette_json or src / "palette.json"
    if not path.is_file():
        typer.echo(f"No colour model: pass --palette palette.json or --palette-image model.png (looked for {path})", err=True)
        raise typer.Exit(1)
    try:
        return Palette(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        typer.echo(f"cannot use the colour model {path}: {e}", err=True)
        raise typer.Exit(1) from e


@app.command("import")
def import_cmd(
    src: Annotated[Path, typer.Argument(help="Studio delivery folder: PSDs, one .xdts (or timesheet.csv), the colour model. Never modified.")],
    out: Annotated[Path, typer.Option("--out", help="New cut folder to write (must be empty or new).")],
    studio_profile: Annotated[Optional[Path], typer.Option("--studio-profile", help="studio_profile.json mapping layer and file names; default: the one in the delivery folder.")] = None,
    palette: Annotated[Optional[Path], typer.Option("--palette", help="palette.json; default: the one in the delivery folder.")] = None,
    palette_image: Annotated[Optional[Path], typer.Option("--palette-image", help="Colour model PNG to sample instead of a palette.json.")] = None,
    parts: Annotated[Optional[str], typer.Option(help="With --palette-image: part names top to bottom as name=名前,name=名前. Asked if not given.")] = None,
    character: Annotated[Optional[str], typer.Option(help="With --palette-image: character name; asked if not given.")] = None,
    line_color: Annotated[Optional[str], typer.Option(help="With --palette-image: line colour r,g,b or #RRGGBB; asked if not given.")] = None,
    layout: Annotated[str, typer.Option(help="With --palette-image: 'rows' or 'columns'.")] = "rows",
    tolerance: Annotated[float, typer.Option(help="With --palette-image: colour tolerance (delta E).")] = config.DEFAULT_TOLERANCE_DELTA_E,
    layer_map: Annotated[Optional[str], typer.Option(help="XDTS column names to cel letters, as cel1=A,cel2=B.")] = None,
    fps: Annotated[int, typer.Option(help="Frames per second written to cut.json.")] = 24,
    cut_id: Annotated[Optional[str], typer.Option(help="Cut id; default from the XDTS header or the folder name.")] = None,
    shadow_on_paint_layer: Annotated[Optional[bool], typer.Option("--shadow-on-paint-layer/--shadow-layer", help="Default: on only when the delivery has no shadow layer.")] = None,
) -> None:
    """Turn a studio delivery folder (PSD + XDTS + colour model) into our cut folder."""
    try:
        from animecheck.io.adapters.psd import PsdImportError, load_profile
    except ImportError as e:
        typer.echo('Importing PSDs needs its optional package: pip install -e ".[psd]"', err=True)
        raise typer.Exit(1) from e
    from animecheck.io.importer import DeliveryError, import_delivery

    profile_path = studio_profile or src / "studio_profile.json"
    if not profile_path.is_file():
        typer.echo(f"No studio profile: pass --studio-profile studio_profile.json (looked for {profile_path})", err=True)
        raise typer.Exit(1)
    mapping = None
    if layer_map:
        mapping = {k.strip(): v.strip() for k, _, v in (item.partition("=") for item in layer_map.split(",") if item.strip())}
    try:
        profile = load_profile(profile_path)
        colour_model = _palette_for_import(src, palette, palette_image, parts, character, line_color, layout, tolerance)
        result = import_delivery(
            src, out, profile=profile, palette=colour_model, layer_map=mapping, fps=fps, cut_id=cut_id,
            shadow_on_paint_layer=shadow_on_paint_layer,
        )
    except (PsdImportError, DeliveryError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    for note in result.notes:
        typer.echo(f"note: {note}")
    typer.echo(f"Imported {result.drawings} drawings, {result.frames} frames ({result.size[0]}x{result.size[1]}) into {out}")
