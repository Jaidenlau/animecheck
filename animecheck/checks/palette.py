"""7.1 Palette check (色違い): every painted region uses a colour from the colour model."""

from __future__ import annotations

from animecheck import config, variants
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag


class PaletteCheck(Check):
    code = "WRONG_COLOR"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        pal = cut.palette
        tol = pal.tolerance_delta_e
        # Membership in the whole palette, on any layer. Layer placement is 7.5's job (SPEC 7.1).
        entries = rg.palette_entries(pal, ("normal", "shadow", "shadow2", "highlight"))
        if not entries:
            return flags
        nearest = rg.make_nearest(entries)
        pairs = rg.ramp_pairs(pal)
        known = rg.make_known_colour(pal, tol)
        on_ramp: dict[tuple[int, int, int], bool] = {}  # per colour: does it lie on a blend between two palette colours
        kinds = ("paint", "shadow", "shadow2", "highlight")
        by_kind: dict[str, list[Flag]] = {k: [] for k in kinds}
        # One pass over the drawings: a drawing's line layer is read and dilated once for its paint, shadow and highlight
        # images. The flags are still reported paint first, then shadow, then highlight, each in drawing order.
        table = variants.table_for(cut)  # only a cut that declares one of several colour variants
        for layer, drawing in sorted({key for k in kinds for key in rg.iter_drawings(cut, k)}):
            line = rg.load(cut, "line", layer, drawing)
            near = rg.line_margin(line) if line is not None else None
            frames = cut.timesheet.frames_showing(layer, drawing)
            images: dict[str, tuple] = {}
            for image_kind in kinds:
                if cut.path_for(image_kind, layer, drawing) is None:
                    continue
                image = rg.load(cut, image_kind, layer, drawing)
                assert image is not None
                images[image_kind] = (image, rg.flat_regions(image, line, near))
            # A drawing painted in another colour variant is one finding (WRONG_VARIANT, 7.17), not one WRONG_COLOR per region.
            wrong = table.verdict([r for _, regions in images.values() for r in regions]) if table is not None else None
            for image_kind, (image, regions) in images.items():
                for region in regions:
                    entry, de = nearest(region.color)
                    if de < tol:
                        continue
                    if wrong is not None and table.only_in(region.color, wrong.variant):  # type: ignore[union-attr]
                        continue
                    # A band of a gradient or airbrush (グラデーション, ブラシ) is not a wrong colour: its colour lies on the blend
                    # between two palette colours and it changes only by small steps into the paint beside it. A hard-edged flat
                    # colour has no such neighbours, so it is still flagged.
                    if rg.is_edge_blend(image, region, pal.line_color, tol, known):
                        continue  # the soft edge between two colours (anti-aliased or resized): a blend of them, 1 to 3 px wide
                    if region.color not in on_ramp:
                        on_ramp[region.color] = rg.on_blend(region.color, pairs, tol)
                    if on_ramp[region.color]:
                        touching, share = rg.smooth_share(image, region, near)
                        if touching >= config.PALETTE_RAMP_MIN_CONTACT_PX and share >= config.PALETTE_RAMP_SMOOTH_SHARE:
                            continue
                    by_kind[image_kind].append(self._flag(layer, drawing, frames, region, entry, de))
        for k in kinds:
            flags += by_kind[k]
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
