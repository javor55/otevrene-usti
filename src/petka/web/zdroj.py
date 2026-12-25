"""/admin/zdroj: „Přidat zdroj“ – an address, a proposal with a preview, a button (petka.zdroje.pruvodce).

The proposal travels in the page as JSON and is checked again by the same models as the configuration
each time it comes back; saving goes through the editor's `admin.save` (history, one writer)."""

import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config
from ..zdroje import pruvodce
from . import admin
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
POLE = [("polozky", "Položka seznamu"), ("titulek", "Název"), ("url", "Odkaz"), ("text", "Text"), ("zverejneno", "Datum zveřejnění"),
        ("od", "Platí od"), ("do", "Platí do, lhůta"), ("adresa", "Místo")]


async def _form(request: Request):
    return await request.form()


def _obsazena() -> set[str]:
    """Ids the saved file has (the running configuration may be older)."""
    try:
        return {z.id for z in config.load().zdroje}
    except (config.ConfigError, OSError):
        return {z.id for z in config.get().zdroje}


def _uz_je(z: dict) -> list[str]:
    cil = lambda u: u.split("://")[-1].rstrip("/")
    return [f"Z téhle adresy už portál stahuje: {x.nazev}." for x in config.get().zdroje if cil(x.stahovani.url) == cil(z["stahovani"]["url"])]


def _page(request: Request, url: str = "", z: dict | None = None, co: str = "", chyba: str | None = None, status: int = 200):
    v = pruvodce.vyzkousej(z) if z else None
    return tpl.TemplateResponse(request, "admin/zdroj.html", {
        "url": url, "z": z, "json": json.dumps(z, ensure_ascii=False) if z else "", "co": co, "chyba": chyba, "v": v,
        "varovani": [*_uz_je(z), *pruvodce.varovani(v)] if v else [], "DRUHY": pruvodce.DRUHY, "POLE": POLE,
        "rozvrhy": [(pruvodce.rozvrh(i, z["id"]), nazev) for i, (_, nazev) in enumerate(pruvodce.ROZVRHY)] if z else [],
    }, status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/zdroj", response_class=HTMLResponse)
def zdroj_page(request: Request):
    admin.prihlaseny(request)
    return _page(request)


def _z_formulare(form) -> dict:
    """The proposal with what the person changed; ValueError for a JSON that isn't one."""
    z = json.loads(str(form.get("zdroj") or ""))
    if not isinstance(z, dict) or not isinstance(z.get("stahovani"), dict) or not isinstance(z.get("mapovani"), dict):
        raise ValueError
    z["nazev"] = " ".join(str(form.get("nazev") or "").split())[:80] or z.get("nazev")
    z["druh"], z["rozvrh"] = str(form.get("druh") or z.get("druh")), str(form.get("rozvrh") or z.get("rozvrh"))
    z["jednotky"] = [str(form.get("jednotka"))] if form.get("jednotka") else []
    for k, _ in POLE:
        if f"m-{k}" in form:
            hodnota = str(form.get(f"m-{k}")).strip()
            z["mapovani"].pop(k, None)
            if hodnota:
                z["mapovani"][k] = hodnota
    return z


@router.post("/zdroj", response_class=HTMLResponse)
def zdroj_akce(request: Request, form=Depends(_form)):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    url, akce = str(form.get("url") or "").strip(), str(form.get("akce") or "najit")
    if akce == "najit":
        try:
            z, co = pruvodce.navrhni(url, _obsazena())
        except pruvodce.Nejde as e:
            return _page(request, url, chyba=str(e), status=422)
        except Exception:                      # somebody else's page can surprise in any way
            log.exception("průvodce zdrojem: %s", url)
            return _page(request, url, chyba="Tuhle adresu se nepodařilo rozebrat. Zdroj jde přidat ručně v konfiguraci.", status=422)
        return _page(request, url, z, co)
    try:
        z = _z_formulare(form)
    except (ValueError, TypeError):
        return _page(request, url, chyba="Návrh se cestou poškodil, začněte prosím znovu adresou.", status=422)
    if akce != "pridat":
        return _page(request, url, z)
    v = pruvodce.vyzkousej(z)
    if v["chyba"] or not v["pocet"]:
        return _page(request, url, z, chyba="Zdroj zatím nic nevrací, proto se nepřidal.", status=422)
    if z["id"] in _obsazena():
        z["id"] = pruvodce._id(z["id"], _obsazena())
    data = config.path().read_bytes()
    try:
        admin.save(pruvodce.pridej(data.decode("utf-8"), z), config.otisk_dat(data))
    except pruvodce.Nejde as e:
        return _page(request, url, z, chyba=str(e), status=422)
    except config.ConfigError as e:
        return _page(request, url, z, chyba="Konfigurace by s ním nebyla platná: " + "; ".join(t for _, t in e.errors), status=422)
    except admin.Zmeneno:
        return _page(request, url, z, chyba="Konfiguraci mezitím někdo změnil, zkuste to znovu.", status=409)
    except OSError as e:
        return _page(request, url, z, chyba=f"Do konfigurace nejde zapsat: {e}", status=500)
    log.info("administrace: %s přidal(a) zdroj %s", kdo, z["id"])
    return RedirectResponse("/admin/konfigurace?stav=zdroj", status_code=303)
