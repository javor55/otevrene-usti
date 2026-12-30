"""The e-mail's part of Můj přehled on the web: asking for it, confirming, changing and leaving (petka.ulice.odbery).

A link from a message only shows a page; what changes something is a button on it, so a program that opens links in the mail to
check them neither confirms nor unsubscribes anybody. The exception is made for it: List-Unsubscribe sends a POST."""

import datetime as dt
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, posta
from ..web.relace import Pokusy
from . import feed, odbery

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)
limit = Pokusy(na_adresu=5, celkem=60, okno=60 * 60)
HLAVICKY = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}


def _zpet(streets, kinds, **kw) -> RedirectResponse:
    from .web import _vychozi
    q = {"ulice": ",".join(s for _, s in streets)} if streets else {}
    if not _vychozi(kinds):
        q["co"] = ",".join(kinds)
    return RedirectResponse("/muj-prehled?" + urlencode({**q, **kw}, safe=",") + "#email", status_code=303, headers=HLAVICKY)


@pages.post("/muj-prehled/email")
def zadost(request: Request, email: str = Form(""), ulice: list[str] = Form(default=[]), co: list[str] = Form(default=[]), web: str = Form("")):
    """Ask for the morning e-mail. The answer is the same whether the address already follows something or not."""
    from ..web.admin import _own_origin
    from .web import _origin, _picked
    _own_origin(request)
    streets, kinds = _picked(request, ulice, co)
    if not posta.zapnuto():
        raise HTTPException(404)
    if not streets and "mesto" not in kinds:
        return _zpet(streets, kinds, stav="vyber")
    if web:                                                  # a field people don't see: a robot filled it in
        return _zpet(streets, kinds, stav="potvrdit")
    if not (adresa := posta.adresa(email)):
        return _zpet(streets, kinds, stav="adresa")
    if limit.zkus(request.client.host if request.client else None):
        return _zpet(streets, kinds, stav="moc")
    with db.pool().connection() as conn:
        token = odbery.zadej(conn, adresa, request.state.obvod.id, [s for _, s in streets], kinds, dt.datetime.now(feed.TZ))
    if token:
        predmet, text, telo = odbery.potvrzeni(_origin(), token, [n for n, _ in streets], [n for k, n, _ in feed.KINDS if k in kinds])
        try:
            with posta.Schranka() as s:
                s.posli(adresa, predmet, text, telo)
        except posta.Chyba as e:
            log.error("potvrzovací e-mail neodešel: %s", e)
            return _zpet(streets, kinds, stav="nejde")
    return _zpet(streets, kinds, stav="potvrdit")


def _radek(conn, token: str) -> dict:
    r = odbery.najdi(conn, token, dt.datetime.now(feed.TZ))
    if not r:
        raise HTTPException(410, "Odkaz už neplatí.")
    return r


def _strana(request: Request, stav: str, r: dict | None = None, status: int = 200) -> HTMLResponse:
    from ..web.render import tpl
    from .web import _names
    ctx = {"stav": stav, "r": r, "streets": [], "druhy": []}
    if r:
        v = r["ceka"] if r["k_potvrzeni"] else r
        jmena = _names(v["obvod"] or request.state.obvod.id)
        ctx |= {"streets": [(jmena[s], s) for s in v["streets"] if s in jmena], "druhy": [(k, n) for k, n, _ in feed.KINDS if k in v["kinds"]]}
    return tpl.TemplateResponse(request, "ulice/odber.html", ctx, status_code=status, headers=HLAVICKY)


@pages.get("/muj-prehled/e/{token}", response_class=HTMLResponse)
@pages.get("/muj-prehled/e/{token}/zrusit", response_class=HTMLResponse)
def stranka(request: Request, token: str, stav: str = ""):
    with db.pool().connection() as conn:
        r = odbery.najdi(conn, token, dt.datetime.now(feed.TZ))
    if not r:
        return _strana(request, "neplati", status=410)
    if request.url.path.endswith("/zrusit"):
        return _strana(request, "zrusit", r)
    return _strana(request, "potvrdit" if r["k_potvrzeni"] else "zmeneno" if stav == "zmeneno" else "sprava", r)


@pages.post("/muj-prehled/e/{token}/potvrdit", response_class=HTMLResponse)
def potvrd(request: Request, token: str):
    from .web import _names, _sources
    now = dt.datetime.now(feed.TZ)
    with db.pool().connection() as conn:
        r = _radek(conn, token)
        if r["k_potvrzeni"]:
            c, jmena = r["ceka"], _names(r["ceka"]["obvod"])
            odbery.nastav(conn, r["id"], c["obvod"], [(jmena[s], s) for s in c["streets"] if s in jmena], c["kinds"], _sources(c["obvod"]), now)
        r = _radek(conn, r["token"])
    return _strana(request, "hotovo", r)


@pages.post("/muj-prehled/e/{token}/zmenit")
def zmen(request: Request, token: str, ulice: list[str] = Form(default=[]), co: list[str] = Form(default=[])):
    from .web import _picked, _sources
    streets, kinds = _picked(request, ulice, co)
    if not streets and "mesto" not in kinds:
        return _zpet(streets, kinds, stav="vyber", odber=token)
    with db.pool().connection() as conn:
        r = _radek(conn, token)
        if r["k_potvrzeni"]:
            raise HTTPException(410, "Odkaz už neplatí.")
        obvod = request.state.obvod.id
        odbery.nastav(conn, r["id"], obvod, streets, kinds, _sources(obvod), dt.datetime.now(feed.TZ))
    return RedirectResponse(f"/muj-prehled/e/{token}?stav=zmeneno", status_code=303, headers=HLAVICKY)


@pages.post("/muj-prehled/e/{token}/zrusit", response_class=HTMLResponse)
def zrus(request: Request, token: str):
    """The button, and the one-click unsubscribe of mail programs (RFC 8058): done even when it was done before."""
    with db.pool().connection() as conn:
        odbery.zrus(conn, token)
    return _strana(request, "zruseno")
