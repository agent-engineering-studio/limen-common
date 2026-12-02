from __future__ import annotations

import math
from pathlib import Path

import pytest

import limen_common
from limen_common import (
    EFFIS_FWI_CLASSES,
    ITALY,
    BBox,
    Level,
    Point,
    Reliability,
    atomic_write,
    data_dir,
    effis_class,
    haversine_m,
    quantile,
    quantiles,
    rank,
    weakest,
)
from limen_common.paths import env_name


def test_version() -> None:
    assert isinstance(limen_common.__version__, str)


# danger


@pytest.mark.parametrize(
    ("fwi", "label"),
    [
        (0.0, "low"),
        (11.19, "low"),
        (11.2, "moderate"),
        (21.3, "high"),
        (38.0, "very high"),
        (50.0, "extreme"),
        (70.0, "very extreme"),
        (250.0, "very extreme"),
    ],
)
def test_effis_class(fwi: float, label: str) -> None:
    assert effis_class(fwi) == label


def test_effis_class_missing_and_errors() -> None:
    assert effis_class(None) is None
    for bad in (-0.1, math.inf, math.nan):
        with pytest.raises(ValueError):
            effis_class(bad)
    assert [lower for lower, _ in EFFIS_FWI_CLASSES] == sorted(
        lower for lower, _ in EFFIS_FWI_CLASSES
    )


# geo


def test_point_checks_and_order() -> None:
    sarno = Point.of(14.62, 40.81)
    assert sarno == Point.from_lat_lon(40.81, 14.62)
    assert sarno.lon == 14.62
    with pytest.raises(ValueError):
        Point.of(40.81, 140.62)  # latitude out of range: a swapped pair
    with pytest.raises(ValueError):
        Point.of(200.0, 0.0)


def test_bbox() -> None:
    box = BBox.of(14.0, 40.0, 15.0, 41.0)
    assert box.contains(Point.of(14.5, 40.5))
    assert box.contains(Point.of(14.0, 41.0))  # the edge is inside
    assert not box.contains(Point.of(16.0, 40.5))
    assert box.lat_lon() == (40.0, 14.0, 41.0, 15.0)
    with pytest.raises(ValueError):
        BBox.of(15.0, 40.0, 14.0, 41.0)
    with pytest.raises(ValueError):
        BBox.of(14.0, 41.0, 15.0, 40.0)
    with pytest.raises(ValueError):
        BBox.of(14.0, 40.0, 15.0, 95.0)


def test_italy_holds_its_corners() -> None:
    for place in (
        Point.of(12.6, 35.5),  # Lampedusa
        Point.of(11.7, 47.09),  # Vetta d'Italia
        Point.of(6.63, 45.0),  # the western Alps
        Point.of(18.52, 40.1),  # Otranto
    ):
        assert ITALY.contains(place), place


def test_haversine_and_around() -> None:
    rome, milan = Point.of(12.4964, 41.9028), Point.of(9.19, 45.4642)
    assert 470_000 < haversine_m(rome, milan) < 485_000
    assert haversine_m(rome, rome) == 0.0
    box = BBox.around(rome, 1000.0)
    north = Point.of(rome.lon, box.north)
    assert haversine_m(rome, north) == pytest.approx(1000.0, rel=1e-6)
    assert box.contains(rome)
    pole = BBox.around(Point.of(0.0, 90.0), 1000.0)
    assert (pole.west, pole.east, pole.north) == (-180.0, 180.0, 90.0)
    with pytest.raises(ValueError):
        BBox.around(rome, -1.0)


# stats


def test_quantile_linear_matches_numpy_type_7() -> None:
    values = [1.0, 2.0, 3.0, 4.0]
    assert quantile(values, 0.5) == 2.5
    assert quantile(values, 0.0) == 1.0
    assert quantile(values, 1.0) == 4.0
    assert quantile(values, 0.25) == pytest.approx(1.75)


def test_quantile_nearest() -> None:
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert quantile(values, 0.5, method="nearest") == 30.0
    assert quantile(values, 0.0, method="nearest") == 10.0
    assert quantile(values, 0.95, method="nearest") == 50.0


