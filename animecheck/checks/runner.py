"""Run every check on a cut and build the Report. The one entry point the CLI needs."""

from __future__ import annotations

import logging
import time
from datetime import date

from animecheck import config
from animecheck.checks.base import Check
from animecheck.checks.alpha_checks import AlphaHoleCheck, SemiTransparentCheck
from animecheck.checks.dust import DustCheck
from animecheck.checks.flicker import FlickerCheck
from animecheck.checks.hold import HoldCheck
from animecheck.checks.frame_order import FrameOrderCheck
from animecheck.checks.layer_count import LayerCountCheck
from animecheck.checks.line_color import LineColorCheck
from animecheck.checks.line_gaps import LineGapCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.checks.off_model import OffModelCheck
from animecheck.checks.palette import PaletteCheck
from animecheck.checks.registration import RegistrationCheck
from animecheck.checks.reuse import ReuseCheck
from animecheck.checks.shape_jump import ShapeJumpCheck
from animecheck.checks.studio_spec import CanvasSpecCheck, NamingCheck
from animecheck.checks.timing import TimingCheck
from animecheck.checks.trace_lines import TraceLinesCheck
from animecheck.checks.variant import VariantCheck
from animecheck.checks.wrong_layer import WrongLayerCheck
from animecheck.report.json_out import build_report
from animecheck.schemas import Cut, Report

log = logging.getLogger("animecheck")  # animecheck.applog attaches the file handler; with none attached this is silent

# Every Check subclass must be listed here (tests/test_runner.py enforces it).
ALL_CHECKS: tuple[type[Check], ...] = (
    PaletteCheck,
    MissedPaintCheck,
    DustCheck,
    FrameOrderCheck,
    FlickerCheck,
    WrongLayerCheck,
    TraceLinesCheck,
    LineGapCheck,
    RegistrationCheck,
    SemiTransparentCheck,
    LineColorCheck,
    AlphaHoleCheck,
    CanvasSpecCheck,
    NamingCheck,
    LayerCountCheck,
    ShapeJumpCheck,
    VariantCheck,
    ReuseCheck,
    HoldCheck,
    OffModelCheck,
    TimingCheck,
)


def run_all(cut: Cut, checks: tuple[type[Check], ...] = ALL_CHECKS, on_check=None) -> Report:  # type: ignore[no-untyped-def]
    started = time.perf_counter()
    flags = []
    for check in checks:
        t0 = time.perf_counter()
        try:
            found = check().run(cut)
        except Exception:
            log.exception("check %s failed on cut %s", check.__name__, cut.root.name)
            raise
        flags += found
        if on_check is not None:
            on_check(check, found, len(checks))
        log.info("check %s cut=%s seconds=%.3f flags=%d", check.__name__, cut.root.name, time.perf_counter() - t0, len(found))
    report = build_report(cut, flags, seconds=time.perf_counter() - started, created=date.today().isoformat())
    shown = sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in flags)
    log.info("checked cut=%s frames=%d seconds=%.2f flags=%d shown=%d low_confidence=%d skipped_layers=%d", cut.root.name,
             report.frame_count, report.seconds, len(flags), shown, len(flags) - shown, len(report.skipped_layers))
    for s in report.skipped_layers:
        log.warning("not checked cut=%s layer=%s", cut.root.name, s.name)
    return report
