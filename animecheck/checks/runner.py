"""Run every check on a cut and build the Report. The one entry point the CLI needs."""

from __future__ import annotations

import time
from datetime import date

from animecheck.checks.base import Check
from animecheck.checks.dust import DustCheck
from animecheck.checks.flicker import FlickerCheck
from animecheck.checks.frame_order import FrameOrderCheck
from animecheck.checks.line_gaps import LineGapCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.checks.palette import PaletteCheck
from animecheck.checks.registration import RegistrationCheck
from animecheck.checks.trace_lines import TraceLinesCheck
from animecheck.checks.wrong_layer import WrongLayerCheck
from animecheck.report.json_out import build_report
from animecheck.schemas import Cut, Report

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
)


def run_all(cut: Cut, checks: tuple[type[Check], ...] = ALL_CHECKS) -> Report:
    started = time.perf_counter()
    flags = [flag for check in checks for flag in check().run(cut)]
    return build_report(cut, flags, seconds=time.perf_counter() - started, created=date.today().isoformat())
