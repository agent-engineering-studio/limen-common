"""The open-data record, ``opendata-record/v2``: one shape for every source.

A record is a JSON object valid against ``schema/opendata-record-v2.json``.
It is an ``observation`` (one value at one place and time), a ``fact`` (an
answer already computed), an ``event`` (something that happened: a
landslide, a rainfall event) or a ``layer`` (a map). Every record says its
source, licence, time, place and how far to trust it.

egms-client kept the schema and rainfall-thresholds built the record by hand,
with nothing to check it. Here there is one of each:

- typed records to build one: :class:`Observation`, :class:`Fact`,
  :class:`Event`, :class:`Layer`, with :class:`Source`, :class:`MadeBy`,
  :class:`Time`, :class:`Trust` and the values :class:`Quantity`,
  :class:`Flag`, :class:`Category`. ``to_dict()`` gives the JSON object;
- :func:`problems` and :func:`validate` to check one, whoever wrote it;
- :func:`read` and :func:`from_csv` to load records from a file.

Some rules a JSON Schema cannot say. :func:`problems` checks them too:

* not measured is ``null``, never 0 or NaN;
* a signed property (a velocity, a displacement) says what its sign means;
* the time window does not end before it starts, and an instant has a zone;
* nothing is an alert or a risk;
* a date said to be an interval covers more than one day, ``days`` is the
  days from ``first`` to ``last``, and a place that is absent has no accuracy.

Checking needs the extra ``[record]`` (``jsonschema``); building does not.
"""

from __future__ import annotations

import csv
import io
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any, ClassVar, Literal

from limen_common.geo import BBox, Point
from limen_common.reliability import Level, Reliability

__all__ = [
    "CSV_COLUMNS",
    "CSV_OPTIONAL",
    "NOT_A_RECORD",
    "NOT_MEASURED",
    "SCHEMA",
    "SIGNED",
    "Category",
    "Event",
    "Fact",
    "Flag",
    "Layer",
    "MadeBy",
    "Observation",
    "Quantity",
    "Record",
    "RecordError",
    "Source",
    "Time",
    "Trust",
    "from_csv",
    "geometry",
    "problems",
    "read",
    "schema",
    "validate",
]

SCHEMA = "opendata-record/v2"
_SCHEMA_FILE = "schema/opendata-record-v2.json"

#: The reason a source gives when a place has no measurement.
NOT_MEASURED = "not_measured"

#: Properties whose sign carries meaning: they need ``meaning``.
SIGNED = frozenset({"velocity", "displacement", "acceleration", "tilt", "water_level_change"})

#: Words a record may not use as a name: a record is a measurement, not a warning.
NOT_A_RECORD = ("alert", "alarm", "warning", "risk", "allerta", "allarme", "rischio")

# Building a record.


@dataclass(frozen=True, slots=True, kw_only=True)
class Source:
    """Where the data come from, under which licence, and how to credit them."""

    name: str
    licence: str
    url: str | None = None
    attribution: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "name": self.name,
                "url": self.url,
                "licence": self.licence,
                "attribution": self.attribution,
            }
        )


@dataclass(frozen=True, slots=True)
class MadeBy:
    """The program that wrote the record, and its version."""

    name: str
    version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({"name": self.name, "version": self.version})


@dataclass(frozen=True, slots=True, kw_only=True)
class Time:
    """An instant, a window of days, or both. Build it with the class methods."""

    instant: str | None = None
    convention: str | None = None
    first: str | None = None
    last: str | None = None
    exact: bool | None = None
    precision: Literal["hour", "day", "interval"] | None = None
    days: int | None = None
    local_time: str | None = None

    @classmethod
    def at(cls, moment: datetime) -> Time:
        """One instant, in UTC. A time with no zone is refused: it is ambiguous."""
        return cls(instant=_utc(moment))

    @classmethod
    def window(
        cls, first: date | datetime | str, last: date | datetime | str, *, exact: bool = True
    ) -> Time:
        """From ``first`` to ``last``. ``exact=False`` when the dates are a name, not data.

        A :class:`~datetime.datetime` is written in UTC, to the second; a
        :class:`~datetime.date` as a day.
        """
        return cls(first=_day_or_time(first), last=_day_or_time(last), exact=exact)

    @classmethod
    def day(
        cls, day: date, *, instant: datetime | None = None, convention: str | None = None
    ) -> Time:
        """A date known to the day, with the instant to use for it if there is one."""
        return cls(
            first=day.isoformat(),
            last=day.isoformat(),
            exact=True,
            precision="day",
            days=1,
            instant=None if instant is None else _utc(instant),
            convention=convention,
        )

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "instant": self.instant,
                "convention": self.convention,
                "first": self.first,
                "last": self.last,
                "exact": self.exact,
                "precision": self.precision,
                "days": self.days,
                "local_time": self.local_time,
            }
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Trust:
    """How far to trust the record, and how that was decided (``method``)."""

    method: str
    score: float | None = None
    reliable: bool | None = None
    reasons: tuple[str, ...] = ()

    @classmethod
    def of(cls, reliability: Reliability, method: str) -> Trust:
        """From a :class:`~limen_common.Reliability`: reliable from the level "good".

        Not measured gives the reason ``not_measured`` first, so that
        :func:`problems` asks every value to be null.
        """
        if not reliability.measured:
            return cls(
                method=method,
                score=None,
                reliable=None,
                reasons=(NOT_MEASURED, *reliability.reasons),
            )
        return cls(
            method=method,
            score=reliability.score,
            reliable=reliability.level is Level.GOOD,
            reasons=reliability.reasons,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"method": self.method}
        if self.score is not None:
            out["score"] = self.score
        if self.reliable is not None:
            out["reliable"] = self.reliable
        out["reasons"] = list(self.reasons)
        return out


