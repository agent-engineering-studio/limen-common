# limen-common

Shared building blocks for the Limen libraries.

Every library of the Limen family wrote its own retry loop, data folder,
bounding box, quantile and reliability score, each a little different: six
retry loops that disagree on whether a 500 is worth another try, six bounding
boxes, three ways to take a percentile, four scales for "how far to trust
this". `limen-common` holds one of each, so the libraries agree.

| Module | What | Replaces |
|---|---|---|
| `limen_common.http` (extra `[http]`) | `RetryPolicy`, `send` (async), `send_sync`: 429/5xx and transport errors retried with exponential backoff, `Retry-After` honoured, everything else returned as it is | the retry loops of dpc-radar, egms-client, ingv-shakemap, copernicus-ems, firms-client, imageserver-export; none in effis-client |
| `limen_common.paths` | `data_dir(lib)`: the argument, then `<LIB>_DATA_DIR`, then `$DATA_ROOT/<lib>`, then `./data/<lib>`; `atomic_write` through `.part` and a rename | each library's own folder rule and `.part` writes |
| `limen_common.geo` | `Point` and `BBox`, longitude first and range-checked; `ITALY`; `haversine_m`; `BBox.around` | six `BBox` types, `(lon, lat)` tuples and `Node`s, three haversines |
| `limen_common.stats` | `quantile`, `quantiles`, `rank`: linear interpolation (numpy/R type 7) by default, nearest rank by name; `None` and `NaN` left out | nearest rank (effis-client), linear (fwi-chain), the ad hoc ones |
| `limen_common.danger` | the EFFIS FWI classes and `effis_class` | the copies in fwi-chain and effis-client ("very high" vs "Very High") |
| `limen_common.reliability` | `Reliability(measured, score, reasons)`, its `level` (none, poor, fair, good) and `weakest(*parts)` | dpc-radar's score, glofas-ewds' word, rainfall-thresholds' interval, egms-client's thresholds |

## The convention

**`None` means "not measured".** It is never zero, never `NaN`, never a
neutral 0.5. A radar outage, a cell with no InSAR pixel, a region with no
dated landslide are not dry weather, still ground or a safe slope: a function
that cannot answer says so, and `Reliability.not_measured(...)` says why.

**Nothing reads the clock.** A function that needs "today" takes it.

**Longitude first**, as GeoJSON: `Point(lon, lat)`, `BBox(west, south, east, north)`.
`Point.from_lat_lon` and `BBox.lat_lon()` are there for the services that put
latitude first.

## Install

```bash
uv add "limen-common[http]"      # with the retry policy
uv add limen-common              # the rest has no dependency
```

## Examples

```python
import httpx
from limen_common import Point, Reliability, data_dir, quantile, weakest
from limen_common.http import RetryPolicy, send

folder = data_dir("dpc-radar")  # $DATA_ROOT/dpc-radar
sarno = Point.of(14.62, 40.81)

async with httpx.AsyncClient() as client:
    response = await send(client, "GET", url, policy=RetryPolicy(retries=4))

p95 = quantile([12.0, None, 30.5, 8.1], 0.95)  # None is left out

answer = weakest(
    Reliability.of(0.8, "radar visible from two sites"),
    Reliability.not_measured("no rain gauge within 20 km"),
)
answer.measured  # False: one part was not measured
```

## Moving a library onto it

One library at a time, behaviour first: replace its own helper with the one
here, keep its public names as thin aliases for one minor release, and note any
change of behaviour (a status now retried, a quantile method) in its CHANGELOG.
The issues "Adopt limen-common" in each repository track it.

## Not here yet

The open-data record (`opendata-record/v2`) with schema validation, and the
answer checker (`facts`, `check`, `ANSWER_RULES`, `build_llms`) copied in every
library with diverging signatures: they come next, once their signatures are
agreed.

## Licence

Apache-2.0.
