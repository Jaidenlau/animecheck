"""7.1 Palette check (色違い): every painted region uses a colour from the colour model."""

from __future__ import annotations

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag


class PaletteCheck(Check):
    code = "WRONG_COLOR"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        pal = cut.palette
        tol = pal.tolerance_delta_e
        paint_kinds = ("normal", "shadow") if cut.meta.shadow_on_paint_layer else ("normal",)
        for image_kind, allowed_kinds in (("paint", paint_kinds), ("shadow", ("shadow",))):
            entries = rg.palette_entries(pal, allowed_kinds)
            if not entries:
                continue
            for layer, drawing in rg.iter_drawings(cut, image_kind):
                image = rg.load(cut, image_kind, layer, drawing)
                line = rg.load(cut, "line", layer, drawing)
                assert image is not None
                frames = cut.timesheet.frames_showing(layer, drawing)
                for region in rg.flat_regions(image, line):
                    entry, de = rg.nearest(region.color, entries)
                    if de < tol:
                        continue
                    flags.append(self._flag(layer, drawing, frames, region, entry, de))
        return flags

    @staticmethod
    def _flag(layer, drawing, frames, region, entry, de) -> Flag:  # type: ignore[no-untyped-def]
        near = de <= config.PALETTE_NEAR_MAX_DELTA_E
        part = entry.part
        if near:
            en = f"Near {part.name} ({entry.kind}) but off by ΔE {de:.1f}"
            ja = f"{part.name_ja}（{entry.kind}）の色指定に近いですが、ΔE {de:.1f} ずれています"
        else:
            en = f"Colour is not in the colour model; nearest is {part.name} ({entry.kind}), ΔE {de:.1f}"
            ja = f"色指定にない色です。最も近いのは{part.name_ja}（{entry.kind}）、ΔE {de:.1f}"
        return Flag(
            code="WRONG_COLOR",
            layer=layer,
            drawing=drawing,
            frames=frames,
            bbox=region.bbox,
            confidence=config.PALETTE_NEAR_CONFIDENCE if near else config.PALETTE_FAR_CONFIDENCE,
            severity="high",
            message_ja=ja,
            message_en=en,
            expected=f"{part.name} {entry.kind} RGB{entry.rgb}",
            found=f"RGB{region.color} (ΔE {de:.1f})",
        )
