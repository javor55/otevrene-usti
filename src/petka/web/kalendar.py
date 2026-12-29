"""/admin/kalendar: own days of the calendar, and what the portal adds to it by itself (petka.kalendar)."""

import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config
from ..kalendar import nastaveni, polozky, rucne
from ..sections import enabled
from ..spolecne import cas
from . import admin
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
ZPRAVY = {"ulozeno": "Uloženo, v kalendáři už to je.", "smazano": "Smazáno."}
PRAZDNE = {"nazev": "", "text": "", "odkaz": "", "druh": "akce", "od": "", "do": "", "cas": "", "kazdy_rok": False}


def _samo(dnes: dt.date) -> dict:
    """What nobody has to add: holidays, days of the configuration, sources with their next day."""
    konec = dnes + dt.timedelta(days=400)
    volno = [r for r in polozky.volno(dnes, konec) if (r["do"] or r["od"]) >= dnes and r["od"] <= konec]
    zdroje = [z for z in config.get().zdroje if z.druh in ("akce", *polozky.ZE_ZDROJU)]
    skolni = sorted(r["od"] for r in polozky.volno(dnes, dnes + dt.timedelta(days=3000)) if r["podrobne"] == "prázdniny")
    return {"okres": nastaveni.okres(), "prazdniny": sorted((r for r in volno if r["podrobne"] == "prázdniny"), key=lambda r: r["od"]),
            "prazdniny_do": skolni[-1].year if skolni else None, "dochazi": not skolni or skolni[-1] < dnes + dt.timedelta(days=300),
            "svatku": sum(r["podrobne"] == "svátek" for r in volno), "kazdorocne": nastaveni.nacti().kazdorocne, "zdroje": zdroje}


def _page(request: Request, f: dict | None = None, uid: int | None = None, chyba: str | None = None, zprava: str | None = None, status: int = 200) -> HTMLResponse:
    dnes = cas.dnes()
    rows = [{**r, "minule": not r["kazdy_rok"] and (r["do"] or r["od"]) < dnes} for r in rucne.vse()]
    return tpl.TemplateResponse(request, "admin/kalendar.html", {
        "f": f or PRAZDNE, "uid": uid, "chyba": chyba, "zprava": zprava, "rows": rows, "DRUHY": nastaveni.DRUHY, **_samo(dnes)},
        status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/kalendar", response_class=HTMLResponse)
def kalendar_page(request: Request, upravit: int = 0, stav: str = ""):
    admin.prihlaseny(request)
    if not enabled("kalendar"):
        raise HTTPException(404)
    r = next((r for r in rucne.vse() if r["id"] == upravit), None) if upravit else None
    f = {k: (r[k].isoformat() if isinstance(r[k], dt.date) else r[k] or "") for k in PRAZDNE} if r else None
    return _page(request, f, r["id"] if r else None, zprava=ZPRAVY.get(stav))


async def _form(request: Request):
    return await request.form()


@router.post("/kalendar", response_class=HTMLResponse)
def kalendar_uloz(request: Request, form=Depends(_form)):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    f = {k: str(form.get(k) or "") for k in PRAZDNE}
    uid = int(form["id"]) if str(form.get("id") or "").isdecimal() else None
    if form.get("co") == "smazat" and uid:
        rucne.smaz(uid)
        log.info("administrace: %s smazal(a) událost kalendáře %s", kdo, uid)
        return RedirectResponse("/admin/kalendar?stav=smazano", status_code=303)
    try:
        rucne.uloz(f, kdo, uid)
    except rucne.Chyba as e:
        return _page(request, f, uid, chyba=str(e), status=422)
    return RedirectResponse("/admin/kalendar?stav=ulozeno", status_code=303)
