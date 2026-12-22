"""Administration: the configuration as a text file edited in the browser (like Frigate).

- `ADMIN_TOKEN` in the environment turns it on; without it every /admin URL is 404.
- Sign-in with the token sets a cookie for /admin only (HttpOnly, SameSite=Strict); the rest of
  the portal stays cookie-free. Every POST also checks that it comes from this site (Origin).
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
import hashlib
import hmac
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from .. import config
from ..spolecne import cas
from .render import tpl

router = APIRouter(prefix="/admin", include_in_schema=False)
COOKIE = "petka_admin"
_VERSION = re.compile(r"^\d{8}-\d{6}(-\d+)?\.yaml$")


def token() -> str | None:
    return os.environ.get("ADMIN_TOKEN") or None


def _sig(t: str) -> str:
    return hmac.new(t.encode(), b"petka-admin-v1", hashlib.sha256).hexdigest()


def signed_in(request: Request) -> bool:
    t = token()
    c = request.cookies.get(COOKIE)
    return bool(t and c and hmac.compare_digest(c, _sig(t)))


def _guard(request: Request, write: bool = False) -> None:
    if not token():
        raise HTTPException(404)
    if not signed_in(request):
        raise HTTPException(401, "Nejste přihlášeni.")
    if write:
        origin = request.headers.get("origin")       # behind a proxy the scheme may differ: compare hosts
        if origin and urlparse(origin).netloc != request.headers.get("host"):
            raise HTTPException(403, "Požadavek nepřišel z této stránky.")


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


@router.get("/prihlaseni", response_class=HTMLResponse)
def login_page(request: Request, chyba: bool = False):
    if not token():
        raise HTTPException(404)
    return tpl.TemplateResponse(request, "admin/login.html", {"chyba": chyba}, headers={"Cache-Control": "no-store"})


@router.post("/prihlaseni")
def login(request: Request, heslo: str = Form("")):
    t = token()
    if not t:
        raise HTTPException(404)
    if not hmac.compare_digest(heslo.encode(), t.encode()):
        time.sleep(1)                              # slows down guessing; use a long random token
        return RedirectResponse("/admin/prihlaseni?chyba=1", status_code=303)
    r = RedirectResponse("/admin", status_code=303)
    r.set_cookie(COOKIE, _sig(t), httponly=True, samesite="strict", secure=_secure(request), path="/admin",
                 max_age=12 * 3600)
    return r


@router.post("/odhlaseni")
def logout(request: Request):
    _guard(request, write=True)
    r = RedirectResponse("/admin/prihlaseni", status_code=303)
    r.delete_cookie(COOKIE, path="/admin")
    return r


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
    return tpl.TemplateResponse(request, "admin/config.html", {
        "text": text, "path": p, "writable": os.access(p.parent, os.W_OK), "versions": versions()[:30],
        "errors": _errors(text) if text else [], "runs": runs, "sources": config.get().zdroje,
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
