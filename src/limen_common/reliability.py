"""How far to trust a number, on one scale.

dpc-radar gave a 0-1 score, glofas-ewds a word (good, fair, poor),
rainfall-thresholds a Wilson interval, egms-client its own thresholds: four
scales for one question. :class:`Reliability` holds all of them in one shape:

- ``measured``: whether there is a measurement at all. ``False`` is the honest
  answer for a radar outage, a cell with no InSAR pixel, a region with no
  dated landslide; it is not the same as a low score;
- ``score``: 0 (no trust) to 1 (full trust), or ``None`` when not measured;
- ``reasons``: why, in words a person can read and check.

The word (:class:`Level`) is derived from the score with fixed cut-offs, so two
libraries that agree on the score agree on the word.

:func:`weakest` joins the parts of an answer: a chain is as strong as its
weakest link, and a part not measured makes the whole not measured.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

__all__ = ["LEVEL_CUTOFFS", "Level", "Reliability", "weakest"]


class Level(StrEnum):
    """The score in a word."""

    NONE = "none"
    POOR = "poor"
    FAIR = "fair"
    GOOD = "good"


LEVEL_CUTOFFS: tuple[tuple[float, Level], ...] = (
    (0.0, Level.POOR),
    (0.4, Level.FAIR),
    (0.7, Level.GOOD),
)
"""The score each level starts at. A score of exactly 0 is still "poor":
measured and found untrustworthy. "none" is kept for not measured."""


@dataclass(frozen=True, slots=True)
class Reliability:
    """How far to trust one number."""

    measured: bool
    score: float | None
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.measured:
            if self.score is None or not math.isfinite(self.score):
                raise ValueError("a measured reliability needs a finite score")
            if not 0.0 <= self.score <= 1.0:
                raise ValueError(f"a score is between 0 and 1, got {self.score}")
        elif self.score is not None:
            raise ValueError("a reliability that was not measured has no score")

    @classmethod
    def of(cls, score: float, *reasons: str) -> Reliability:
        """A measured reliability."""
        return cls(measured=True, score=score, reasons=reasons)

    @classmethod
    def not_measured(cls, *reasons: str) -> Reliability:
        """Nothing to go on: say why."""
        return cls(measured=False, score=None, reasons=reasons)

    @property
    def level(self) -> Level:
        """The score in a word: "none" when not measured."""
        if self.score is None:
            return Level.NONE
        word = LEVEL_CUTOFFS[0][1]
        for start, name in LEVEL_CUTOFFS:
            if self.score >= start:
                word = name
        return word

    def as_dict(self) -> dict[str, object]:
        """For JSON: the score, the word and the reasons."""
        return {
            "measured": self.measured,
            "score": self.score,
            "level": self.level.value,
            "reasons": list(self.reasons),
        }


def weakest(*parts: Reliability) -> Reliability:
    """The reliability of an answer built from ``parts``.

    Not measured if any part was not measured (with the reasons of those
    parts); otherwise the lowest score, with every reason. Raises
    ``ValueError`` with no parts: an answer from nothing has no reliability.
    """
    if not parts:
        raise ValueError("weakest() needs at least one part")
    missing = [p for p in parts if not p.measured]
    if missing:
        return Reliability.not_measured(*(r for p in missing for r in p.reasons))
    low = min(p.score for p in parts if p.score is not None)
    return Reliability.of(low, *(r for p in parts for r in p.reasons))
