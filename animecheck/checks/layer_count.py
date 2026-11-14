"""7.15 Layer count (レイヤー数の不一致): the layers of the cut against the layers of the timesheet.

A layer that cut.json lists and has drawing files but no timesheet column is never shown; a timesheet column with no drawing file at all
is an empty layer on the sheet; a drawing file whose letter is not a layer of the cut belongs to no layer. (A missing single drawing is
FRAME_ORDER's finding; this check is about the layer as a whole.)
"""

from __future__ import annotations

from animecheck import config
from animecheck.checks.base import Check
from animecheck.io.cut_folder import KINDS
from animecheck.schemas import Cut, Flag


class LayerCountCheck(Check):
    code = "LAYER_COUNT"

    def run(self, cut: Cut) -> list[Flag]:
        on_disk = {la for kind in KINDS for la in cut.files.get(kind, {})}
        sheet = set(cut.timesheet.layers)
        flags: list[Flag] = []

        def flag(layer: str, ja: str, en: str, expected: str, found: str) -> None:
            flags.append(Flag(code="LAYER_COUNT", layer=layer, drawing="", frames=[], bbox=None, confidence=config.LAYER_COUNT_CONFIDENCE, severity="high",
                              message_ja=ja, message_en=en, expected=expected, found=found))

        for layer in cut.meta.layers:
            if layer in on_disk and layer not in sheet:
                flag(layer, f"レイヤー{layer}の画像はありますが、タイムシートにこのレイヤーの列がありません", f"Layer {layer} has drawings but no column on the timesheet",
                     f"a timesheet column for layer {layer}", f"timesheet columns: {', '.join(cut.timesheet.layers) or 'none'}")
        for layer in cut.timesheet.layers:
            if layer not in on_disk and not cut.is_skipped(layer):
                flag(layer, f"タイムシートのレイヤー{layer}に対応する画像がありません", f"The timesheet has a layer {layer} but there is no drawing file for it",
                     f"drawing files for layer {layer}", "no files")
        for layer in sorted(on_disk - set(cut.meta.layers)):
            flag(layer, f"画像にレイヤー{layer}がありますが、cut.jsonのレイヤーに含まれていません", f"Drawing files exist for layer {layer}, which cut.json does not list",
                 f"layers {', '.join(cut.meta.layers)}", f"layer {layer}")
        return flags
