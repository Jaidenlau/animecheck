"""7.17 Wrong colour variant check (色変え違い): a drawing painted with another variant's colours than the cut's own.

Studios paint the same character in several colour sets (night, sunset, filtered: 色変え). ``palette.json`` holds them under
``variants`` and ``cut.json`` names the one this cut is meant to use. The other checks judge the cut against that one set. This check asks
a different question: is the drawing painted in *another* set? It counts the painted area that tells two variants apart (one variant's
colour, clearly not the cut's own) and flags a drawing when most of it is one other variant's colour. A few regions in another variant's
colour are an ordinary wrong colour, and WRONG_COLOR reports those. A cut that declares no variant is not judged (nothing says which it
should be).
"""

from __future__ import annotations

from collections import defaultdict

from animecheck import config, variants
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag
from animecheck.util import frame_ranges

_KINDS = ("paint", "shadow", "shadow2", "highlight")


class VariantCheck(Check):
    code = "WRONG_VARIANT"

    def run(self, cut: Cut) -> list[Flag]:
        table = variants.table_for(cut)
        if table is None:
            return []
        wrong: dict[tuple[str, str], list[tuple[str, variants.Verdict, tuple[int, int, int, int]]]] = defaultdict(list)
        for layer, drawing in sorted({key for k in _KINDS for key in rg.iter_drawings(cut, k)}):
            line = rg.load(cut, "line", layer, drawing)
            near = rg.line_margin(line) if line is not None else None
            regions: list[rg.Region] = []
            for kind in _KINDS:
                image = rg.load(cut, kind, layer, drawing)
                if image is not None:
                    regions += rg.flat_regions(image, line, near)
            verdict = table.verdict(regions)
            if verdict is None:
                continue
            boxes = [r.bbox for r in regions if table.only_in(r.color, verdict.variant)]
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
            wrong[(layer, verdict.variant)].append((drawing, verdict, (x0, y0, x1 - x0, y1 - y0)))
        flags: list[Flag] = []
        for (layer, variant), hits in sorted(wrong.items()):
            flags.append(self._flag(cut, table.own, layer, variant, hits))
        return flags

    @staticmethod
    def _flag(cut: Cut, own: str, layer: str, variant: str, hits: list[tuple[str, variants.Verdict, tuple[int, int, int, int]]]) -> Flag:
        drawings = [d for d, _, _ in hits]
        frames = sorted({f for d in drawings for f in cut.timesheet.frames_showing(layer, d)})
        share = min(v.share for _, v, _ in hits)
        one = len(hits) == 1
        names = ", ".join(drawings[:6]) + (" …" if len(drawings) > 6 else "")
        if one:
            ja = f"{layer}_{drawings[0]} は「{own}」の色指定で塗るカットですが、「{variant}」の色で塗られています"
            en = f"Drawing {layer}_{drawings[0]} is painted in the colours of variant '{variant}'; this cut uses '{own}'"
        else:
            ja = f"{layer} の{len(drawings)}枚（{names}）が、「{own}」の色指定で塗るカットなのに「{variant}」の色で塗られています"
            en = f"{len(drawings)} drawings of layer {layer} ({names}) are painted in the colours of variant '{variant}'; this cut uses '{own}'"
        return Flag(
            code="WRONG_VARIANT", layer=layer, drawing=drawings[0], frames=frames, bbox=hits[0][2] if one else None,
            confidence=config.VARIANT_CONFIDENCE if share >= config.VARIANT_STRONG_SHARE else config.VARIANT_PARTIAL_CONFIDENCE,
            severity="high", message_ja=ja, message_en=en,
            expected=f"colour variant {own}", found=f"colour variant {variant} ({share:.0%} of the painted area that tells them apart; frames {frame_ranges(frames)})",
        )
