from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from limen_common import BBox, Point, Reliability
from limen_common.record import (
    SCHEMA,
    Category,
    Event,
    Fact,
    Flag,
    Layer,
    MadeBy,
    Observation,
    Quantity,
    RecordError,
    Source,
    Time,
    Trust,
    from_csv,
    geometry,
    problems,
    read,
    schema,
    validate,
)

SOURCE = Source(
    name="DPC radar", licence="CC BY-SA 4.0", url="https://radar.protezionecivile.gov.it"
)
MADE_BY = MadeBy("dpc-radar", "1.2.0")
NOON = datetime(2026, 10, 10, 12, tzinfo=UTC)


def observation(**changes: Any) -> dict[str, Any]:
    record = Observation(
        source=SOURCE,
        made_by=MADE_BY,
        time=Time.at(NOON),
        where=Point(11.25, 43.77),
        reliability=Trust(method="radar visibility", score=0.8, reliable=True),
        property="rainfall",
        value=12.5,
        unit="mm",
    ).to_dict()
    record.update(changes)
    return record


def test_schema_is_v2() -> None:
    assert schema()["title"] == SCHEMA == "opendata-record/v2"


def test_observation_round_trip() -> None:
    record = observation()
    assert record["schema"] == SCHEMA
    assert record["where"] == {"type": "Point", "coordinates": [11.25, 43.77]}
    assert record["time"] == {"instant": "2026-10-10T12:00:00Z"}
    assert problems(record) == []
    assert validate(record) == record


def test_typed_record_validates_and_check() -> None:
    obs = Observation(
        source=SOURCE,
        made_by=MadeBy("x"),
        time=Time.window(date(2026, 1, 1), date(2026, 1, 2)),
        where=Point(10, 45),
        reliability=None,
        property="velocity",
        value=-4.0,
        unit="mm/a",
        meaning="vertical; positive = up",
        quality=("ok",),
        thing="station-1",
        label={"it": "Velocità", "en": "Velocity"},
        id="x:1",
        notes=("a note",),
        where_accuracy_m=50.0,
    )
    assert problems(obs) == []
    record = obs.check()
    assert record["quality"] == {"flags": ["ok"]}
    assert record["label"] == {"it": "Velocità", "en": "Velocity"}
    assert record["notes"] == ["a note"]


def test_fact_with_every_value_kind() -> None:
    fact = Fact(
        source=SOURCE,
        made_by=MADE_BY,
        time=Time.window(NOON - timedelta(hours=3), NOON),
        where=None,
        reliability=Trust.of(Reliability.of(0.5, "far from the radar"), "radar visibility"),
        question="How much rain fell?",
        headline="total",
        values={
            "total": Quantity(12.5, "mm"),
            "measured": Flag(True, meaning="every hour was measured"),
            "region": Category(16, "ISTAT region code", label="Puglia"),
        },
        label="Rain",
    )
    record = fact.check()
    assert record["time"]["first"] == "2026-10-10T09:00:00Z"
    assert record["reliability"] == {
        "method": "radar visibility",
        "score": 0.5,
        "reliable": False,
        "reasons": ["far from the radar"],
    }
    assert record["values"]["region"] == {
        "value": 16,
        "scheme": "ISTAT region code",
        "label": "Puglia",
    }


def test_trust_not_measured_forces_null_values() -> None:
    trust = Trust.of(Reliability.not_measured("radar outage"), "radar visibility")
    assert trust.reasons == ("not_measured", "radar outage")
    fact = Fact(
        source=SOURCE,
        made_by=MADE_BY,
        time=None,
        where=None,
        reliability=trust,
        question="Rain?",
        values={"total": Quantity(0.0, "mm")},
    )
    assert problems(fact) == [
        "values/total: the source says not_measured, so the value is null, not 0.0"
    ]
    good = Fact(
        source=SOURCE,
        made_by=MADE_BY,
        time=None,
        where=None,
        reliability=trust,
        question="Rain?",
        values={"total": Quantity(None, "mm")},
    )
    assert problems(good) == []


