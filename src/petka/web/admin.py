"""Administration: the configuration as a text file edited in the browser (like Frigate).

- `ADMIN_TOKEN` in the environment turns it on; without it (or with one shorter than
  `MIN_TOKEN`) every /admin URL is 404.
- Sign-in with the token opens a session (petka.web.relace) and sets its cookie for /admin only
  (HttpOnly, SameSite=Lax, so that a link from a notification finds the administrator signed in);
  the rest of the portal stays cookie-free. Every POST also checks that it comes from this site
  (Origin). Wrong attempts are limited: 429 with Retry-After.
- Cards of the úřední deska waiting for a person are reviewed at /admin/deska; the pages belong
  to that section (petka.uredni_deska.web), only the sign-in is from here (`prihlaseny`).
- The editor validates on the server as you type (`/admin/api/kontrola`) with the same models
  as `petka config validate`; an invalid file is never written.
- Saving keeps the previous file in `config/historie/` (one file per version, newest first in
  the list) and can restore any of them.
- „Vyzkoušet zdroj“ downloads one source of the text in the editor (saved or not) and shows the
  records it would store, without touching the database.
- The configuration is read at start-up: a saved change takes effect after a restart of the
  web and the jobs (the page says so).
"""

import datetime as dt
import hmac
import logging
import os
import re
from pathlib import Path
from urllib.parse import quote, urlparse

import psycopg
import psycopg_pool
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from .. import config
from ..spolecne import cas
from . import relace
from .render import tpl

log = logging.getLogger("petka.admin")

router = APIRouter(prefix="/admin", include_in_schema=False)
COOKIE = "petka_admin"
_VERSION = re.compile(r"^\d{8}-\d{6}(-\d+)?\.yaml$")


MIN_TOKEN = 16
_KAM = re.compile(r"^/admin(/deska(/[a-z0-9][a-z0-9_-]*)?)?$")     # where a sign-in may lead


def token() -> str | None:
    t = os.environ.get("ADMIN_TOKEN", "").strip()
    return t if len(t) >= MIN_TOKEN else None


def zkontroluj() -> None:
    """At the web's start: say why /admin is off although a token is set."""
    if os.environ.get("ADMIN_TOKEN", "").strip() and not token():
        log.error("ADMIN_TOKEN má méně než %d znaků: administrace /admin je vypnutá. "
                  "Nový vygeneruje: openssl rand -hex 24", MIN_TOKEN)


def _relace(request: Request) -> dict | None:
    t, c = token(), request.cookies.get(COOKIE)
    if not (t and c):
        return None
    try:
        return relace.najdi(t, c)
    except (psycopg.OperationalError, psycopg_pool.PoolTimeout):
        log.exception("administrace: relaci nejde ověřit")
        raise HTTPException(503, "Databáze neodpovídá, přihlášení teď nejde ověřit.") from None


def signed_in(request: Request) -> bool:
    return _relace(request) is not None


def _own_origin(request: Request) -> None:
    origin = request.headers.get("origin")       # behind a proxy the scheme may differ: compare hosts
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Požadavek nepřišel z této stránky.")


def _guard(request: Request, write: bool = False) -> None:
    if not token():
        raise HTTPException(404)
    if not signed_in(request):
        raise HTTPException(401, "Nejste přihlášeni.")
    if write:
        _own_origin(request)


def prihlaseny(request: Request) -> str:
    """Who is signed in, for pages of the sections under /admin; anybody else goes to the sign-in
    and from there back to the page."""
    if not token():
        raise HTTPException(404)
    r = _relace(request)
    if r is None:
        path = request.url.path if request.method == "GET" else request.url.path.rsplit("/", 1)[0]
        kam = path if _KAM.match(path) else "/admin/deska"
        raise HTTPException(303, "Přihlaste se.", headers={"Location": f"/admin/prihlaseni?kam={quote(kam, safe='/')}",
                                                           "Cache-Control": "no-store"})
    return r["jmeno"] or "správce"


def history_dir() -> Path:
    return Path(os.environ.get("CONFIG_HISTORY") or config.path().parent / "historie")


def versions() -> list[dict]:
    d = history_dir()
    if not d.exists():
        return []
    out = []
    for f in sorted(d.iterdir(), reverse=True):
        if _VERSION.match(f.name):
            out.append({"name": f.name, "when": dt.datetime.strptime(f.name[:15], "%Y%m%d-%H%M%S"),
                        "size": f.stat().st_size})
    return out


def validate(text: str) -> config.Config:
    """The configuration as the portal would start with it, or ConfigError."""
    from ..sections import config_errors
    cfg = config.parse(text, "editor")
    errors = config_errors(cfg)
    if errors:
        raise config.ConfigError("editor", errors)
    return cfg


def save(text: str) -> Path:
    """Write a valid configuration; the current file goes to the history first."""
    validate(text)                                # raises ConfigError: nothing is written
    p = config.path()
    if p.exists():
        d = history_dir()
        d.mkdir(parents=True, exist_ok=True)
        stamp = cas.ted().strftime("%Y%m%d-%H%M%S")
        name, n = f"{stamp}.yaml", 1
        while (d / name).exists():
            name, n = f"{stamp}-{n}.yaml", n + 1
        (d / name).write_bytes(p.read_bytes())
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(p)
    return p


