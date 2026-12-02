"""What every library's facts share: how a time is written, how a number is rounded,
and the rules an assistant follows when it answers with them.

Each library writes its answers as facts (plain dicts a model can quote) and
gives the model its ``ANSWER_RULES``. Every library wrote the same pieces
again: a ``stamp`` for times (to the minute in dpc-radar, to the second in
ingv-shakemap), a ``_round`` that kept ``None`` (and in egms-client also
dropped ``-0.0``), and the same five rules in every ``ANSWER_RULES``. Here
they are once:

- :func:`stamp`: a time as the facts write it, ``2026-10-10T06:00Z``, UTC;
- :func:`rounded`: a number to ``digits`` decimals, ``None`` and ``NaN``
  kept as ``None``, never ``-0.0``;
- :data:`ANSWER_RULES`: the rules every library shares;
- :func:`answer_rules`: a library's own ``ANSWER_RULES``: what the data
  are, the shared rules, then the library's own rules.

The libraries join their rules in one prompt (limen-agents does), so the
shared rules are written so that they can be read once for all.
"""

from __future__ import annotations

import math
import textwrap
from datetime import UTC, datetime
from typing import Literal

__all__ = ["ANSWER_RULES", "SHARED_RULES", "answer_rules", "rounded", "stamp"]


def stamp(time: datetime, timespec: Literal["minutes", "seconds"] = "minutes") -> str:
    """A time as the facts write it: UTC, ``2026-10-10T06:00Z`` (or to the second).

    A time with no zone is refused: whose local time would it be?
    """
    if time.tzinfo is None:
        raise ValueError("a time with no zone is ambiguous: give it one (use UTC)")
    pattern = "%Y-%m-%dT%H:%MZ" if timespec == "minutes" else "%Y-%m-%dT%H:%M:%SZ"
    return time.astimezone(UTC).strftime(pattern)


def rounded(value: float | None, digits: int = 1) -> float | None:
    """``value`` to ``digits`` decimals; ``None`` and ``NaN`` give ``None``; never ``-0.0``.

    A velocity of zero has no direction, so it is never written ``-0.0``.
    """
    if value is None or not math.isfinite(value):
        return None
    return round(value, digits) + 0.0


SHARED_RULES: tuple[str, ...] = (
    "Every number you give must come from a result. Do not estimate, round further, add up "
    "or extrapolate numbers yourself.",
    "null means not measured. It is not zero, not dry, not still, not safe: say that it was "
    "not measured, and why when the result says.",
    "Say where each number comes from: its source, and the time of the data (UTC unless a "
    "field says otherwise). Quote the attribution of every result you use.",
    "If a result says it is not reliable, say so with the number.",
    "Nothing here is an alert. The official alerts in Italy are those of the Dipartimento "
    "della Protezione Civile and of the regional civil protection; for danger to people, "
    "point to them and to 112.",
)
"""The rules every library shares, one sentence each."""


def _bullets(rules: tuple[str, ...] | list[str]) -> str:
    return "\n".join(
        textwrap.fill(rule, width=78, initial_indent="- ", subsequent_indent="  ") for rule in rules
    )


ANSWER_RULES = "Rules for whoever answers with these facts:\n\n" + _bullets(SHARED_RULES) + "\n"
"""The shared rules, as the text a model reads."""


def answer_rules(about: str, *rules: str, shared: bool = True) -> str:
    """A library's ``ANSWER_RULES``: what the data are, the shared rules, its own rules.

    ``about`` says in a sentence or two what the data are; ``rules`` are the
    library's own rules, one sentence each (they come after the shared ones).
    ``shared=False`` leaves the shared rules out, for a prompt that already
    has them once.
    """
    if not about.strip():
        raise ValueError("say what the data are: `about` is empty")
    own = [r.strip() for r in rules if r.strip()]
    every = [*(SHARED_RULES if shared else ()), *own]
    head = textwrap.fill(" ".join(about.split()), width=78)
    if not every:
        return head + "\n"
    return f"{head}\n\nRules for whoever answers with these facts:\n\n{_bullets(every)}\n"