def test_event_and_layer() -> None:
    event = Event(
        source=SOURCE,
        made_by=MADE_BY,
        time=Time.day(
            date(2026, 10, 10),
            instant=datetime(2026, 10, 10, 22, tzinfo=UTC),
            convention="end of the day, Europe/Rome",
        ),
        where=None,
        reliability=None,
        event="landslide",
        values={"movement": Category(0, "IFFI movement type")},
    )
    assert problems(event) == []
    bare = Event(
        source=SOURCE,
        made_by=MADE_BY,
        time=None,
        where=Point(15, 40),
        reliability=None,
        event="landslide",
    )
    assert "values" not in bare.to_dict()
    assert problems(bare) == []
    layer = Layer(
        source=SOURCE,
        made_by=MADE_BY,
        time=Time.at(NOON),
        where=BBox(6.6, 35.4, 18.6, 47.1),
        reliability=None,
        property="rainfall",
        unit="mm",
        href="https://x/a.tif",
        media_type="image/tiff; application=geotiff",
        no_data="not measured",
        meaning="total",
    )
    record = layer.check()
    assert record["where"]["type"] == "Polygon"
    assert record["where"]["coordinates"][0][0] == record["where"]["coordinates"][0][-1]


def test_geometry_passes_mappings_through() -> None:
    assert geometry(None) is None
    assert geometry({"type": "Point", "coordinates": [1, 2]}) == {
        "type": "Point",
        "coordinates": [1, 2],
    }


def test_time_refuses_a_naive_datetime() -> None:
    with pytest.raises(ValueError, match="no zone"):
        Time.at(datetime(2026, 1, 1))
    rome = timezone(timedelta(hours=2))
    assert Time.at(datetime(2026, 1, 1, 2, tzinfo=rome)).instant == "2026-01-01T00:00:00Z"
    assert Time.window("2026-01-01", "2026-01-31", exact=False).exact is False


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"value": float("nan")}, "value: nan is not a value; write null when it is not measured"),
        ({"property": "velocity"}, "meaning: a velocity has a sign"),
        ({"property": "flood_risk"}, "flood_risk: a record is a measurement, not a warning"),
        ({"time": {"instant": "2026-10-10T12:00:00"}}, "time/instant: give the time zone"),
        (
            {"time": {"first": "2026-10-10", "last": "2026-10-01", "exact": True}},
            "time: the window ends (2026-10-01) before it starts (2026-10-10)",
        ),
        ({"question": "Why?"}, "question: not part of a record of kind observation"),
        ({"where": None}, "where:"),
        (
            {"reliability": {"method": "m", "reasons": ["not_measured"]}},
            "value: the source says not_measured, so the value is null, not 12.5",
        ),
    ],
)
def test_problems_rules(changes: dict[str, Any], expected: str) -> None:
    found = problems(observation(**changes))
    assert any(f.startswith(expected) for f in found), found


def test_problems_on_bad_shapes() -> None:
    assert problems([]) == ["record: a record is a JSON object"]
    assert problems({"schema": "opendata-record/v1"}) == [
        "schema: 'opendata-record/v1' is not 'opendata-record/v2'"
    ]
    assert any(p.startswith("kind:") for p in problems(observation(kind="warning")))
    bad_time = problems(observation(time={"instant": "yesterday"}))
    assert any("time/instant" in p for p in bad_time)
    assert problems(observation(time={"first": "x", "last": "y", "exact": True})) != []


def test_width_rules() -> None:
    base = observation()
    del base["value"], base["unit"], base["property"]
    event = base | {"kind": "event", "event": "landslide", "where": None, "where_accuracy_m": 30}
    assert "where_accuracy_m: there is no place, so no accuracy: write null" in problems(event)
    interval = event | {
        "where_accuracy_m": None,
        "time": {
            "first": "2026-10-10",
            "last": "2026-10-10",
            "exact": True,
            "precision": "interval",
            "days": 1,
        },
    }
    assert "time/precision: an interval covers more than one day" in problems(interval)
    day = interval | {
        "time": {
            "first": "2026-10-10",
            "last": "2026-10-12",
            "exact": True,
            "precision": "day",
            "days": 2,
        }
    }
    found = problems(day)
    assert "time/precision: a date known to the day covers one day" in found
    assert "time/days: 2, but first to last are 3 days" in found
    hour = interval | {
        "time": {
            "first": "2026-10-10",
            "last": "2026-10-10",
            "exact": True,
            "precision": "hour",
            "days": 1,
            "instant": "2026-10-10T12:00:00Z",
            "convention": "noon",
        }
    }
    assert "time/precision: known to the hour, so the instant is not a convention" in problems(hour)
    odd = interval | {"time": {"first": "nope", "last": "nope", "exact": True}}
    assert problems(odd) != []


