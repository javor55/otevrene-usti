"""Own sections over records, without code (docs/PLAN-UNIVERZALNI.md, kap. 3.3; docs/ZDROJE.md).

A section of the configuration with `typ: seznam` is a page in the menu (its `skupina`) listing
the records of its sources: newest first, a full-text search, the obvod filter, links to the
original and to a map for records with a position, the same data as JSON and GeoJSON (the API
/api/v1/zaznamy with the section's sources). Its `slug` names it in the URL, the API and MCP.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from ..section import Section

NA_STRANKU = 30


def section(slug: str, s) -> Section:
    from .. import config
    by_id = {z.id: z for z in config.get().zdroje}
    zdroje = [by_id[i] for i in s.zdroje] if s.zdroje else list(by_id.values())
    return Section(
        slug, s.nazev, s.nazev, s.otazka, "live",
        sources=[(z.nazev, z.stranka) for z in zdroje if z.stranka],
        routers=lambda: [router(slug, s)],
    )


def api_query(s) -> str:
    """The API's query string for a section's records (its sources and kinds)."""
    from urllib.parse import urlencode
    return urlencode([("zdroj", z) for z in s.zdroje] + [("druh", d) for d in s.druhy])


def router(slug: str, s) -> APIRouter:
    from ..obvody import ObvodParam

    r = APIRouter()

    def page(request: Request, obvod: ObvodParam, q: str = "", vse: bool = False, strana: int = 1):
        from .. import config
        from ..nav import PATHS
        from ..web.render import tpl
        from . import queries
        if strana < 1 or strana > 1000:
            raise HTTPException(404)
        try:
            rows = queries.hledat(q.strip(), s.zdroje or None, s.druhy or None, obvod, not vse, None,
                                  NA_STRANKU + 1, (strana - 1) * NA_STRANKU)
            chyba = None
        except Exception:      # no database yet: the page still says what it will show
            rows, chyba = [], "Záznamy se teď nepodařilo načíst."
        dalsi = len(rows) > NA_STRANKU
        api = api_query(s)
        return tpl.TemplateResponse(request, "zdroje/seznam.html", {
            "sekce": s, "slug": slug, "path": PATHS.get(slug, "/" + slug), "rows": rows[:NA_STRANKU],
            "q": q.strip(), "vse": vse, "strana": strana, "dalsi": dalsi, "chyba": chyba,
            "obvod_filtr": obvod, "api": api,
            "nazvy_zdroju": {z.id: z.nazev for z in config.get().zdroje},
        })

    # the path is the menu's (petka.nav), known once the registry is built
    from ..nav import PATHS
    r.add_api_route(PATHS.get(slug, "/" + slug), page, methods=["GET"], response_class=HTMLResponse,
                    include_in_schema=False)
    return r
