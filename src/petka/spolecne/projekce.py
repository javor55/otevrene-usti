"""A local metric plane around the town (metres east and north of its middle, from the
configuration's map box), good enough for distances inside one town, and geometry helpers."""

import math

import numpy as np
import shapely
from shapely.geometry import mapping, shape

from .. import config

_B = config.get().uzemi.mapa.obec
LAT0, LON0 = round((_B[1] + _B[3]) / 2, 2), round((_B[0] + _B[2]) / 2, 2)   # origin of the plane
KX = 111_320 * math.cos(math.radians(LAT0))
KY = 110_574
MIN_SHARE = 0.05    # an obvod with less than this share of a street or place doesn't have it


def to_m(g: dict):
    """GeoJSON (WGS84) -> shapely geometry in the local plane."""
    return shapely.transform(shape(g), lambda c: (c[:, :2] - (LON0, LAT0)) * (KX, KY))


def to_wgs(g) -> dict:
    return mapping(shapely.transform(g, lambda c: np.round(c / (KX, KY) + (LON0, LAT0), 6)))


def coords(g: dict):
    """Every vertex of a GeoJSON geometry."""
    c = g["coordinates"]
    depth = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}[g["type"]]
    stack = [(c, depth)]
    while stack:
        c, d = stack.pop()
        if d == 0:
            yield c
        else:
            stack += [(x, d - 1) for x in c]


def centre(gs: list[dict]) -> tuple[float, float] | None:
    """Mean of all vertices (a street's rough middle); None without geometry."""
    pts = [p for g in gs for p in coords(g)]
    if not pts:
        return None
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