def test_headline_must_be_a_value() -> None:
    fact = Fact(
        source=SOURCE,
        made_by=MADE_BY,
        time=None,
        where=None,
        reliability=None,
        question="?",
        headline="ratio",
        values={"total": Quantity(1.0, "mm")},
    )
    assert problems(fact) == ["headline: 'ratio' is not one of the values (total)"]
    with pytest.raises(RecordError) as caught:
        fact.check()
    assert caught.value.problems == problems(fact)


def test_the_example_records_of_the_family_are_valid() -> None:
    folder = Path(__file__).parent / "records"
    files = sorted(folder.glob("*.json"))
    assert files
    for path in files:
        assert read(path), path


def test_read_jsonl_and_errors(tmp_path: Path) -> None:
    good = tmp_path / "a.jsonl"
    good.write_text("\n".join(json.dumps(observation()) for _ in range(2)) + "\n\n")
    assert len(read(good)) == 2
    bad = tmp_path / "b.json"
    bad.write_text(json.dumps([observation(), observation(value=float("inf"))]))
    with pytest.raises(RecordError, match=r"b.json #1: value"):
        read(bad)


CSV = """tempo;lon;lat;grandezza;valore;unità;fonte;licenza;significato;sensore
2026-10-10;11,25;43,77;rainfall;12,5;mm;Comune di X;CC BY 4.0;;pluvio-1
2026-10-10 12:00:00+00:00;11.25;43.77;rainfall;;mm;Comune di X;CC BY 4.0;;
"""


def test_csv(tmp_path: Path) -> None:
    path = tmp_path / "pioggia.csv"
    path.write_text(CSV, encoding="utf-8")
    first, second = read(path)
    assert first["value"] == 12.5 and first["thing"] == "pluvio-1"
    assert first["where"]["coordinates"] == [11.25, 43.77]
    assert first["made_by"] == {"name": "pioggia.csv"}
    assert second["value"] is None
    assert second["time"] == {"instant": "2026-10-10T12:00:00+00:00"}


def test_csv_in_english_and_bad_cells(tmp_path: Path) -> None:
    text = (
        "time,lon,lat,property,value,unit,source,licence\n2026-10-10,x,43.7,rainfall,1.5,mm,S,L\n"
    )
    (record,) = from_csv(text, made_by="m")
    assert record["where"]["coordinates"][0] == "x"
    path = tmp_path / "bad.csv"
    path.write_text(text)
    with pytest.raises(RecordError, match=r"bad\.csv line 2"):
        read(path)


def test_csv_missing_columns() -> None:
    with pytest.raises(RecordError, match="are missing"):
        from_csv("tempo,lon\n2026-10-10,1\n", made_by="m")
    with pytest.raises(RecordError, match="are missing"):
        from_csv("", made_by="m")


def test_a_field_of_another_kind_is_never_dropped() -> None:
    extra = observation(values={"rain": {"value": 12, "unit": "mm"}})
    assert "values: not part of a record of kind observation" in problems(extra)
    with pytest.raises(RecordError):
        validate(extra)


def test_a_window_of_instants_is_ordered_to_the_second() -> None:
    backwards = Time.window("2026-10-10T12:00:00Z", "2026-10-10T09:00:00Z")
    found = problems(observation(time=backwards.to_dict()))
    assert found == [
        "time: the window ends (2026-10-10T09:00:00Z) before it starts (2026-10-10T12:00:00Z)"
    ]
    rome = Time.window("2026-10-10T12:00:00+02:00", "2026-10-10T11:00:00Z")
    assert problems(observation(time=rome.to_dict())) == []
    mixed = {"first": "2026-10-10T12:00:00Z", "last": "2026-10-10", "exact": True}
    assert problems(observation(time=mixed)) == []