def _errors(text: str) -> list[dict]:
    try:
        validate(text)
        return []
    except config.ConfigError as e:
        return [{"kde": loc or "(celek)", "chyba": msg} for loc, msg in e.errors]


def _secure(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def _login(request: Request, kam: str = "", jmeno: str = "", chyba: str | None = None, status: int = 200,
           headers: dict | None = None):
    return tpl.TemplateResponse(request, "admin/login.html", {
        "chyba": chyba, "kam": kam if _KAM.match(kam) else "/admin", "jmeno": jmeno,
    }, status_code=status, headers={"Cache-Control": "no-store", **(headers or {})})


@router.get("/prihlaseni", response_class=HTMLResponse)
def login_page(request: Request, kam: str = ""):
    if not token():
        raise HTTPException(404)
    return _login(request, kam)


@router.post("/prihlaseni")
def login(request: Request, heslo: str = Form(""), jmeno: str = Form(""), kam: str = Form("")):
    t = token()
    if not t:
        raise HTTPException(404)
    _own_origin(request)
    jmeno = " ".join(jmeno.split())[:80]
    host = request.client.host if request.client else None
    if wait := relace.pokusy.zkus(host):
        minut = -(-wait // 60)
        return _login(request, kam, jmeno, f"Příliš mnoho pokusů. Zkuste to znovu za {minut} min.", 429,
                      {"Retry-After": str(wait)})
    if not hmac.compare_digest(heslo.encode(), t.encode()):
        log.warning("administrace: přihlášení se špatným tokenem")       # without the address: we keep none
        return _login(request, kam, jmeno, "Token nesouhlasí.", 401)
    relace.pokusy.uspech(host)
    try:
        cookie = relace.zaloz(t, jmeno or None)
    except (psycopg.OperationalError, psycopg_pool.PoolTimeout):
        log.exception("administrace: relaci nejde založit")
        return _login(request, kam, jmeno, "Databáze neodpovídá, přihlásit se teď nejde. Zkuste to za chvíli.", 503)
    r = RedirectResponse(kam if _KAM.match(kam) else "/admin", status_code=303)
    r.set_cookie(COOKIE, cookie, httponly=True, samesite="lax", secure=_secure(request), path="/admin",
                 max_age=relace.TRVANI)
    return r


@router.post("/odhlaseni")
def logout(request: Request):
    _guard(request, write=True)
    relace.zrus(token(), request.cookies[COOKIE])
    r = RedirectResponse("/admin/prihlaseni", status_code=303)
    r.delete_cookie(COOKIE, path="/admin")
    return r


def _cekajici_karty() -> int | None:
    """Cards of the úřední deska waiting for a person; None = the section is off."""
    from ..sections import enabled
    if not enabled("uredni-deska"):
        return None
    from ..uredni_deska import queries
    return queries.waiting()


@router.get("", response_class=HTMLResponse)
def home(request: Request):
    if not token():
        raise HTTPException(404)
    if not signed_in(request):
        return RedirectResponse("/admin/prihlaseni", status_code=303)
    p = config.path()
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    try:
        from ..zdroje import queries
        runs = queries.behy()
    except Exception:
        runs = {}
    try:
        cards = _cekajici_karty()
    except Exception:
        log.exception("administrace: počet čekajících karet")
        cards = None
    return tpl.TemplateResponse(request, "admin/config.html", {
        "text": text, "path": p, "writable": os.access(p.parent, os.W_OK), "versions": versions()[:30],
        "errors": _errors(text) if text else [], "runs": runs, "sources": config.get().zdroje, "cards": cards,
    }, headers={"Cache-Control": "no-store"})


class Text(BaseModel):
    text: str
    zdroj: str | None = None


@router.post("/api/kontrola")
def check(request: Request, body: Text):
    _guard(request, write=True)
    return {"chyby": _errors(body.text)}


@router.post("/api/ulozit")
def store(request: Request, body: Text):
    _guard(request, write=True)
    errs = _errors(body.text)
    if errs:
        return JSONResponse({"ulozeno": False, "chyby": errs}, status_code=422)
    try:
        save(body.text)
    except OSError as e:
        return JSONResponse({"ulozeno": False, "chyby": [{"kde": "(soubor)", "chyba": str(e)}]}, status_code=500)
    return {"ulozeno": True, "chyby": [], "poznamka": "Uloženo. Změna se projeví po restartu webu a úloh."}


@router.get("/api/verze/{name}")
def version(request: Request, name: str):
    _guard(request)
    if not _VERSION.match(name):
        raise HTTPException(404)
    f = history_dir() / name
    if not f.exists():
        raise HTTPException(404)
    return {"name": name, "text": f.read_text(encoding="utf-8")}


@router.post("/api/vyzkouset")
def try_source(request: Request, body: Text):
    """Try one source of the text in the editor (not necessarily saved)."""
    _guard(request, write=True)
    try:
        c = config.parse(body.text, "editor")
    except config.ConfigError as e:
        return JSONResponse({"chyba": "Konfigurace není platná: " + "; ".join(f"{a}: {b}" for a, b in e.errors)},
                            status_code=422)
    z = next((z for z in c.zdroje if z.id == body.zdroj), None)
    if not z:
        return JSONResponse({"chyba": f"Zdroj {body.zdroj!r} v konfiguraci není."}, status_code=404)
    from ..zdroje import jobs
    return jobs.zkusit(z, limit=20)


@router.get("/api/schema")
def schema(request: Request):
    _guard(request)
    return config.schema()
