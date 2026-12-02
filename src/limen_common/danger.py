"""The fire danger class of an FWI, as EFFIS maps it.

Written once here: fwi-chain and effis-client each had a copy, with the same
boundaries and different spelling ("very high" and "Very High").

The European Forest Fire Information System colours its fire danger maps in
six classes, the same for every country. The boundaries are the ones EFFIS
publishes in its technical background, "Fire danger forecast"
(https://forest-fire.emergency.copernicus.eu/about-effis/technical-background/fire-danger-forecast);
"very extreme" was added in June 2021. The labels here are lower case, as in
fwi-chain.

A class is a convention about a number, not a measurement: the same FWI is an
ordinary summer day in one place and a rare one in another. Classes fitted on
Italian fires belong in the caller, next to the fires they were fitted on.
"""

from __future__ import annotations

import math

__all__ = ["EFFIS_FWI_CLASSES", "effis_class"]

EFFIS_FWI_CLASSES: tuple[tuple[float, str], ...] = (
    (0.0, "low"),
    (11.2, "moderate"),
    (21.3, "high"),
    (38.0, "very high"),
    (50.0, "extreme"),
    (70.0, "very extreme"),
)
"""Each class with the FWI it starts at, lowest first."""


def effis_class(fwi: float | None) -> str | None:
    """The EFFIS fire danger class of ``fwi``, or ``None`` if it was not measured.

    A boundary belongs to the class above it: 11.2 is "moderate".

    Raises ``ValueError`` for a negative, infinite or ``NaN`` FWI: those are
    errors upstream, not missing values.
    """
    if fwi is None:
        return None
    if not math.isfinite(fwi) or fwi < 0.0:
        raise ValueError(f"an FWI is a finite number from 0 up, got {fwi}")
    name = EFFIS_FWI_CLASSES[0][1]
    for lower, label in EFFIS_FWI_CLASSES:
        if fwi >= lower:
            name = label
    return name