def test_quantile_missing_values() -> None:
    assert quantile([None, math.nan, 3.0, 1.0], 0.5) == 2.0
    assert quantile([None, math.nan], 0.5) is None
    assert quantile([], 0.5) is None
    assert quantiles([None], [0.1, 0.9]) == {0.1: None, 0.9: None}
    assert quantiles([1.0, 2.0, 3.0], [0.0, 1.0]) == {0.0: 1.0, 1.0: 3.0}


def test_quantile_errors() -> None:
    with pytest.raises(ValueError):
        quantile([1.0], 1.5)
    with pytest.raises(ValueError):
        quantile([1.0, math.inf], 0.5)
    with pytest.raises(ValueError):
        quantile([1.0], 0.5, method="mad")  # type: ignore[arg-type]


def test_rank() -> None:
    days = [1.0, 2.0, 3.0, 4.0, None]
    assert rank(3.0, days) == 0.75
    assert rank(0.5, days) == 0.0
    assert rank(None, days) is None
    assert rank(math.nan, days) is None
    assert rank(1.0, [None]) is None


# reliability


def test_reliability_levels() -> None:
    assert Reliability.of(0.0).level is Level.POOR
    assert Reliability.of(0.39).level is Level.POOR
    assert Reliability.of(0.4).level is Level.FAIR
    assert Reliability.of(0.7).level is Level.GOOD
    assert Reliability.not_measured("radar off").level is Level.NONE
    assert Reliability.of(0.5, "few stations").as_dict() == {
        "measured": True,
        "score": 0.5,
        "level": "fair",
        "reasons": ["few stations"],
    }


def test_reliability_rejects_inconsistent_states() -> None:
    with pytest.raises(ValueError):
        Reliability(measured=True, score=None)
    with pytest.raises(ValueError):
        Reliability(measured=True, score=math.nan)
    with pytest.raises(ValueError):
        Reliability(measured=True, score=1.2)
    with pytest.raises(ValueError):
        Reliability(measured=False, score=0.3)


def test_weakest() -> None:
    radar = Reliability.of(0.8, "radar visible")
    gauges = Reliability.of(0.3, "two gauges in 20 km")
    joined = weakest(radar, gauges)
    assert joined.score == 0.3
    assert joined.reasons == ("radar visible", "two gauges in 20 km")
    blind = weakest(radar, Reliability.not_measured("no InSAR pixel"))
    assert not blind.measured
    assert blind.score is None
    assert blind.reasons == ("no InSAR pixel",)
    with pytest.raises(ValueError):
        weakest()


# paths


def test_data_dir_order(tmp_path: Path) -> None:
    assert data_dir("dpc-radar", tmp_path) == tmp_path
    env = {"DPC_RADAR_DATA_DIR": "/srv/radar", "DATA_ROOT": "/srv/limen"}
    assert data_dir("dpc-radar", environ=env) == Path("/srv/radar")
    assert data_dir("egms-client", environ=env) == Path("/srv/limen/egms-client")
    assert data_dir("egms-client", environ={}) == Path("data/egms-client")
    assert env_name("dpc-radar") == "DPC_RADAR_DATA_DIR"
    with pytest.raises(ValueError):
        env_name("../etc")


def test_data_dir_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FWI_CHAIN_DATA_DIR", raising=False)
    monkeypatch.setenv("DATA_ROOT", "/srv/limen")
    assert data_dir("fwi-chain") == Path("/srv/limen/fwi-chain")


def test_atomic_write(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b.bin"
    assert atomic_write(target, b"one") == target
    atomic_write(target, b"two")
    assert target.read_bytes() == b"two"
    assert not (tmp_path / "a" / "b.bin.part").exists()


def test_atomic_write_cleans_up_on_failure(tmp_path: Path) -> None:
    target = tmp_path / "x.bin"
    with pytest.raises(TypeError):
        atomic_write(target, "not bytes")  # type: ignore[arg-type]
    assert not target.exists()
    assert not (tmp_path / "x.bin.part").exists()
