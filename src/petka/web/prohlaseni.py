"""/admin/prohlaseni: what the portal says about itself, written by its operator – the footer, the description, „Kdo za tím
stojí“, the note under „Nahlásit chybu“ (`portal.paticka`, `popis`, `o_projektu`, `nahlasit`; petka.texty)."""

import logging
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, texty
from . import admin, formular
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
NAZVY = {"paticka": "Patička", "popis": "Popis webu", "o_projektu": "Kdo za tím stojí a proč", "nahlasit": "Poznámka u Nahlásit chybu"}
DELKY = {"paticka": 800, "popis": 600, "o_projektu": 3000, "nahlasit": 400}
S_ODKAZY = ("paticka", "o_projektu")
_ZNACKY = re.compile(r"</?(\w+)[^>]*>")


def _ted(p) -> dict:
    """The texts as the web shows them now, made up ones included."""
    return {"paticka": texty.paticka(p), "popis": " ".join(p.popis.split()), "o_projektu": "\n\n".join(" ".join(x.split()) for x in p.o_projektu),
            "nahlasit": texty.nahlasit(p), "oficialni": p.oficialni}


def _odstavce(s: str) -> list[str]:
    return [" ".join(x.split()) for x in re.split(r"\n\s*\n", s.replace("\r", "")) if x.strip()]


def chyby(f: dict) -> list[str]:
    out = []
    for k in S_ODKAZY:
        if spatne := {z.lower() for z in _ZNACKY.findall(f[k])} - {"b", "a", "strong", "em", "i"}:
            out.append(f"„{NAZVY[k]}“ smí mít jen tučný text a odkazy, ne <{sorted(spatne)[0]}>.")
        elif re.search(r"(?:javascript|data):|\son\w+\s*=", f[k], re.I):
            out.append(f"V textu „{NAZVY[k]}“ je skript.")
    return out


def _page(request: Request, f: dict | None = None, zprava: str | None = None, chybne: list[str] = (), status: int = 200) -> HTMLResponse:
    data = config.path().read_bytes()
    cfg = config.parse(data.decode("utf-8"))
    return tpl.TemplateResponse(request, "admin/prohlaseni.html", {
        "f": f or _ted(cfg.portal), "VZORY": texty.VZORY, "NAZVY": NAZVY, "DELKY": DELKY, "zprava": zprava, "chybne": chybne, "otisk": config.otisk_dat(data)},
        status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/prohlaseni", response_class=HTMLResponse)
def prohlaseni_page(request: Request):
    admin.prihlaseny(request)
    return _page(request)


async def _form(request: Request):
    return {k: v for k, v in (await request.form()).items() if isinstance(v, str)}


@router.post("/prohlaseni", response_class=HTMLResponse)
def prohlaseni_uloz(request: Request, form=Depends(_form)):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    data = config.path().read_bytes()
    text = data.decode("utf-8")
    cfg = config.parse(text)
    f = {k: "\n\n".join(_odstavce(form.get(k, "")[:n])) if k == "o_projektu" else " ".join(form.get(k, "")[:n].split()) for k, n in DELKY.items()}
    f["oficialni"] = form.get("oficialni") == "1"
    if form.get("vzor") in texty.VZORY:
        obec = cfg.uzemi.obec
        k = form["vzor"]
        return _page(request, {**texty.vzor(k, cfg.portal.nazev, obec.v or f"v obci {obec.nazev}", obec.genitiv or obec.nazev), "oficialni": k == "mesto"},
                     f"Vložené jsou vzorové texty „{texty.VZORY[k]}“. Ještě nejsou uložené, upravte je a klepněte na Uložit.")
    if form.get("otisk") != config.otisk_dat(data):
        return _page(request, f, chybne=["Konfiguraci mezitím někdo změnil. Zkontrolujte texty a uložte znovu."], status=409)
    if chybne := chyby(f):
        return _page(request, f, chybne=chybne, status=422)
    ted, novy = _ted(cfg.portal), text
    zmeny = [k for k in f if f[k] != ted[k]]
    if "oficialni" in zmeny:                                # a made-up text would change with it; what the operator saw stays
        zmeny += [k for k in ("paticka", "nahlasit") if k not in zmeny and not getattr(cfg.portal, k)]
    try:
        for k in zmeny:
            novy = formular.odstavce(novy, ["portal", k], _odstavce(f[k])) if k == "o_projektu" else formular.hodnota(novy, ["portal", k], f[k])
        if not zmeny:
            return _page(request, f, chybne=["Nic se nezměnilo."], status=422)
        admin.save(novy, config.otisk_dat(data))
    except formular.NejdeUpravit as e:
        return _page(request, f, chybne=[str(e)], status=422)
    except config.ConfigError as e:
        return _page(request, f, chybne=[x for _, x in e.errors], status=422)
    except admin.Zmeneno:
        return _page(request, f, chybne=["Konfiguraci mezitím někdo změnil, zkuste to znovu."], status=409)
    except OSError as e:
        return _page(request, f, chybne=[f"Do konfigurace nejde zapsat: {e}"], status=500)
    log.info("administrace: %s změnil(a) prohlášení: %s", kdo, ", ".join(zmeny))
    return RedirectResponse("/admin/konfigurace?stav=prohlaseni", status_code=303)