@dataclass(frozen=True, slots=True)
class Quantity:
    """A number with its unit (UCUM: ``mm``, ``mm/h``, ``mm/a``, ``1``). ``None``: not measured."""

    value: float | None
    unit: str
    meaning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {"value": self.value, "unit": self.unit, "meaning": self.meaning}, keep=("value",)
        )


@dataclass(frozen=True, slots=True)
class Flag:
    """Yes or no. ``None``: not known, never ``False`` in its place."""

    value: bool | None
    meaning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({"value": self.value, "meaning": self.meaning}, keep=("value",))


@dataclass(frozen=True, slots=True)
class Category:
    """A code or a word, with the scheme it belongs to (``"ISTAT region code"``)."""

    value: str | int | None
    scheme: str
    label: str | None = None
    meaning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "value": self.value,
                "scheme": self.scheme,
                "label": self.label,
                "meaning": self.meaning,
            },
            keep=("value",),
        )


Value = Quantity | Flag | Category
Where = Point | BBox | Mapping[str, Any] | None


def geometry(where: Where) -> dict[str, Any] | None:
    """A place as GeoJSON: a :class:`Point`, a :class:`BBox` (a polygon) or a mapping as it is."""
    if where is None:
        return None
    if isinstance(where, Point):
        return {"type": "Point", "coordinates": [where.lon, where.lat]}
    if isinstance(where, BBox):
        w, s, e, n = where
        return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
    return dict(where)


@dataclass(frozen=True, slots=True, kw_only=True)
class _Base:
    kind: ClassVar[str]

    source: Source
    made_by: MadeBy
    time: Time | None
    where: Where
    reliability: Trust | None
    where_accuracy_m: float | None = None
    id: str | None = None
    label: str | Mapping[str, str] | None = None
    thing: str | None = None
    notes: tuple[str, ...] = ()

    def _envelope(self) -> dict[str, Any]:
        out: dict[str, Any] = {"schema": SCHEMA, "kind": self.kind}
        if self.id is not None:
            out["id"] = self.id
        out |= {
            "source": self.source.to_dict(),
            "made_by": self.made_by.to_dict(),
            "time": None if self.time is None else self.time.to_dict(),
            "where": geometry(self.where),
            "reliability": None if self.reliability is None else self.reliability.to_dict(),
        }
        if self.where_accuracy_m is not None:
            out["where_accuracy_m"] = self.where_accuracy_m
        if self.label is not None:
            out["label"] = self.label if isinstance(self.label, str) else dict(self.label)
        if self.thing is not None:
            out["thing"] = self.thing
        return out

    def _tail(self, out: dict[str, Any]) -> dict[str, Any]:
        if self.notes:
            out["notes"] = list(self.notes)
        return out

    def check(self) -> dict[str, Any]:
        """The record as a dict, validated: :class:`RecordError` if it is not valid."""
        return validate(self.to_dict())

    def to_dict(self) -> dict[str, Any]:  # pragma: no cover - every kind overrides it
        raise NotImplementedError


