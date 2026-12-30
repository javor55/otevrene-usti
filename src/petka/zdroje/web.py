"""API of configured sources and their records: /api/v1/zdroje, /api/v1/zaznamy (JSON, GeoJSON)."""

import datetime as dt
import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .. import config
from ..obvody import ObvodParam
from ..spolecne import cas
from . import queries
from .model import DO_KALENDARE

AKCE = "akce"             # the kind of records that are events

log = logging.getLogger(__name__)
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
    bad = set(zdroj or []) - known
    if bad and vse:                       # the archive of a source the configuration doesn't have any more
        bad -= queries.ma_zaznamy(sorted(bad))
    if bad:
        raise HTTPException(422, f"Neznámý zdroj: {', '.join(sorted(bad))}. Platné jsou {', '.join(sorted(known)) or 'žádné'}; "
                                 "záznamy odebraného zdroje jsou dostupné s vse=true.")
    return queries.hledat(q or "", zdroj, druh, obvod, not vse, od, limit, offset)


def _json(row: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for k, v in row.items()}


Zdroj = Annotated[list[str] | None, Query(description="Id zdrojů (opakujte parametr).")]
Druh = Annotated[list[str] | None, Query(description="Druhy záznamů (oznameni, smlouva…).")]


@api.get("/zaznamy", summary="Záznamy ze všech nastavených zdrojů")
def zaznamy_api(obvod: ObvodParam, q: str | None = None, zdroj: Zdroj = None, druh: Druh = None,
                vse: bool = Query(False, description="I sejmuté záznamy a záznamy zdrojů, které portál už nestahuje."), od: dt.date | None = None,
                limit: int = Query(50, ge=1, le=1000), offset: int = Query(0, ge=0)):
    return [_json(r) for r in _rows(q, zdroj, druh, obvod, vse, od, limit, offset)]


@api.get("/zaznamy.geojson", summary="Záznamy s polohou jako GeoJSON")
def zaznamy_geojson(obvod: ObvodParam, q: str | None = None, zdroj: Zdroj = None, druh: Druh = None,
                    vse: bool = False, od: dt.date | None = None, limit: int = Query(1000, ge=1, le=5000)):
    rows = [r for r in _rows(q, zdroj, druh, obvod, vse, od, limit, 0) if r["lat"] is not None]
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
              "properties": {k: v for k, v in _json(r).items() if k not in ("lat", "lon")}} for r in rows]
    return JSONResponse({"type": "FeatureCollection", "features": feats}, media_type="application/geo+json")


# --- Co je nového: one list of what is new in every source (docs/ZLEPSENI.md, 2) ------------

pages = APIRouter(include_in_schema=False)
NOVINKY_DNY = 14          # how far back the page reaches
NOVINKY_MAX = 300


def zdroj_nazvy() -> dict[str, str]:
    """{source id: its name}."""
    return {z.id: z.nazev for z in config.get().zdroje}


def _kdy(r: dict) -> dt.datetime:
    return min((x for x in (r["zverejneno"], r["prvni"]) if x), default=None)      # one dated ahead was news on the day it came


def z_desky(obvod, od: dt.date) -> list[dict]:
    """Notices of the úřední deska in the shape of records. The task `deska` keeps them in a table of
    their own, so without this they'd be missing among the news. In plain words where there is a card;
    a delivery without the addressee's name (as in the section's RSS)."""
    from ..uredni_deska import queries as deska
    from ..uredni_deska.source import BY_ID
    out = []
    for n in deska.od(od):
        if n["board"] not in BY_ID or not deska.tyka_se(n, obvod):     # not a board the configuration has any more
            continue
        units = deska.jednotky(n)
        d = n["digest"]
        if n["kind"] == "doruceni":
            title, text = "Doručení písemnosti veřejnou vyhláškou", None
        else:
            title, text = (d["headline"], d["summary"]) if d else (n["title"], None)
        out.append({"zdroj": n["board"], "klic": n["id"], "druh": "oznameni", "titulek": title, "text": text,
                    "url": f"/radnice/uredni-deska/{n['id']}", "plati_od": None, "plati_do": n["valid_until"], "adresa": None,
                    "zverejneno": dt.datetime.combine(n["published"], dt.time(), cas.pasmo()), "prvni": n["first_seen"],
                    "jednotky": units})
    return out


