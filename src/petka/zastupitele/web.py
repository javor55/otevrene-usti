"""Zastupitelé (/radnice/zastupitele): the members by party, a person's page, meetings with their votes,
attendance; and the same as JSON (/api/v1/zastupitele).

Real people in a public office: the pages say only what the town published about that office, order
everybody the same way and rank nobody."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import config
from ..web.render import tpl
from . import queries as q

pages = APIRouter(prefix="/radnice/zastupitele", include_in_schema=False)
api = APIRouter(prefix="/api/v1/zastupitele", tags=["zastupitelé"])
NA_STRANU = 50
CO = (("vecna", "Věcná hlasování"), ("jinak", "Jinak, než to dopadlo"), ("vse", "Všechna"))


def _organy() -> list:
    return [o for o in config.get().organy if o.clenove]


def _strana(s: str) -> int:
    return max(1, min(int(s), 10_000)) if s.strip().isdecimal() else 1


def _web(url: str) -> str:
    from urllib.parse import urlsplit
    return (urlsplit(url).hostname or url).removeprefix("www.")


def _aktualizace():
    """The last successful run of the task, for „Stav k …“."""
    try:
        r = q._q("SELECT max(konec) AS t FROM beh WHERE uloha = 'zastupitele' AND ok")
        return r[0]["t"].date() if r and r[0]["t"] else None
    except Exception:
        return None


def _page(request: Request, name: str, **ctx) -> HTMLResponse:
    prvni = next(o for o in _organy())
    return tpl.TemplateResponse(request, f"zastupitele/{name}.html", {
        "zdroj_url": prvni.clenove.stranka, "zdroj_web": _web(prvni.clenove.stranka), "stav": _aktualizace(),
        "HLAS": q.HLAS, "PORADI": q.PORADI, "kvorum": q.kvorum, **ctx})


@pages.get("", response_class=HTMLResponse)
def prehled(request: Request, obdobi: str = ""):
    vse = q.obdobi()
    t = obdobi if obdobi in vse else (vse[0] if vse else "")
    casti = []
    rows = q.mandaty(t) if t else []
    rada = {r["osoba"]: r["skupina"] for r in rows if r["rada"]}
    for o in sorted(_organy(), key=lambda o: o.typ != "rada"):         # the council first: it runs the town
        lide = [r for r in rows if r["organ"] == o.id]
        ted = any(r["soucasny"] for r in lide)
        # in a past term everybody with a vote or in the attendance table; now only who is on the page
        hlavni, byvali = ([r for r in lide if r["soucasny"]], [r for r in lide if not r["soucasny"]]) if ted else (lide, [])
        skupiny: dict[str | None, list] = {}
        for r in hlavni:
            skupiny.setdefault(r["nadpis"] if o.typ == "rada" else r["skupina"], []).append(r)
        if o.typ != "rada":
            skupiny = dict(sorted(skupiny.items(), key=lambda kv: (kv[0] is None, -len(kv[1]))))
        if lide:
            casti.append({"organ": o, "rada": o.typ == "rada", "ted": ted, "skupiny": skupiny, "byvali": byvali, "pocet": len(hlavni)})
    return _page(request, "prehled", obdobi=vse, t=t, casti=casti, v_rade=rada)


@pages.get("/hlasovani", response_class=HTMLResponse)
def hlasovani_page(request: Request, strana: str = "1"):
    dotaz = " ".join((request.query_params.get("q") or "").split())[:120]
    n = _strana(strana)
    nalezena = q.hledat(dotaz, NA_STRANU, (n - 1) * NA_STRANU) if dotaz else []
    podle: dict[str, list] = {}
    if not dotaz:
        for z in q.zasedani():
            podle.setdefault(z["obdobi"], []).append(z)
    celkem = nalezena[0]["celkem"] if nalezena else 0
    return _page(request, "hlasovani", dotaz=dotaz, nalezena=nalezena, celkem=celkem, strana=n, stran=-(-celkem // NA_STRANU), podle=podle)


@pages.get("/hlasovani/{zid}", response_class=HTMLResponse)
def jednani_page(request: Request, zid: str):
    j = q.jednani(zid)
    if not j:
        raise HTTPException(404)
    return _page(request, "jednani", j=j)


def kluby(hlasy: list[dict]) -> list[dict]:
    """The votes by club, the biggest first: [{klub, n, hlasy: {hlas: [people]}}]."""
    podle: dict[str, list] = {}
    for h in hlasy:
        podle.setdefault(h["klub"], []).append(h)
    return [{"klub": k, "n": len(v), "hlasy": {x: [h for h in v if h["hlas"] == x] for x in q.PORADI if any(h["hlas"] == x for h in v)}}
            for k, v in sorted(podle.items(), key=lambda kv: (-len(kv[1]), kv[0]))]


@pages.get("/hlasovani/{zid}/{poradi}", response_class=HTMLResponse)
def hlasovani_detail(request: Request, zid: str, poradi: str):
    h = q.hlasovani(zid, int(poradi)) if poradi.isdecimal() and len(poradi) < 6 else None
    if not h:
        raise HTTPException(404)
    return _page(request, "detail", h=h, kluby=kluby(h["hlasy"]), usneseni=q.usneseni_k(h))


@pages.get("/ucast", response_class=HTMLResponse)
def ucast_page(request: Request, obdobi: str = ""):
    vse = q.obdobi()
    t = obdobi if obdobi in vse else (vse[0] if vse else "")
    rows = q.mandaty(t) if t else []
    souhrn = {(s["osoba"], s["organ"]): s for s in q.souhrn(t=t)} if t else {}
    casti = [{"organ": o, "radky": [{**r, "hlasoval": s["celkem"] - s["bez"] - s["nepritomen"] if (s := souhrn.get((r["osoba"], o.id))) else None,
                                     "hlasovani": s["celkem"] if s else None}
                                    for r in sorted(rows, key=lambda r: r["razeni"]) if r["organ"] == o.id and r["jednani"]]} for o in _organy()]
    return _page(request, "ucast", obdobi=vse, t=t, casti=[c for c in casti if c["radky"]])


@pages.get("/{oid}", response_class=HTMLResponse)
def osoba_page(request: Request, oid: str, hlasy: str = "vecna", strana: str = "1"):
    o = q.osoba(oid)
    if not o:
        raise HTTPException(404)
    co = hlasy if hlasy in dict(CO) else "vecna"
    n = _strana(strana)
    rows = q.hlasy_osoby(oid, co=co, limit=NA_STRANU, offset=(n - 1) * NA_STRANU)
    celkem = rows[0]["celkem"] if rows else 0
    return _page(request, "osoba", o=o, rows=rows, co=co, CO=CO, strana=n, stran=-(-celkem // NA_STRANU), celkem=celkem)


# --- API ---------------------------------------------------------------------------------------------

@api.get("")
def api_prehled(obdobi: str | None = None):
    """Kdo v kterém orgánu je: strana nebo funkce, jestli je tam teď, a účast na jednáních podle tabulky města.
    Bez `obdobi` poslední volební období."""
    vse = q.obdobi()
    t = obdobi if obdobi in vse else (vse[0] if vse else None)
    return {"obdobi": t, "vsechna_obdobi": vse, "clenove": [
        {k: r[k] for k in ("osoba", "jmeno", "organ", "skupina", "soucasny", "jednani", "ucast")} for r in (q.mandaty(t) if t else [])]}


@api.get("/hlasovani")
def api_jednani():
    """Jednání, ke kterým město zveřejnilo hlasování."""
    return {"jednani": [{k: z[k] for k in ("id", "organ", "obdobi", "cislo", "datum", "hlasovani", "url", "video", "poznamka")} for z in q.zasedani()]}


@api.get("/hlasovani/{zid}")
def api_hlasovani(zid: str):
    """Všechna hlasování jednoho jednání se jmény. `hlas`: pro, proti, zdrzel, nehlasoval, nepritomen, nebo bez
    (dokument u jména hlas neuvádí a neříká proč)."""
    j = q.jednani(zid)
    if not j:
        raise HTTPException(404)
    hlasy: dict[str, list] = {}
    for r in q._q("SELECT x.hlasovani, x.osoba, x.klub, x.hlas FROM zast_hlasy x JOIN zast_hlasovani h ON h.id = x.hlasovani WHERE h.zasedani = %s ORDER BY 2", zid):
        hlasy.setdefault(r.pop("hlasovani"), []).append(r)
    return {**{k: j[k] for k in ("id", "organ", "obdobi", "cislo", "datum", "url", "video", "poznamka")}, "hlasovani": [
        {**{k: h[k] for k in ("poradi", "bod", "nazev", "navrh", "prijato", "procedurni", "pro", "proti", "zdrzel")}, "hlasy": hlasy.get(h["id"], [])}
        for h in j["hlasovani"]]}
