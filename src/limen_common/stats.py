"""One way to take a quantile, with missing values left out and counted.

The libraries took quantiles three ways: nearest rank (effis-client), linear
interpolation (fwi-chain) and median/MAD (firms-client). Two quantiles of the
same data could differ by method alone. Here the default is linear
interpolation between order statistics, the method numpy, R (type 7) and
fwi-chain use; nearest rank is there by name for the code that relied on it.

``None`` and ``NaN`` are not values: they are left out. With nothing left, the
answer is ``None``, never zero.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Literal

__all__ = ["Method", "quantile", "quantiles", "rank"]

Method = Literal["linear", "nearest"]


def _clean(values: Iterable[float | None]) -> list[float]:
    kept = [float(v) for v in values if v is not None and not math.isnan(v)]
    if any(math.isinf(v) for v in kept):
        raise ValueError("an infinite value is an error upstream, not a measurement")
    return sorted(kept)


def _at(ordered: Sequence[float], q: float, method: Method) -> float:
    if not 0.0 <= q <= 1.0:
        raise ValueError(f"a quantile is between 0 and 1, got {q}")
    n = len(ordered)
    if method == "nearest":
        # The smallest value with at least a share q of the values at or below it.
        k = max(1, math.ceil(q * n))
        return ordered[k - 1]
    if method != "linear":
        raise ValueError(f"method is 'linear' or 'nearest', got {method!r}")
    position = q * (n - 1)
    low = math.floor(position)
    high = min(low + 1, n - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def quantile(
    values: Iterable[float | None], q: float, *, method: Method = "linear"
) -> float | None:
    """The ``q`` quantile (0 to 1) of ``values``, or ``None`` if none was measured."""
    ordered = _clean(values)
    if not ordered:
        return None
    return _at(ordered, q, method)


def quantiles(
    values: Iterable[float | None], qs: Iterable[float], *, method: Method = "linear"
) -> dict[float, float | None]:
    """Several quantiles of the same values, sorting them once."""
    ordered = _clean(values)
    return {q: (_at(ordered, q, method) if ordered else None) for q in qs}


def rank(value: float | None, values: Iterable[float | None]) -> float | None:
    """The share (0 to 1) of ``values`` at or below ``value``.

    ``None`` if ``value`` or every one of ``values`` was not measured. This is
    the "how rare is today" question: a rank of 0.97 means 97% of the
    reference days were at or below it.
    """
    if value is None or math.isnan(value):
        return None
    ordered = _clean(values)
    if not ordered:
        return None
    at_or_below = sum(1 for v in ordered if v <= value)
    return at_or_below / len(ordered)
