"""7.5 Wrong layer check (レイヤー違い): shadow colours on the paint layer and vice versa.

Reuses the flat-region finder from 7.1. Skipped when the studio paints shadows on the paint layer.
A colour that is both someone's shadow and someone's normal colour (within tolerance) is
ambiguous and is not flagged.
"""

from __future__ import annotations

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

# image kind -> (colour kind that does NOT belong there, English layer name, Japanese layer name)
_RULES = {"paint": ("shadow", "paint", "塗り"), "shadow": ("normal", "shadow", "影")}


class WrongLayerCheck(Check):
    code = "WRONG_LAYER"

    def run(self, cut: Cut) -> list[Flag]:
        if cut.meta.shadow_on_paint_layer:
            return []
        flags: list[Flag] = []
        tol = cut.palette.tolerance_delta_e
        for image_kind, (bad_kind, layer_en, layer_ja) in _RULES.items():
            bad = rg.palette_entries(cut.palette, (bad_kind,))
            good_kind = "normal" if bad_kind == "shadow" else "shadow"
            good = rg.palette_entries(cut.palette, (good_kind,))
            if not bad:
                continue
            pairs = rg.ramp_pairs(cut.palette)
            for layer, drawing in rg.iter_drawings(cut, image_kind):
                image = rg.load(cut, image_kind, layer, drawing)
                line = rg.load(cut, "line", layer, drawing)
                assert image is not None
                frames = cut.timesheet.frames_showing(layer, drawing)
                for region in rg.flat_regions(image, line):
                    entry, de = rg.nearest(region.color, bad)
                    if de >= tol:
                        continue
                    if good and rg.nearest(region.color, good)[1] < tol:
                        continue  # also matches an allowed colour: ambiguous, do not flag
                    # the end of a gradient or airbrush ramp is a band of smooth steps into the next one, not a wrong layer
                    if rg.on_blend(region.color, pairs, tol, include_ends=True):
                        near = rg.line_margin(line) if line is not None else None
                        touching, share = rg.smooth_share(image, region, near)
                        if touching >= config.PALETTE_RAMP_MIN_CONTACT_PX and share >= config.PALETTE_RAMP_SMOOTH_SHARE:
                            continue
                    part = entry.part
                    flags.append(
                        Flag(
                            code="WRONG_LAYER", layer=layer, drawing=drawing, frames=frames,
                            bbox=region.bbox, confidence=config.WRONG_LAYER_CONFIDENCE, severity="medium",
                            message_ja=f"{part.name_ja}の{'影' if bad_kind == 'shadow' else '通常'}色が{layer_ja}レイヤーに塗られています",
                            message_en=f"{part.name} {bad_kind} colour is on the {layer_en} layer",
                            expected=f"{good_kind} colours on the {layer_en} layer",
                            found=f"{part.name} {bad_kind} RGB{region.color}",
                        )
                    )
        return flags
