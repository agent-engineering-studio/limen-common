"""Shared building blocks for the Limen libraries.

Each library of the Limen family (dpc-radar, egms-client, effis-client,
firms-client, glofas-ewds, ingv-shakemap, copernicus-ems, imageserver-export,
ispra-idrogeo, rainfall-thresholds, fwi-chain) wrote its own retry loop, data
folder, bounding box, quantile and reliability score, each a little different.
This package holds one of each, so the libraries agree:

- :mod:`limen_common.http`: one retry policy for HTTP (extra ``[http]``);
- :mod:`limen_common.paths`: where a library keeps its data, and writing a file
  so that a crash never leaves half of it;
- :mod:`limen_common.geo`: a point and a box, always longitude first;
- :mod:`limen_common.stats`: one way to take a quantile, with missing values;
- :mod:`limen_common.danger`: the EFFIS fire danger classes, written once;
- :mod:`limen_common.reliability`: how far to trust a number, on one scale;
- :mod:`limen_common.record`: the open-data record ``opendata-record/v2``,
  typed, with its JSON Schema and :func:`~limen_common.record.validate`
  (extra ``[record]`` to check);
- :mod:`limen_common.check`: one answer checker, so a text quotes the facts
  and nothing else;
- :mod:`limen_common.facts`: how facts write a time and round a number, and
  the ``ANSWER_RULES`` every library shares;
- :mod:`limen_common.llms`: ``llms.txt``, ``llms-full.txt`` and the agent
  skill for a library's site (extra ``[llms]`` for the API pages).

The convention behind all of them: ``None`` means "not measured". It is never
zero, never ``NaN`` and never a neutral guess. A function that cannot answer
says so; it does not invent a number.

Nothing here reads the clock: a function that needs "today" takes it.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from limen_common.danger import EFFIS_FWI_CLASSES, effis_class
from limen_common.geo import ITALY, BBox, Point, haversine_m
from limen_common.paths import atomic_write, data_dir
from limen_common.reliability import Level, Reliability, weakest
from limen_common.stats import quantile, quantiles, rank

try:
    __version__ = version("limen-common")
except PackageNotFoundError:  # pragma: no cover - a source checkout without metadata
    __version__ = "0.0.0"

__all__ = [
    "EFFIS_FWI_CLASSES",
    "ITALY",
    "BBox",
    "Level",
    "Point",
    "Reliability",
    "__version__",
    "atomic_write",
    "data_dir",
    "effis_class",
    "haversine_m",
    "quantile",
    "quantiles",
    "rank",
    "weakest",
]