def novinky(obvod, dnes: dt.date | None = None, deska: bool = True) -> list[dict]:
    """The records first seen or published in the last NOVINKY_DNY days, newest first, each with
    the name of its source and the page of the own section that shows it (if any). `deska`: with the
    notices of the úřední deska (the front page has a box of its own for them)."""
    from ..sections import enabled
    from ..uredni_deska.source import BY_ID
    od = (dnes or cas.dnes()) - dt.timedelta(days=NOVINKY_DNY)
    rows = queries.hledat("", None, None, obvod, True, od, NOVINKY_MAX, 0, jen_nove=True,
                          bez_kalendare=True)
    if enabled("uredni-deska"):
        rows = [r for r in rows if r["zdroj"] not in BY_ID]      # a board downloaded by hand: not twice
        if deska:
            rows = sorted([*rows, *z_desky(obvod, od)], key=_kdy, reverse=True)[:NOVINKY_MAX]
    cfg = config.get()
    names = zdroj_nazvy()
    from ..nav import PATHS
    # the own section that shows a source (the first that names it, else one showing all sources)
    shows = {}
    for slug, s in cfg.sekce.items():
        if s.typ and s.zapnuto:
            for z in (s.zdroje or names):
                shows.setdefault(z, PATHS.get(slug))
    return [{**r, "zverejneno": _kdy(r), "zdroj_nazev": names.get(r["zdroj"], r["zdroj"]), "sekce_url": shows.get(r["zdroj"])} for r in rows]


def vypadky(obvod) -> list[str]:
    """Names of the scheduled sources of these news whose last download failed: „nic nového“ would not be
    true for them. One that has not run yet has not failed (a weekly source in its first days)."""
    runs = queries.behy()
    return [z.nazev for z in config.get().zdroje if z.zapnuto and z.rozvrh and z.druh not in (AKCE, *DO_KALENDARE) and runs.get(z.id, {}).get("ok") is False
            and (obvod.whole_town or obvod.matches(z.jednotky))]


@pages.get("/novinky", response_class=HTMLResponse)
def novinky_page(request: Request, obvod: ObvodParam):
    from itertools import groupby

    from ..web.render import tpl
    try:
        rows, bez, chyba = novinky(obvod), vypadky(obvod), None
    except Exception:          # no database: say so instead of an error page
        log.exception("novinky")
        rows, bez, chyba = [], [], "Novinky se teď nepodařilo načíst."
    po_dnech = lambda rr: [(d, list(g)) for d, g in groupby(rr, key=lambda r: cas.mistni(_kdy(r)).date())]
    # an obvod's page shows its own news; those for the whole town apart, or every obvod looks the same
    vlastni = rows if obvod.whole_town else [r for r in rows if r["jednotky"]]
    mesto = [] if obvod.whole_town else [r for r in rows if not r["jednotky"]]
    return tpl.TemplateResponse(request, "zdroje/novinky.html", {
        "dny": po_dnech(vlastni), "dny_mesto": po_dnech(mesto), "pocet_mesto": len(mesto), "chyba": chyba,
        "obvod_filtr": obvod, "pocet": len(vlastni), "dni": NOVINKY_DNY, "vypadky": bez,
        "zdroje": [z for z in config.get().zdroje if z.zapnuto]})


@pages.get("/zdroje", response_class=HTMLResponse)
def zdroje_page(request: Request):
    """Exactly where the data come from (petka.zdroje.prehled)."""
    from ..web.render import tpl
    from . import prehled
    return tpl.TemplateResponse(request, "zdroje/prehled.html", {"skupiny": prehled.skupiny()})


@pages.get("/novinky.rss")
def novinky_rss(request: Request, obvod: ObvodParam):
    """RSS 2.0 of the same list (for a reader, or a town's newsletter tool)."""
    from email.utils import format_datetime
    from xml.sax.saxutils import escape
    from ..web.render import tpl
    base = tpl.env.globals["PUBLIC_URL"]
    cfg = config.get()
    items = []
    for r in novinky(obvod):
        when = _kdy(r)
        if not isinstance(when, dt.datetime):
            when = dt.datetime.combine(when, dt.time(8), dt.UTC)
        link = base + r["url"] if (r["url"] or "").startswith("/") else r["url"] or (base + r["sekce_url"] if r["sekce_url"] else base + "/novinky")
        items.append(f"""<item><title>{escape(r["titulek"] or "Bez názvu")}</title><link>{escape(link)}</link>"""
                     f"""<guid isPermaLink="false">{escape(base + "/zaznam/" + r["zdroj"] + "/" + r["klic"])}</guid>"""
                     f"""<description>{escape((r["text"] or "")[:500])}</description><category>{escape(r["zdroj_nazev"])}</category>"""
                     f"""<pubDate>{format_datetime(when)}</pubDate></item>""")
    self_url = base + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>{escape(cfg.portal.nazev)} – co je nového</title><link>{base}/novinky</link>
<atom:link href="{escape(self_url)}" rel="self" type="application/rss+xml"/>
<description>{escape(f"Co je nového {cfg.uzemi.obec.v or cfg.uzemi.obec.nazev}: všechny zdroje portálu {cfg.portal.nazev} na jednom místě.")}</description>
<language>cs</language>
{chr(10).join(items)}
</channel></rss>"""
    return Response(body, media_type="application/rss+xml; charset=utf-8")
