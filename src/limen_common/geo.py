"""A point and a box, always longitude first.

The libraries used ``(lon, lat)`` tuples, ``Node`` objects and six different
bounding boxes; some took latitude first. Here a :class:`Point` and a
:class:`BBox` are named tuples in WGS84 degrees, longitude first (the GeoJSON
order), and they check their ranges, so a swapped pair fails at once instead
of landing in the sea.
"""

from __future__ import annotations

import math
from typing import NamedTuple

__all__ = ["EARTH_RADIUS_M", "ITALY", "BBox", "Point", "haversine_m"]

EARTH_RADIUS_M = 6_371_008.8
"""The mean Earth radius (IUGG), in metres."""


def _check_lon(lon: float) -> None:
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"a longitude is between -180 and 180, got {lon}")


def _check_lat(lat: float) -> None:
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"a latitude is between -90 and 90, got {lat}")


class Point(NamedTuple):
    """A place in WGS84 degrees: longitude, then latitude."""

    lon: float
    lat: float

    @classmethod
    def of(cls, lon: float, lat: float) -> Point:
        """A checked point: ``ValueError`` if a coordinate is out of range."""
        _check_lon(lon)
        _check_lat(lat)
        return cls(float(lon), float(lat))

    @classmethod
    def from_lat_lon(cls, lat: float, lon: float) -> Point:
        """A checked point from the latitude-first order some services use."""
        return cls.of(lon, lat)


class BBox(NamedTuple):
    """A box in WGS84 degrees: west, south, east, north (the GeoJSON order)."""

    west: float
    south: float
    east: float
    north: float

    @classmethod
    def of(cls, west: float, south: float, east: float, north: float) -> BBox:
        """A checked box: ``ValueError`` if a side is out of range or upside down.

        A box across the antimeridian (west > east) is refused: no Limen
        source needs one.
        """
        for lon in (west, east):
            _check_lon(lon)
        for lat in (south, north):
            _check_lat(lat)
        if west > east or south > north:
            raise ValueError(f"west <= east and south <= north, got {(west, south, east, north)}")
        return cls(float(west), float(south), float(east), float(north))

    @classmethod
    def around(cls, point: Point, radius_m: float) -> BBox:
        """The smallest box holding the circle of ``radius_m`` around ``point``."""
        if radius_m < 0:
            raise ValueError(f"a radius is from 0 up, got {radius_m}")
        dlat = math.degrees(radius_m / EARTH_RADIUS_M)
        cos_lat = math.cos(math.radians(point.lat))
        dlon = 180.0 if cos_lat < 1e-12 else min(180.0, dlat / cos_lat)
        return cls.of(
            max(-180.0, point.lon - dlon),
            max(-90.0, point.lat - dlat),
            min(180.0, point.lon + dlon),
            min(90.0, point.lat + dlat),
        )

    def contains(self, point: Point) -> bool:
        """Whether ``point`` is inside the box or on its edge."""
        return self.west <= point.lon <= self.east and self.south <= point.lat <= self.north

    def lat_lon(self) -> tuple[float, float, float, float]:
        """South, west, north, east: the order of services that put latitude first."""
        return (self.south, self.west, self.north, self.east)


ITALY = BBox(6.6, 35.4, 18.6, 47.1)
"""A box around Italy, its islands included (Lampedusa to the Vetta d'Italia)."""


def haversine_m(a: Point, b: Point) -> float:
    """The great-circle distance between two points, in metres."""
    lon1, lat1, lon2, lat2 = map(math.radians, (a.lon, a.lat, b.lon, b.lat))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))
