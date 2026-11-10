"""The Check interface. Every check is a class with run(cut) -> list[Flag]."""

from __future__ import annotations

from abc import ABC, abstractmethod

from animecheck.schemas import Cut, Flag


class Check(ABC):
    code: str

    @abstractmethod
    def run(self, cut: Cut) -> list[Flag]:
        """Inspect the cut and return flags. Never modifies files."""
