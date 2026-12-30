"""/verejny-prostor/vypadky: what is off now, what is planned by days, whom to call."""

import logging
from collections import Counter
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..akce import den_slovy
from ..obvody import ObvodFilter
from ..spolecne import cas
from ..ulice import streets as st
from . import nastaveni, polozky as p

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)
CESTA = "/verejny-prostor/vypadky"


@pages.get(CESTA, response_class=HTMLResponse)
def vypadky_page(request: Request, sluzba: str = "", ulice: str = ""):
    from ..web.render import tpl
    ted, obvod = cas.ted(), request.state.obvod.id
    dnes = ted.date()
    chyba, vse, nevime, kdy = False, [], [], {}
    try:
        vse = p.polozky(ObvodFilter.only(obvod), obvod, ted)
        kdy = p.overeni()
        nevime = p.nevime(ted, kdy)
    except Exception:
        log.exception("výpadky")
        chyba = True
    jmena = {s.slug: s.name for s in st.streets(obvod).values()}
    hledana, nalezene = " ".join(ulice.split())[:60], []
    if hledana:
        nalezene = st.find(hledana, jmena)
        vse = [v for v in vse if any(s in nalezene[:1] for _, s in v["ulice"])] if len(nalezene) == 1 else vse
    jedna = nalezene[0] if len(nalezene) == 1 else None
    pocty = Counter(v["sluzba"] for v in vse)
    znama = {z.doplnit.get("atributy.sluzba") for z in nastaveni.zdroje()} | {"elektrina"} | set(pocty)
    sluzba = sluzba if sluzba in znama else ""
    videt = [v for v in vse if not sluzba or v["sluzba"] == sluzba]

    def url(**zmeny) -> str:
        q = {k: x for k, x in {"sluzba": sluzba, "ulice": jedna or "", **zmeny}.items() if x}
        return CESTA + ("?" + urlencode(q) if q else "")
    dny: dict = {}
    for v in videt:
        if v["stav"] == "chysta":
            dny.setdefault(v["od"].date(), []).append(v)
    kontakty = nastaveni.nacti()
    return tpl.TemplateResponse(request, "vypadky/prehled.html", {
        "ted": [v for v in videt if v["stav"] == "ted"], "po": [v for v in videt if v["stav"] == "po"], "dnes": dnes, "kdy": p.kdy,
        "dny": [(den_slovy(d, dnes), rr) for d, rr in sorted(dny.items())], "nevime": [n for n in nevime if not sluzba or n["sluzba"] == sluzba],
        "filtry": [{"id": k, "nazev": n, "n": pocty[k], "on": k == sluzba, "href": url(sluzba="" if k == sluzba else k)}
                   for k, (n, _, _) in nastaveni.SLUZBY.items() if k in znama],
        "vse_href": url(sluzba=""), "celkem": len(vse), "sluzba": sluzba, "SLUZBY": nastaveni.SLUZBY, "kontakty": kontakty.kontakty, "nesledujeme": kontakty.nesledujeme,
        "names": jmena, "hledana": hledana, "jedna": (jedna, jmena[jedna]) if jedna else None, "nalezene": [(s, jmena[s]) for s in nalezene[:8]] if not jedna else [],
        "overeno": min((x for x in kdy.values() if x), default=None), "chyba": chyba})
