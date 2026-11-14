"""Colour variants (色変え, SPEC 7.17): which colour set a painted drawing is in.

``palette.json`` may hold named variants (night, sunset, filtered); ``cut.json`` says which one a cut is meant to use. Every check
judges the cut against that one (``Cut.palette``). This module answers the other question, used by the wrong-variant check and by the
palette check (so a whole drawing in the wrong variant is one finding, not one WRONG_COLOR per region): of the painted area that tells
two variants apart, how much is each variant's colour?
"""

from __future__ import annotations

from dataclasses import dataclass

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.schemas import DEFAULT_VARIANT, RGB, Cut, Palette

_KINDS = ("normal", "shadow", "shadow2", "highlight")


def _colours(palette: Palette) -> list[RGB]:
    return [c for e in rg.palette_entries(palette, _KINDS) for c in (e.rgb,)]


@dataclass(frozen=True)
class Verdict:
    """The variant a drawing's paint is in, when it is not the cut's own."""

    variant: str
    other_area: int  # painted area (px) that is this variant's colour and not the cut's
    own_area: int  # painted area that is the cut's colour and not this variant's

    @property
    def share(self) -> float:
        total = self.other_area + self.own_area
        return self.other_area / total if total else 0.0


class VariantTable:
    """The colour sets of a cut's variants, and which of them a colour belongs to."""

    def __init__(self, cut: Cut) -> None:
        self.own = cut.meta.variant or DEFAULT_VARIANT
        self.tol = cut.palette.tolerance_delta_e
        self.sets: dict[str, list[RGB]] = {name: _colours(p) for name, p in cut.variants.items()}
        self.min_area = max(config.VARIANT_MIN_AREA_PX, int(config.VARIANT_MIN_AREA_FRACTION * cut.meta.width * cut.meta.height))
        self._cache: dict[RGB, dict[str, tuple[float, float]]] = {}

    @property
    def others(self) -> list[str]:
        return [n for n in self.sets if n != self.own]

    def _near(self, color: RGB) -> dict[str, tuple[float, float]]:
        """Per variant: (ΔE to its nearest colour, ΔE to the cut's own nearest colour)."""
        if color not in self._cache:
            own = rg.delta_e_matrix([color], self.sets[self.own]).min() if self.sets[self.own] else 1e9
            self._cache[color] = {
                n: (float(rg.delta_e_matrix([color], cols).min()) if cols else 1e9, float(own)) for n, cols in self.sets.items()
            }
        return self._cache[color]

    def only_in(self, color: RGB, variant: str) -> bool:
        """The colour is ``variant``'s and clearly not the cut's own."""
        near, own = self._near(color)[variant]
        return near < self.tol and own >= config.VARIANT_SEPARATION_DELTA_E

    def own_only(self, color: RGB, variant: str) -> bool:
        """The colour is the cut's own and clearly not ``variant``'s."""
        near, own = self._near(color)[variant]
        return own < self.tol and near >= config.VARIANT_SEPARATION_DELTA_E

    def verdict(self, regions: list[rg.Region]) -> Verdict | None:
        """The other variant this drawing is painted in, or None when it is the cut's own (or cannot be told)."""
        best: Verdict | None = None
        for variant in self.others:
            other = sum(r.area for r in regions if self.only_in(r.color, variant))
            own = sum(r.area for r in regions if self.own_only(r.color, variant))
            v = Verdict(variant, other, own)
            if other >= self.min_area and v.share >= config.VARIANT_MIN_SHARE and (best is None or other > best.other_area):
                best = v
        return best


def table_for(cut: Cut) -> VariantTable | None:
    """The table for a cut that declares a variant of a palette that has some; None for every other cut (nothing to judge)."""
    if cut.meta.variant is None or len(cut.variants) < 2:
        return None
    return VariantTable(cut)
