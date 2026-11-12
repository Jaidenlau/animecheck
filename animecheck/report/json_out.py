"""report.json: the same flags as structured data."""

from __future__ import annotations

from animecheck import config
from animecheck.layers import all_skipped
from animecheck.schemas import Cut, Flag, Report


def build_report(cut: Cut, flags: list[Flag], seconds: float, created: str) -> Report:
    drawings = {(layer, d) for layer in cut.timesheet.layers for d in cut.timesheet.drawings(layer)}
    return Report(
        cut_id=cut.meta.cut_id,
        version=config.VERSION,
        created=created,
        seconds=seconds,
        frame_count=len(cut.timesheet.frames),
        drawing_count=len(drawings),
        flags=flags,
        skipped_layers=all_skipped(cut.skipped, cut.meta.skipped_layers),
    )


def report_to_json(report: Report) -> str:
    return report.model_dump_json(indent=2)
