"""API of configured sources and their records: /api/v1/zdroje, /api/v1/zaznamy (JSON, GeoJSON)."""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from .. import config
from ..obvody import ObvodParam
from . import queries

api = APIRouter(prefix="/api/v1", tags=["Zdroje a záznamy"])


def _public(z) -> dict:
    """What the API says about a source: never its headers or parameters (secrets)."""
    return {"id": z.id, "nazev": z.nazev, "druh": z.druh, "format": z.stahovani.format, "stranka": z.stranka,
            "licence": z.licence, "citace": z.citace, "jednotky": z.jednotky, "rozvrh": z.rozvrh}


@api.get("/zdroje", summary="Nastavené zdroje dat a jejich poslední stažení")
def zdroje_api():
    try:
        runs = queries.behy()
    except Exception:          # no database: the sources still are what the configuration says
        runs = {}
    return [{**_public(z), "beh": runs.get(z.id)} for z in config.get().zdroje if z.zapnuto]


def _rows(q, zdroj, druh, obvod, vse, od, limit, offset):
    known = {z.id for z in config.get().zdroje}
    bad = sorted(set(zdroj or []) - known)
    if bad:
        raise HTTPException(422, f"Neznámý zdroj: {', '.join(bad)}. Platné jsou {', '.join(sorted(known)) or 'žádné'}.")
    return queries.hledat(q or "", zdroj, druh, obvod, not vse, od, limit, offset)


def _json(row: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for k, v in row.items()}


Zdroj = Annotated[list[str] | None, Query(description="Id zdrojů (opakujte parametr).")]
Druh = Annotated[list[str] | None, Query(description="Druhy záznamů (oznameni, smlouva…).")]


@api.get("/zaznamy", summary="Záznamy ze všech nastavených zdrojů")
def zaznamy_api(obvod: ObvodParam, q: str | None = None, zdroj: Zdroj = None, druh: Druh = None,
                vse: bool = Query(False, description="I sejmuté záznamy."), od: dt.date | None = None,
                limit: int = Query(50, ge=1, le=1000), offset: int = Query(0, ge=0)):
    return [_json(r) for r in _rows(q, zdroj, druh, obvod, vse, od, limit, offset)]


@api.get("/zaznamy.geojson", summary="Záznamy s polohou jako GeoJSON")
def zaznamy_geojson(obvod: ObvodParam, q: str | None = None, zdroj: Zdroj = None, druh: Druh = None,
                    vse: bool = False, od: dt.date | None = None, limit: int = Query(1000, ge=1, le=5000)):
    rows = [r for r in _rows(q, zdroj, druh, obvod, vse, od, limit, 0) if r["lat"] is not None]
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
              "properties": {k: v for k, v in _json(r).items() if k not in ("lat", "lon")}} for r in rows]
    return JSONResponse({"type": "FeatureCollection", "features": feats}, media_type="application/geo+json")
