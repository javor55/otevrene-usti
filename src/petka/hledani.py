"""/hledat: one search over everything the portal has – streets, the úřední deska, usnesení and the
records of the sources (docs/ZLEPSENI.md, 32).

A reader shouldn't have to know which section holds the answer. Every group shows its best few with
a link to the rest; the sections keep their own searches with filters. All words must match; only
when no group has them all, any of them does (otherwise one loose group would bury the exact one).
Full text only: a group whose numbers come from neighbours by meaning would always „find“ something.
"""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from . import config, ohlasy
from .sections import enabled

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)

UKAZKA = 5              # rows of a group on the first page
NA_STRANU = 20          # records on their own page (?kde=zpravy)
DELKA = 200             # a query longer than this is not one


def _ulice(q: str, obvod: str) -> list[dict]:
    from .ulice import streets as st
    names = {s.slug: s.name for s in st.streets(obvod).values()}
    return [{"nazev": names[s], "url": f"/verejny-prostor/ulice/{s}"} for s in st.find(q, names)[:8]]


def _deska(q: str, volne: bool) -> dict:
    from urllib.parse import urlencode

    from .uredni_deska import queries
    rows, n = queries.search(q, limit=UKAZKA, volne=volne)
    _, sejmuta = queries.search(q, active=False, limit=1, volne=volne)
    out = []
    for r in rows:
        d = r["digest"]
        mlcet = r["kind"] == "doruceni"           # a delivery's title names the addressee
        out.append({"nazev": "Doručení písemnosti veřejnou vyhláškou" if mlcet else d["headline"] if d else r["title"],
                    "text": d["summary"] if d and not mlcet else "", "url": f"/radnice/uredni-deska/{r['id']}",
                    "den": r["published"], "zdroj": r["kind_label"]})
    base = "/radnice/uredni-deska?" + urlencode({"q": q})
    return {"id": "deska", "nazev": "Úřední deska", "pocet": n, "radky": out, "vse": base,
            "archiv": sejmuta, "archiv_url": base + "&sejmute=1"}


def _usneseni(q: str, volne: bool) -> dict:
    from urllib.parse import urlencode

    from .usneseni import search
    hits, info = search.search(q, "fulltext", search.Filters(status="usneseni"), limit=UKAZKA)
    if info.get("loose") and not volne:
        hits, info = [], {"total": 0}
    from .web.render import kdo
    return {"id": "usneseni", "nazev": "Usnesení", "pocet": info["total"], "vse": "/radnice/usneseni?" + urlencode({"q": q}),
            "radky": [{"nazev": h.row["title"] or h.row["uid"], "text": h.row.get("summary") or "", "url": f"/radnice/usneseni/{h.uid}",
                       "den": h.row["date"], "zdroj": kdo(h.row)} for h in hits]}


def _zastupitele(q: str) -> dict:
    """Members by name, then votes by the title of their point."""
    from urllib.parse import urlencode

    from .zastupitele import queries
    lide, rows = queries.najit_osoby(q), queries.hledat(q, limit=UKAZKA)
    return {"id": "zastupitele", "nazev": "Zastupitelé a hlasování", "pocet": len(lide) + (rows[0]["celkem"] if rows else 0),
            "vse": "/radnice/zastupitele/hlasovani?" + urlencode({"q": q}),
            "radky": [{"nazev": x["jmeno"], "text": "", "url": f"/radnice/zastupitele/{x['id']}", "den": None,
                       "zdroj": f"Zastupitelstvo {x['obdobi'].replace('-', '–')}" if x["obdobi"] else "Zastupitelstvo"} for x in lide]
            + [{"nazev": h["nazev"], "text": "", "url": f"/radnice/zastupitele/hlasovani/{h['zasedani']}/{h['poradi']}", "den": h["datum"],
                "zdroj": f"Hlasování, {'prošlo' if h['prijato'] else 'neprošlo'}"} for h in rows]}


def _zpravy(q: str, strana: int, na_stranu: int) -> dict:
    """The sources' records; the boards of the úřední deska are a group of their own."""
    from urllib.parse import urlencode

    from .uredni_deska.source import BY_ID
    from .zdroje import queries
    from .zdroje.web import zdroj_nazvy
    names = zdroj_nazvy()
    rows = queries.hledat(q, krome=list(BY_ID) if enabled("uredni-deska") else None, limit=na_stranu,
                          offset=(strana - 1) * na_stranu, celkem=True)
    return {"id": "zpravy", "nazev": "Zprávy a další zdroje", "pocet": rows[0]["celkem"] if rows else 0,
            "vse": "/hledat?" + urlencode({"q": q, "kde": "zpravy"}),
            "radky": [{"nazev": r["titulek"] or "Bez názvu", "text": r["text"] or "", "url": r["url"], "den": r["zverejneno"] or r["prvni"],
                       "zdroj": names.get(r["zdroj"], r["zdroj"])} for r in rows]}


def hledej(q: str, obvod: str) -> tuple[list[dict], list[dict], bool, list[str]]:
    """(streets, groups with a match, whether only some of the words matched, groups that failed)."""
    from .usneseni.search import tsquery
    chyby: list[str] = []

    def zkus(nazev, fn, *a):
        try:
            return fn(*a)
        except Exception:
            log.exception("hledání: %s", nazev)
            if nazev not in chyby:
                chyby.append(nazev)
            return None

    ulice = (zkus("Ulice", _ulice, q, obvod) or []) if enabled("ulice") else []
    skupiny: list[dict] = []
    for volne in (False, True):
        kde = [("Úřední deska", _deska, q, volne)] if enabled("uredni-deska") else []
        kde += [("Usnesení", _usneseni, q, volne)] if enabled("usneseni") else []
        kde += [("Zastupitelé a hlasování", _zastupitele, q)] if enabled("zastupitele") and tsquery(q) and not volne else []
        # words like „rada“ alone are no query for the records: everything would match
        if any(z.zapnuto for z in config.get().zdroje) and enabled("zdroje") and tsquery(q) and not volne:
            kde.append(("Zprávy a další zdroje", _zpravy, q, 1, UKAZKA))
        skupiny = [g for nazev, fn, *a in kde if (g := zkus(nazev, fn, *a)) and (g["pocet"] or g.get("archiv"))]
        if any(g["pocet"] for g in skupiny) or (ulice and not volne) or len(q.split()) < 2:
            return ulice, skupiny, volne, chyby
    return ulice, skupiny, bool(skupiny), chyby


@pages.get("/hledat", response_class=HTMLResponse)
def hledat_page(request: Request, q: str = "", kde: str = "", strana: str = "1"):
    from .web.render import tpl
    q = " ".join(q.split())[:DELKA]
    ctx = {"q": q, "ulice": [], "skupiny": [], "volne": False, "chyby": [], "zpravy": None, "strana": 1, "stran": 1}
    if q and kde == "zpravy" and enabled("zdroje"):
        n = max(1, min(int(strana), 500)) if strana.isdecimal() else 1
        g = _zpravy(q, n, NA_STRANU)
        ctx |= {"zpravy": g, "strana": n, "stran": -(-g["pocet"] // NA_STRANU)}
    elif q:
        u, s, volne, chyby = hledej(q, request.state.obvod.id)
        if not u and not s and not chyby and strana == "1":
            ohlasy.nenaslo(q)
        ctx |= {"ulice": u, "skupiny": s, "volne": volne, "chyby": chyby}
    return tpl.TemplateResponse(request, "hledat.html", ctx, headers={"X-Robots-Tag": "noindex"})