@dataclass(frozen=True, slots=True, kw_only=True)
class Observation(_Base):
    """One value at one place and time. ``value=None``: not measured."""

    kind: ClassVar[str] = "observation"

    property: str
    value: float | None
    unit: str
    meaning: str | None = None
    quality: tuple[str, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        out = self._envelope() | {"property": self.property, "value": self.value, "unit": self.unit}
        if self.meaning is not None:
            out["meaning"] = self.meaning
        if self.quality is not None:
            out["quality"] = {"flags": list(self.quality)}
        return self._tail(out)


@dataclass(frozen=True, slots=True, kw_only=True)
class Fact(_Base):
    """An answer already computed: the question, the named values, the one to show first."""

    kind: ClassVar[str] = "fact"

    question: str
    values: Mapping[str, Value]
    headline: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out = self._envelope() | {"question": self.question}
        if self.headline is not None:
            out["headline"] = self.headline
        out["values"] = {k: v.to_dict() for k, v in self.values.items()}
        return self._tail(out)


@dataclass(frozen=True, slots=True, kw_only=True)
class Event(_Base):
    """Something that happened (``event="landslide"``), with what is known of it."""

    kind: ClassVar[str] = "event"

    event: str
    values: Mapping[str, Value] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out = self._envelope() | {"event": self.event}
        if self.values:
            out["values"] = {k: v.to_dict() for k, v in self.values.items()}
        return self._tail(out)


@dataclass(frozen=True, slots=True, kw_only=True)
class Layer(_Base):
    """A map: where to download it, its media type, and what its no-data value means."""

    kind: ClassVar[str] = "layer"

    property: str
    unit: str
    href: str
    media_type: str
    no_data: str
    meaning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out = self._envelope() | {"property": self.property, "unit": self.unit}
        if self.meaning is not None:
            out["meaning"] = self.meaning
        out |= {"href": self.href, "media_type": self.media_type, "no_data": self.no_data}
        return self._tail(out)


Record = Observation | Fact | Event | Layer


# Checking a record.


class RecordError(ValueError):
    """A record is not valid against opendata-record/v2. ``problems`` says why."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@cache
def schema() -> dict[str, Any]:
    """The JSON Schema of ``opendata-record/v2``."""
    text = files("limen_common").joinpath(_SCHEMA_FILE).read_text("utf-8")
    loaded: dict[str, Any] = json.loads(text)
    return loaded


@cache
def _validator() -> Any:
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover - depends on the extra
        raise ImportError(
            "checking records needs jsonschema: pip install 'limen-common[record]'"
        ) from exc
    return Draft202012Validator(schema())


def problems(record: Any) -> list[str]:
    """Everything wrong with one record, as short sentences; empty if it is valid.

    ``record`` is a dict, or one of the typed records.
    """
    if isinstance(record, _Base):
        record = record.to_dict()
    if not isinstance(record, dict):
        return ["record: a record is a JSON object"]
    if "schema" in record and record["schema"] != SCHEMA:
        return [f"schema: {record['schema']!r} is not {SCHEMA!r}"]
    found = _schema_errors(record)
    if any(f.startswith(("schema:", "kind:")) for f in found):
        return found
    for rule in (_fields, _numbers, _sign, _not_measured, _time, _names, _headline, _width):
        found += rule(record)
    return found


def validate(record: Any) -> dict[str, Any]:
    """The record as a dict if it is valid; :class:`RecordError` if not."""
    if isinstance(record, _Base):
        record = record.to_dict()
    found = problems(record)
    if found:
        raise RecordError(found)
    return dict(record)


def read(path: str | Path) -> list[dict[str, Any]]:
    """The records in a file: one object, a list of objects, JSON Lines (``.jsonl``) or CSV.

    Every record is validated; a file with an invalid one raises
    :class:`RecordError`, with the position of the record in the file (for
    a CSV, its line).
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix == ".csv":
        items = from_csv(text, made_by=path.name)
        where = [f"line {i + 2}" for i in range(len(items))]
    else:
        if path.suffix == ".jsonl":
            loaded: Any = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            loaded = json.loads(text)
        items = loaded if isinstance(loaded, list) else [loaded]
        where = [f"#{i}" for i in range(len(items))]
    found = [
        f"{path.name} {w}: {p}"
        for w, item in zip(where, items, strict=True)
        for p in problems(item)
    ]
    if found:
        raise RecordError(found)
    return items


#: The columns of the CSV template, in Italian and in English.
CSV_COLUMNS = {
    "tempo": "time",
    "lon": "lon",
    "lat": "lat",
    "grandezza": "property",
    "valore": "value",
    "unità": "unit",
    "fonte": "source",
    "licenza": "licence",
}
#: Columns a CSV may add: what the sign means, the sensor, a name for people.
CSV_OPTIONAL = {"significato": "meaning", "sensore": "thing", "etichetta": "label"}


def from_csv(text: str, *, made_by: str) -> list[dict[str, Any]]:
    """Observations from a CSV with the columns of the template, one per line.

    The columns are ``tempo, lon, lat, grandezza, valore, unità, fonte,
    licenza`` (or ``time, lon, lat, property, value, unit, source,
    licence``), and optionally ``significato``, ``sensore``, ``etichetta``.
    The separator may be a comma or a semicolon, and a decimal a comma, as
    a spreadsheet saves it. An empty ``valore`` is not measured: ``null``.
    ``tempo`` is a date (a day) or a date and time with its time zone.
    The records are not validated here: :func:`read` does it.
    """
    try:
        dialect: Any = csv.Sniffer().sniff(text.split("\n", 1)[0], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    english = {v: v for v in (*CSV_COLUMNS.values(), *CSV_OPTIONAL.values())}
    names = {**CSV_COLUMNS, **CSV_OPTIONAL, **english, "unita": "unit"}
    header = [h.strip().lower() for h in (rows[0].keys() if rows else [])]
    missing = set(CSV_COLUMNS.values()) - {names.get(h) for h in header}
    if not rows or missing:
        raise RecordError(
            [f"csv: the columns {', '.join(sorted(missing or CSV_COLUMNS.values()))} are missing"]
        )
    out = []
    for row in rows:
        cell = {
            names[k.strip().lower()]: (v or "").strip()
            for k, v in row.items()
            if k and k.strip().lower() in names
        }
        record: dict[str, Any] = {
            "schema": SCHEMA,
            "kind": "observation",
            "source": {"name": cell["source"], "licence": cell["licence"]},
            "made_by": {"name": made_by},
            "time": _csv_time(cell["time"]),
            "where": {
                "type": "Point",
                "coordinates": [_csv_number(cell["lon"]), _csv_number(cell["lat"])],
            },
            "reliability": None,
            "property": cell["property"],
            "value": _csv_number(cell["value"]) if cell["value"] else None,
            "unit": cell["unit"],
        }
        for key in ("meaning", "thing", "label"):
            if cell.get(key):
                record[key] = cell[key]
        out.append(record)
    return out


def _csv_number(text: str) -> float | str:
    try:
        if text.count(",") == 1 and "." not in text:
            return float(text.replace(",", "."))
        return float(text)
    except ValueError:
        return text  # the schema says it is not a number


def _csv_time(text: str) -> dict[str, Any]:
    if len(text) == 10:
        return {"first": text, "last": text, "exact": True}
    return {"instant": text.replace(" ", "T", 1)}


def _schema_errors(record: dict[str, Any]) -> list[str]:
    found = []
    for error in _validator().iter_errors(record):
        for e in _closest(error):
            place = "/".join(str(p) for p in e.absolute_path) or "record"
            # A field of another kind: jsonschema loses its name, so _fields says it.
            if not e.message.startswith("False schema"):
                found.append(f"{place}: {e.message}")
    return found


def _closest(error: Any) -> list[Any]:
    """The errors of the branch the record meant, when a oneOf (time, where) fails."""
    if not error.context:
        return [error]
    branches: dict[Any, list[Any]] = {}
    for e in error.context:
        branches.setdefault(e.schema_path[0], []).append(e)

    def other_shape(errors: list[Any]) -> bool:
        return any(
            (e.validator == "type" and not e.relative_path)
            or (e.validator == "const" and list(e.relative_path) == ["type"])
            or (e.validator == "additionalProperties" and not e.relative_path)
            for e in errors
        )

    meant = [errs for errs in branches.values() if not other_shape(errs)]
    return min(meant, key=len) if meant else [error]


@cache
def _forbidden() -> dict[str, tuple[str, ...]]:
    """The fields each kind may not have, read from the schema's ``allOf``."""
    out = {}
    for rule in schema()["allOf"]:
        kind = rule["if"]["properties"]["kind"]["const"]
        props = rule["then"]["properties"]
        out[kind] = tuple(sorted(name for name, sub in props.items() if sub is False))
    return out


def _fields(record: dict[str, Any]) -> list[str]:
    """The fields of another kind: the schema says only "False schema", without the name."""
    kind = str(record.get("kind"))
    return [
        f"{name}: not part of a record of kind {kind}"
        for name in _forbidden().get(kind, ())
        if name in record
    ]


def _quantities(record: dict[str, Any]) -> list[tuple[str, Any]]:
    if isinstance(record.get("values"), dict):
        return [
            (f"values/{name}", q.get("value"))
            for name, q in record["values"].items()
            if isinstance(q, dict)
        ]
    return [("value", record["value"])] if "value" in record else []


def _numbers(record: dict[str, Any]) -> list[str]:
    return [
        f"{name}: {value} is not a value; write null when it is not measured"
        for name, value in _quantities(record)
        if isinstance(value, float) and not math.isfinite(value)
    ]


def _sign(record: dict[str, Any]) -> list[str]:
    prop = record.get("property")
    if prop in SIGNED and not record.get("meaning"):
        return [f"meaning: a {prop} has a sign; say what it means, e.g. 'positive = up'"]
    return []


def _not_measured(record: dict[str, Any]) -> list[str]:
    reliability = record.get("reliability")
    reasons = reliability.get("reasons", []) if isinstance(reliability, dict) else []
    if NOT_MEASURED not in reasons:
        return []
    return [
        f"{name}: the source says {NOT_MEASURED}, so the value is null, not {value}"
        for name, value in _quantities(record)
        if value is not None
    ]


def _time(record: dict[str, Any]) -> list[str]:
    time = record.get("time")
    if not isinstance(time, dict):
        return []
    if "instant" in time:
        try:
            moment = datetime.fromisoformat(str(time["instant"]))
        except ValueError:
            return [f"time/instant: {time['instant']!r} is not an ISO 8601 date and time"]
        if not moment.tzinfo:
            return ["time/instant: give the time zone (use UTC)"]
        if "first" not in time:
            return []
    try:
        first, last = _moment(time.get("first")), _moment(time.get("last"))
    except ValueError:
        return ["time: first and last are ISO 8601 dates"]
    if isinstance(first, datetime) and isinstance(last, datetime) and first.tzinfo and last.tzinfo:
        before = last < first  # two instants: compare them, zones and all
    else:
        before = _as_date(last) < _as_date(first)
    end, start = time.get("last"), time.get("first")
    return [f"time: the window ends ({end}) before it starts ({start})"] if before else []


def _moment(text: Any) -> date | datetime:
    """A date (``2026-10-10``) or a date and time, as written in a window."""
    text = str(text)
    return datetime.fromisoformat(text) if len(text) > 10 else date.fromisoformat(text)


def _as_date(value: date | datetime) -> date:
    return value.date() if isinstance(value, datetime) else value


def _names(record: dict[str, Any]) -> list[str]:
    names = [str(record.get("property", "")), str(record.get("event", ""))]
    if isinstance(record.get("values"), dict):
        names += list(record["values"])
    return [
        f"{name}: a record is a measurement, not a warning; '{word}' is not allowed"
        for name in names
        for word in NOT_A_RECORD
        if word in name.lower()
    ]


def _headline(record: dict[str, Any]) -> list[str]:
    headline, values = record.get("headline"), record.get("values")
    if headline is None or not isinstance(values, dict) or headline in values:
        return []
    return [f"headline: {headline!r} is not one of the values ({', '.join(values)})"]


def _width(record: dict[str, Any]) -> list[str]:
    """How wide the date and the place are, said without contradiction."""
    found = []
    if record.get("where") is None:
        if record.get("kind") not in ("fact", "event"):
            found.append(f"where: a record of kind {record.get('kind')} has a place")
        if record.get("where_accuracy_m") is not None:
            found.append("where_accuracy_m: there is no place, so no accuracy: write null")
    time = record.get("time")
    if not isinstance(time, dict):
        return found
    precision, days = time.get("precision"), time.get("days")
    span: int | None
    try:
        first = date.fromisoformat(str(time.get("first"))[:10])
        span = (date.fromisoformat(str(time.get("last"))[:10]) - first).days + 1
    except ValueError:
        span = None
    if precision == "interval" and (span == 1 or days == 1):
        found.append("time/precision: an interval covers more than one day")
    if precision in ("hour", "day") and ((span or 1) > 1 or (days or 1) > 1):
        found.append(f"time/precision: a date known to the {precision} covers one day")
    if days is not None and span is not None and span >= 1 and days != span:
        found.append(f"time/days: {days}, but first to last are {span} days")
    if precision == "hour" and "local_time" not in time and "convention" in time:
        found.append("time/precision: known to the hour, so the instant is not a convention")
    return found


def _drop_none(d: dict[str, Any], keep: tuple[str, ...] = ()) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None or k in keep}


def _utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("a time with no zone is ambiguous: give it one (use UTC)")
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _day_or_time(value: date | datetime | str) -> str:
    if isinstance(value, datetime):
        return _utc(value)
    if isinstance(value, date):
        return value.isoformat()
    return value
