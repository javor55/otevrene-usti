"""The streets of an obvod, from RÚIAN: every street of the town whose line lies at least
MIN_SHARE in the obvod (so a street on the border belongs to both), with its geometry.

The answers come from the ruian_cache table (petka.spolecne.ruian); the
command `petka ulice-update` fetches every street of the town into it, so a street without a
cleaning gets its geometry too. The list is read once per process; after TTL seconds a thread reads
it again and pages get the old one meanwhile, so nobody waits for it.

Matching a search to a street and the streets around one are pure functions, testable without
a database.
"""

import logging
import math
import threading
import time
from dataclasses import dataclass

from shapely.geometry import shape

from .. import db, obvody
from ..spolecne.projekce import MIN_SHARE, centre
from ..usneseni.geo import OBEC
from ..usneseni.text import fold, slug

log = logging.getLogger(__name__)

TTL = 3600
TTL_PRAZDNE = 60      # a new portal before its first `ulice-update`: look again soon


@dataclass(frozen=True)
class Street:
    slug: str
    name: str
    kod: int
    geometry: dict
    share: float            # how much of the street lies in the obvod, 0–1


def in_obvod(names: list[list], geoms: dict[int, dict | None], polygon: dict, min_share: float = MIN_SHARE) -> list[Street]:
    """Streets of the town (RÚIAN [kod, name] pairs) with their share inside the obvod's polygon;
    those under `min_share` or without geometry are left out. By name, accent-blind."""
    area = shape(polygon)
    out = {}
    for kod, name in names:
        g = geoms.get(kod)
        if not g:
            continue
        line = shape(g)
        if not line.length or not line.intersects(area):
            continue
        share = line.intersection(area).length / line.length
        if share >= min_share:
            s = slug(name)
            if s not in out or share > out[s].share:     # two streets of one name: the one more inside
                out[s] = Street(s, name, kod, g, round(share, 3))
    return sorted(out.values(), key=lambda s: fold(s.name))


def in_town(names: list[list], geoms: dict[int, dict | None]) -> list[Street]:
    """Every street of the town with a geometry: the streets of a web about the whole town
    (it has no obvod polygon to cut them with). Two streets of one name: the longer one."""
    out = {}
    for kod, name in names:
        g = geoms.get(kod)
        if not g or not shape(g).length:
            continue
        s = slug(name)
        if s not in out or shape(g).length > shape(out[s].geometry).length:
            out[s] = Street(s, name, kod, g, 1.0)
    return sorted(out.values(), key=lambda s: fold(s.name))


_cache: dict[str, tuple[float, dict[str, Street]]] = {}
_prvni, _obnova = threading.Lock(), threading.Lock()


def streets(obvod: str) -> dict[str, Street]:
    """{slug: Street} of the obvod, or of the whole town for the town's own unit (empty until
    RÚIAN has been fetched into the cache)."""
    hit = _cache.get(obvod)
    if hit and time.monotonic() - hit[0] < (TTL if hit[1] else TTL_PRAZDNE):
        return hit[1]
    if hit and hit[1]:
        if _obnova.acquire(blocking=False):          # released by the thread
            threading.Thread(target=_obnov, args=(obvod,), name="ulice", daemon=True).start()
        return hit[1]
    with _prvni:                                     # visitors at once: one reads, the others wait for it
        if _cache.get(obvod) is not hit:
            return _cache[obvod][1]
        return _nacti(obvod)


def _obnov(obvod: str) -> None:
    try:
        _nacti(obvod)
    except Exception as e:                           # the database is away: the old list stays, next page tries again
        log.warning("seznam ulic se nepodařilo obnovit: %s", e)
    finally:
        _obnova.release()


def _nacti(obvod: str) -> dict[str, Street]:
    with db.pool().connection() as conn:
        rows = {r["key"]: r["value"] for r in conn.execute(
            "SELECT key, value FROM ruian_cache WHERE key = ANY(%s) OR key LIKE 'street:%%'",
            ([f"streets:{OBEC}", f"momc_all:{OBEC}"],))}
    names = rows.get(f"streets:{OBEC}") or []
    polygon = (rows.get(f"momc_all:{OBEC}") or {}).get(obvod)
    geoms = {int(k.split(":", 1)[1]): v for k, v in rows.items() if k.startswith("street:")}
    if obvod == obvody.TOWN_UNIT.id:          # a web about the whole town (no obvody, or all of them)
        out = {s.slug: s for s in in_town(names, geoms)}
    else:
        out = {s.slug: s for s in in_obvod(names, geoms, polygon)} if polygon else {}
    _cache[obvod] = (time.monotonic(), out)
    return out


def town_names() -> list[str]:
    """Names of all streets of the town (RÚIAN; empty until it has been fetched)."""
    with db.pool().connection() as conn:
        row = conn.execute("SELECT value FROM ruian_cache WHERE key = %s", (f"streets:{OBEC}",)).fetchone()
    return [name for _, name in (row["value"] if row else [])]


def find(q: str, names: dict[str, str]) -> list[str]:
    """Slugs of the streets a search means: the exact name (accents and case ignored, "ul."
    dropped), else every name that contains it, those that start with it first."""
    k = slug(q.strip().removeprefix("ul.").removeprefix("ulice "))
    if not k:
        return []
    if k in names:
        return [k]
    starts = [s for s in names if s.startswith(k)]
    return starts + [s for s in names if k in s and s not in starts]


def around(slug_: str, all_: dict[str, Street], n: int = 4) -> list[Street]:
    """The streets that touch this one (crossings, junctions) nearest first, then the nearest
    others, n in all."""
    here = all_.get(slug_)
    if not here:
        return []
    line = shape(here.geometry)
    mid = centre([here.geometry])
    k = math.cos(math.radians(mid[1]))

    def dist(s: Street) -> float:
        c = centre([s.geometry])
        return math.hypot((c[0] - mid[0]) * k, c[1] - mid[1])

    others = [s for s in all_.values() if s.slug != slug_]
    touching = sorted((s for s in others if line.distance(shape(s.geometry)) < 1e-5), key=dist)
    rest = sorted((s for s in others if s not in touching), key=dist)
    return (touching + rest)[:n]
