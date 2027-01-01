"""Administration: the configuration as a text file edited in the browser (like Frigate). The sign-in
leads to /admin, the overview of what waits (petka.web.prehled); the editor is /admin/konfigurace.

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
- „Základní nastavení“ (petka.web.formular) is a form over the same text: it changes single values in
  it and saves it the same way, for people who don't want to read YAML.
- „Vyzkoušet zdroj“ downloads one source of the text in the editor (saved or not) and shows the
  records it would store, without touching the database.
- The editor sends the fingerprint of the file it was opened with: a file changed meanwhile by
  somebody else is not overwritten (409 with the difference). Overwriting is saving again with the
  fingerprint the 409 brought, so it can only replace the version the person has seen.
- The configuration is read at start-up. „Použít změny“ tries the start aside and then restarts the
  web's process; the scheduler takes the file over by itself (petka.prevzeti).
- /admin/ulohy: the scheduled tasks, their last runs and what they are doing now with its log
  (petka.beh.zivot), start, stop and pause, trials, the state of the language model and the
  documents of the usnesení put aside after repeated failures.
- /admin/zalohy: the backups (petka.zaloha) and their download.
"""

import contextlib
import datetime as dt
import difflib
import fcntl
import hmac
import logging
import os
import re
from pathlib import Path
from urllib.parse import quote, urlparse

import psycopg
import psycopg_pool
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel

from .. import config, prevzeti
from ..spolecne import cas
from . import formular, relace
from .render import tpl

log = logging.getLogger("petka.admin")

router = APIRouter(prefix="/admin", include_in_schema=False)
COOKIE = "petka_admin"
_VERSION = re.compile(r"^\d{8}-\d{6}(-\d+)?\.yaml$")


MIN_TOKEN = 16
_KAM = re.compile(r"^/admin(/ulohy(/[a-z0-9][a-z0-9_-]*)?|/zalohy|/ohlasy|/konfigurace|/zdroj|/deska(/[a-z0-9][a-z0-9_-]*(/upravit)?)?)?$")     # where a sign-in may lead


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
        kam = path if _KAM.match(path) else "/".join(path.split("/")[:3])
        raise HTTPException(303, "Přihlaste se.", headers={"Location": f"/admin/prihlaseni?kam={quote(kam, safe='/')}",
                                                           "Cache-Control": "no-store"})
    return r["jmeno"] or "správce"


def history_dir() -> Path:
    return Path(os.environ.get("CONFIG_HISTORY") or config.path().parent / "historie")


def _kdy_verze(name: str) -> str:
    return dt.datetime.strptime(name[:15], "%Y%m%d-%H%M%S").isoformat(sep=" ")


def versions() -> list[dict]:
    d = history_dir()
    if not d.exists():
        return []
    out = []
    for f in sorted(d.iterdir(), reverse=True):
        if _VERSION.match(f.name):
            out.append({"name": f.name, "when": _kdy_verze(f.name),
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


class Zmeneno(Exception):
    """The file is not the one the editor was opened with."""


@contextlib.contextmanager
def _zamek():
    """One writer at a time, across processes: between comparing the file and replacing it."""
    d = history_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".zamek", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield d


def save(text: str, otisk: str) -> str | None:
    """Write a valid configuration in place of the version `otisk` ("" = no file yet); that version
    goes to the history first. Returns its name there."""
    validate(text)                                # raises ConfigError: nothing is written
    p = config.path()
    with _zamek() as d:
        if config.otisk() != otisk:
            raise Zmeneno
        name = None
        if p.exists():
            stamp = cas.ted().strftime("%Y%m%d-%H%M%S")
            name, n = f"{stamp}.yaml", 1
            while (d / name).exists():
                name, n = f"{stamp}-{n}.yaml", n + 1
            (d / name).write_bytes(p.read_bytes())
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(p)
    return name


def _errors(text: str) -> list[dict]:
    try:
        validate(text)
        return []
    except config.ConfigError as e:
        return [{"kde": loc or "(celek)", "chyba": msg, "radek": formular.radek(text, loc)} for loc, msg in e.errors]


def _pred_spustenim(text: str) -> list[tuple[str, str]]:
    """What is left before the portal goes public, by the saved file."""
    try:
        return config.pred_spustenim(config.parse(text))
    except config.ConfigError:
        return []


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


@router.get("/konfigurace", response_class=HTMLResponse)
def editor(request: Request, stav: str = ""):
    prihlaseny(request)
    from . import vzor
    p = config.path()
    data = p.read_bytes() if p.exists() else None
    text = data.decode("utf-8") if data else ""
    try:
        from ..zdroje import queries
        runs = queries.behy()
    except Exception:
        runs = {}
    return tpl.TemplateResponse(request, "admin/config.html", {
        "otisk": config.otisk_dat(data) if data is not None else "", "bezi": config.otisk_behu(),
        "jde_pouzit": prevzeti.server is not None, "text": text, "path": p, "writable": os.access(p.parent, os.W_OK), "versions": versions()[:30],
        "errors": _errors(text) if text else [], "pole": formular.pole(), "sekce_pole": formular.sekce_pole(),
        "hodnoty": formular.hodnoty(text), "runs": runs, "sources": config.get().zdroje,
        "zprava": {"zdroj": "Zdroj je v konfiguraci. Začne se stahovat sám, na webu se objeví po tlačítku Použít změny.",
                   "posta": "Nastavení e-mailu je uložené. Začne platit po tlačítku Použít změny.",
                   "prohlaseni": "Prohlášení jsou uložená. Klepněte na Použít změny, ať je uvidí i návštěvníci.",
                   "vzhled": "Vzhled je uložený. Klepněte na Použít změny, ať ho uvidí i návštěvníci.",
                   "vzor": "Doplněno. Klepněte na Použít změny, ať se nové části objeví na webu. Data k nim se začnou stahovat sama do několika minut."}.get(stav),
        "vzor": vzor.pocet(), "spusteni": _pred_spustenim(text),
    }, headers={"Cache-Control": "no-store"})


class Text(BaseModel):
    text: str
    zdroj: str | None = None
    otisk: str | None = None      # the version the editor was opened with


@router.post("/api/kontrola")
def check(request: Request, body: Text):
    _guard(request, write=True)
    return {"chyby": _errors(body.text), "hodnoty": formular.hodnoty(body.text), "varovani": [
        {"kde": kde, "chyba": f"proměnná {name} není nastavená (.env na serveru)"} for kde, name in config.nenastavene(body.text)]}


class Zmeny(BaseModel):
    text: str
    zmeny: dict[str, bool | str]


@router.post("/api/formular")
def form(request: Request, body: Zmeny):
    """The text of the editor with the form's changes. Nothing is written: the page then saves the
    text like any other (`/api/ulozit`)."""
    _guard(request, write=True)
    try:
        text = formular.zapis(body.text, body.zmeny)
    except formular.NejdeUpravit as e:
        return JSONResponse({"chyby": [{"kde": "", "chyba": str(e), "radek": None}]}, status_code=422)
    return {"text": text, "chyby": _errors(text)}


@router.post("/api/ulozit")
def store(request: Request, body: Text):
    _guard(request, write=True)
    errs = _errors(body.text)
    if errs:
        return JSONResponse({"ulozeno": False, "chyby": errs}, status_code=422)
    try:
        name = save(body.text, body.otisk or "")
    except Zmeneno:
        p = config.path()
        data = p.read_bytes() if p.exists() else b""
        ted = data.decode("utf-8", "replace")
        diff = difflib.unified_diff(ted.splitlines(), body.text.splitlines(), "v souboru", "v editoru", lineterm="", n=2)
        return JSONResponse({"ulozeno": False, "chyby": [], "konflikt": True, "text": ted, "rozdil": "\n".join(diff),
                             "otisk": config.otisk_dat(data) if data else ""}, status_code=409)
    except OSError as e:
        return JSONResponse({"ulozeno": False, "chyby": [{"kde": "(soubor)", "chyba": str(e)}]}, status_code=500)
    return {"ulozeno": True, "chyby": [], "otisk": config.otisk_dat(body.text.encode()),
            "verze": {"name": name, "when": _kdy_verze(name)} if name else None}


@router.get("/api/stav")
def state(request: Request):
    """Which configuration runs and which is saved (the page waits by it for the restart)."""
    _guard(request)
    return {"bezi": config.otisk_behu(), "soubor": config.otisk()}


@router.post("/api/pouzit")
def apply(request: Request):
    """Restart this web with the saved file, if the web would start with it."""
    _guard(request, write=True)
    if prevzeti.server is None:
        raise HTTPException(409, "Tenhle web se umí znovu spustit jen pod `petka serve`; restartujte ho na serveru.")
    if chyba := prevzeti.zkouska("petka.web.app"):
        return JSONResponse({"detail": f"S uloženou konfigurací by web nenaběhl, běží dál se starou: {chyba}"},
                            status_code=422)
    log.info("administrace: web se spouští znovu s uloženou konfigurací")
    return JSONResponse({"otisk": config.otisk()}, background=BackgroundTask(prevzeti.pozadat))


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


# --- tasks ------------------------------------------------------------------------------------

def _hm(t: dt.datetime | None) -> str:
    return f"{cas.mistni(t):%-d. %-m. %H:%M}" if t else ""


def _trvani(b: dict) -> str:
    return _doba((b["konec"] - b["zacatek"]).total_seconds()) if b.get("konec") else ""


def _doba(s: float) -> str:
    return f"{int(s)} s" if s < 120 else f"{round(s / 60)} min" if s < 7200 else f"{int(s // 3600)} h {int(s % 3600 // 60)} min"


def _ulohy_ted() -> tuple[list, list]:
    """(tasks that run, tasks switched off) by the file as it is now: the scheduler takes a change
    over by itself, the web's own configuration may be older."""
    from ..beh import ulohy
    have = ulohy._provided()
    try:
        cfg = config.load()
    except (config.ConfigError, OSError):
        return ulohy.ULOHY, []
    return ulohy.sestavit(cfg, have), ulohy.vypnute(cfg, have)


def _bezi(name: str, now: dt.datetime) -> dict | None:
    """What a running task is doing, for the page and for its refreshing."""
    from ..beh import zivot
    b = zivot.bezi(name)
    if not b:
        return None
    p = b.get("postup")
    return {"od": _hm(b["zacatek"]), "doba": _doba((now - b["zacatek"]).total_seconds()), "log": b["log"],
            "postup": f"{p['i']} z {p['z']}" if p else "", "co": p["co"] if p else "", "zastavuje": b["zastavuje"]}


def ulohy_stav(conn, now: dt.datetime | None = None) -> list[dict]:
    """Every task: schedule, next run, last run, a request that waits, what it is doing. Those the
    configuration switched off and those run only on request come with `druh` vypnuta | rucni."""
    from ..beh import cron, pozadavky, rozvrh, ulohy
    now = now or cas.ted()
    last = {r["uloha"]: r for r in conn.execute(
        "SELECT DISTINCT ON (uloha) uloha, zacatek, konec, ok, souhrn, polozky, chyby FROM beh "
        "ORDER BY uloha, zacatek DESC").fetchall()}
    asked = pozadavky.posledni(conn)
    zapnute, vypnute = _ulohy_ted()
    out = []
    for druh, u in [*(("", u) for u in zapnute if u.rozvrh), *(("vypnuta", u) for u in vypnute),
                    *(("rucni", u) for u in ulohy.NA_VYZADANI)]:
        b, p = last.get(u.name), asked.get(u.name)
        ceka = bool(p and not p["prevzato"])
        naveze = p["od"] if ceka and p["od"] and p["od"] > now else None
        ceka = ceka and not naveze
        out.append({
            "id": u.name, "popis": u.popis, "rozvrh": u.rozvrh, "slovy": rozvrh.slovy(u.rozvrh) if u.rozvrh else "", "druh": druh, "model": u.model,
            "pristi": cron.parse(u.rozvrh).next(now) if u.rozvrh else None,
            "beh": b and {**b, "kdy": _hm(b["zacatek"]), "trvani": _trvani(b)},
            "pozde": bool(not druh and b and b["konec"] and now - b["konec"] > u.mezera),
            "ceka": ceka, "dlouho": ceka and now - (p["od"] or p["vytvoreno"]) > dt.timedelta(minutes=2),
            "naveze": _hm(naveze), "bezi": _bezi(u.name, now),
        })
    return sorted(out, key=lambda x: (x["druh"], x["pristi"].timestamp() if x["pristi"] else 0))


def _otisk_uloh(conn, uloha: str = "") -> str:
    """Changes when a task (or this one) is asked for, starts or ends: then the page is worth
    loading again. A run may be over between two questions, so „what runs now“ would not do."""
    r = conn.execute("SELECT (SELECT max(id) FROM beh WHERE uloha <> 'hlidac' AND %(u)s IN ('', uloha)) AS beh, "
                     "(SELECT string_agg(id::text, ',' ORDER BY id) FROM beh_pozadavky "
                     " WHERE prevzato IS NULL AND (od IS NULL OR od <= now()) AND %(u)s IN ('', uloha)) AS ceka",
                     {"u": uloha}).fetchone()
    from ..beh import zivot
    bezi = zivot.bezici()
    return f"{r['beh']}/{r['ceka']}/{','.join(n for n in bezi if uloha in ('', n))}"


def _planovac(conn) -> dt.datetime | None:
    """When the scheduler was last seen: its watchdog's last run (every 15 minutes)."""
    return conn.execute("SELECT max(konec) AS t FROM beh WHERE uloha = 'hlidac'").fetchone()["t"]


def _odlozene() -> list[dict]:
    from ..sections import enabled
    if not enabled("usneseni"):
        return []
    from ..usneseni import jobs
    return jobs.odlozene()


def _model(conn) -> dict:
    """The language model: what is set (never a key), whether its service answers, what it has used."""
    from .. import llm
    from ..beh import zivot
    s = conn.execute("SELECT coalesce(sum(dotazu), 0) AS dotazu, coalesce(sum(tokenu_vstup), 0) AS vstup, "
                     "coalesce(sum(tokenu_vystup), 0) AS vystup FROM beh WHERE zacatek > now() - interval '30 days'").fetchone()
    v = zivot.model_vypadek()
    e = os.environ
    return {"chybi": llm.problem(), "sluzba": llm.label()[1] or e.get("LLM_BACKEND", ""),
            "hlavni": e.get("LLM_CLI_MODEL") if e.get("LLM_BACKEND") == "claude-cli" else e.get("LLM_MODEL"),
            "deska": e.get("LLM_DESKA_MODEL"), "kontrola": e.get("LLM_REVIEW_MODEL"), "tarif": e.get("LLM_TARIF"),
            "vypadek": v and {"duvod": v["duvod"], "od": _hm(dt.datetime.fromisoformat(v["od"]))},
            **{k: f"{int(n):,}".replace(",", "\u00a0") for k, n in s.items()}}


STAVY = {"zadano": "Úloha čeká na plánovač, spustí ji do minuty.", "ceka": "Úloha už na spuštění čeká.",
         "uvolneno": "Dokument se zkusí znovu při příštím běhu úlohy „update“.",
         "neni": "Dokument už mezi odloženými není.",
         "zastavuje": "Úloha se zastavuje, co už je hotové, zůstane.", "nebezi": "Úloha už neběží.",
         "pozastaveno": "Úloha je pozastavená, sama se nespustí. Zapsalo se to do konfigurace.",
         "zapnuto": "Úloha se zase spouští podle rozvrhu. Zapsalo se to do konfigurace.",
         "rozvrh": "Uloženo, nový rozvrh platí do minuty. Zapsal se do konfigurace.",
         "nejde-rozvrh": "Rozvrh nejde ve vašem souboru změnit tlačítkem, upravte ulohy: v editoru konfigurace.",
         "nejde": "Úlohu nejde přepnout tlačítkem, upravte ulohy: v editoru konfigurace.",
         "smazano": "Vybrané zálohy jsou smazané a místo na disku je volné.", "nic-nevybrano": "Nejdřív zaškrtněte zálohy, které chcete smazat.",
         "nechat": "Uloženo. Starší zálohy smaže příští záloha, nebo je smažte hned v seznamu.", "nejde-nechat": "Počet záloh nejde ve vašem souboru změnit tlačítkem, upravte zalohy: v editoru konfigurace.",
         "zmeneno": "Konfiguraci mezitím někdo změnil, zkuste to znovu."}


@router.get("/ulohy", response_class=HTMLResponse)
def tasks_page(request: Request, stav: str = ""):
    prihlaseny(request)
    from .. import db
    with db.pool().connection() as conn:
        otisk, rows, videl, model = _otisk_uloh(conn), ulohy_stav(conn), _planovac(conn), _model(conn)
    chybi = videl is None or cas.ted() - videl > dt.timedelta(minutes=20)
    return tpl.TemplateResponse(request, "admin/ulohy.html", {
        "rows": [r for r in rows if r["druh"] != "rucni"], "rucni": [r for r in rows if r["druh"] == "rucni"],
        "videl": _hm(videl), "planovac_chybi": chybi, "odlozene": _odlozene(), "model": model, "otisk": otisk,
        "zprava": STAVY.get(stav), "pasmo": cas.pasmo().key,
    }, headers={"Cache-Control": "no-store"})


def _uloha(name: str) -> dict:
    from .. import db
    with db.pool().connection() as conn:
        otisk = _otisk_uloh(conn, name)
        for r in ulohy_stav(conn):
            if r["id"] == name:
                r["otisk"] = otisk
                r["behy"] = [{**b, "kdy": _hm(b["zacatek"]), "trvani": _trvani(b)} for b in conn.execute(
                    "SELECT zacatek, konec, ok, souhrn, dotazu FROM beh WHERE uloha = %s ORDER BY zacatek DESC LIMIT 20",
                    (name,)).fetchall()]
                return r
    raise HTTPException(404)


@router.get("/ulohy/{uloha}", response_class=HTMLResponse)
def task_page(request: Request, uloha: str, stav: str = "", zaznam: str = ""):
    prihlaseny(request)
    return _stranka_ulohy(request, uloha, stav, zaznam)


def _stranka_ulohy(request: Request, uloha: str, stav: str = "", zaznam: str = "", vyplneno: dict | None = None, chyba: str = ""):
    """One task; `vyplneno` and `chyba`: a schedule that could not be saved comes back as it was filled in."""
    from ..beh import cron, rozvrh, zivot
    u = _uloha(uloha)
    logy = zivot.logy(uloha)
    nazev = zaznam or (logy[0]["nazev"] if logy else "")
    text = zivot.text(uloha, nazev) if nazev else None
    if zaznam and text is None:
        raise HTTPException(404)
    po = {f"{b['zacatek'].astimezone(dt.UTC):%Y%m%dT%H%M%S}.log": b for b in u["behy"]}
    dalsi, t = [], cas.ted()
    if u["rozvrh"] and u["druh"] != "vypnuta":
        for _ in range(3):
            dalsi.append(t := cron.parse(u["rozvrh"]).next(t))
    try:
        vychozi = _vychozi_rozvrh(uloha)
    except (config.ConfigError, OSError):
        vychozi = None
    return tpl.TemplateResponse(request, "admin/uloha.html", {
        "u": u, "nazev": nazev, "text": text, "zprava": STAVY.get(stav), "dalsi": dalsi, "pasmo": cas.pasmo().key,
        "logy": [{**x, "kdy": _hm(x["zacatek"]), "beh": po.get(x["nazev"])} for x in logy],
        "R": rozvrh, "vychozi": vychozi, "pole": {**rozvrh.pole(u["rozvrh"]), **(vyplneno or {})} if vychozi else None, "chyba": chyba,
    }, status_code=400 if chyba else 200, headers={"Cache-Control": "no-store"})


def _vychozi_rozvrh(uloha: str) -> str | None:
    from ..beh import ulohy
    return ulohy.vychozi_rozvrh(config.load(), uloha)


@router.get("/ulohy/{uloha}/zaznam/{nazev}")
def task_log(request: Request, uloha: str, nazev: str):
    """A whole log as a text file."""
    prihlaseny(request)
    from ..beh import zivot
    _uloha(uloha)
    text = zivot.text(uloha, nazev, None)
    if text is None:
        raise HTTPException(404)
    return PlainTextResponse(text, headers={"Cache-Control": "no-store",
                                            "Content-Disposition": f'attachment; filename="{uloha}-{nazev}"'})


@router.get("/api/ulohy")
def tasks_state(request: Request, uloha: str = "", zaznam: str = ""):
    """For the pages' refreshing: what runs, and the end of the log of the task looked at."""
    _guard(request)
    from .. import db
    from ..beh import ulohy, zivot
    now = cas.ted()
    names = {u.name for u in [*sum(_ulohy_ted(), []), *ulohy.NA_VYZADANI]}
    if uloha and uloha not in names:
        raise HTTPException(404)
    with db.pool().connection() as conn:
        otisk = _otisk_uloh(conn, uloha)
    return JSONResponse({"otisk": otisk, "bezi": {n: s for n in zivot.bezici() if n in names and (s := _bezi(n, now))},
                         "text": zivot.text(uloha, zaznam) if zaznam else None}, headers={"Cache-Control": "no-store"})


def _zpet(uloha: str, stav: str, odkud: str) -> RedirectResponse:
    """Back to the page the button was on."""
    kam = {"uloha": f"/admin/ulohy/{uloha}", "zalohy": "/admin/zalohy"}.get(odkud, "/admin/ulohy")
    return RedirectResponse(f"{kam}?stav={stav}", status_code=303)


@router.post("/ulohy/spustit")
def run_task(request: Request, uloha: str = Form(), odkud: str = Form("")):
    kdo = prihlaseny(request)
    _own_origin(request)
    from ..beh import pozadavky, ulohy
    zapnute, vypnute = _ulohy_ted()
    if uloha not in {u.name for u in [*zapnute, *ulohy.NA_VYZADANI]} | ({u.name for u in vypnute} & ulohy.RUCNE_VZDY):
        raise HTTPException(404)
    return _zpet(uloha, "zadano" if pozadavky.pridat(uloha, kdo) else "ceka", odkud)


@router.post("/ulohy/zastavit")
def stop_task(request: Request, uloha: str = Form(), odkud: str = Form("")):
    prihlaseny(request)
    _own_origin(request)
    from ..beh import ulohy, zivot
    if uloha not in {u.name for u in [*sum(_ulohy_ted(), []), *ulohy.NA_VYZADANI]}:
        raise HTTPException(404)
    return _zpet(uloha, "zastavuje" if zivot.zastavit(uloha) else "nebezi", odkud)


@router.post("/ulohy/prepnout")
def switch_task(request: Request, uloha: str = Form(), zapnout: bool = Form(), odkud: str = Form("")):
    """Pause a task or let it run again: `ulohy: {<task>: {zapnuto}}` in the configuration, saved like
    any other change (history, one writer). The scheduler takes it over within a minute."""
    prihlaseny(request)
    _own_origin(request)
    from .. import db
    from ..beh import pozadavky
    zapnute, vypnute = _ulohy_ted()
    if uloha not in {u.name for u in (vypnute if zapnout else zapnute)}:
        return _zpet(uloha, "zapnuto" if zapnout else "pozastaveno", odkud) \
            if uloha in {u.name for u in [*zapnute, *vypnute]} else _nenalezeno()
    data = config.path().read_bytes()
    try:
        save(formular.prepni_ulohu(data.decode("utf-8"), uloha, zapnout), config.otisk_dat(data))
    except Zmeneno:
        return _zpet(uloha, "zmeneno", odkud)
    except (formular.NejdeUpravit, config.ConfigError) as e:
        log.warning("úlohu %s nejde přepnout: %s", uloha, e)
        return _zpet(uloha, "nejde", odkud)
    if not zapnout:
        with db.pool().connection() as conn:
            pozadavky.zrusit(conn, uloha)
    return _zpet(uloha, "zapnuto" if zapnout else "pozastaveno", odkud)


def _uloz_rozvrh(uloha: str, text: str) -> str:
    """`ulohy: {<task>: {rozvrh}}` in the configuration, saved like any other change; the scheduler takes it
    over within a minute. Returns the message (STAVY)."""
    data = config.path().read_bytes()
    try:
        save(formular.rozvrh_ulohy(data.decode("utf-8"), uloha, text), config.otisk_dat(data))
    except Zmeneno:
        return "zmeneno"
    except (formular.NejdeUpravit, config.ConfigError) as e:
        log.warning("rozvrh úlohy %s nejde uložit: %s", uloha, e)
        return "nejde-rozvrh"
    return "rozvrh"


@router.post("/ulohy/rozvrh")
async def task_schedule(request: Request):
    """When a task runs, from the form on its page; saving also switches a paused one on."""
    prihlaseny(request)
    _own_origin(request)
    from fastapi.concurrency import run_in_threadpool

    from ..beh import rozvrh
    form = {k: str(v)[:200] for k, v in (await request.form()).items()}

    def uloz():
        uloha = form.get("uloha", "")
        vychozi = _vychozi_rozvrh(uloha)
        if not vychozi or uloha not in {u.name for u in sum(_ulohy_ted(), [])}:
            raise HTTPException(404)
        try:
            text = vychozi if "vychozi" in form else rozvrh.z_poli({k: v for k, v in form.items() if k in rozvrh.VYCHOZI})
        except rozvrh.Spatne as e:
            return _stranka_ulohy(request, uloha, vyplneno={k: v for k, v in form.items() if k in rozvrh.VYCHOZI}, chyba=str(e))
        return _zpet(uloha, _uloz_rozvrh(uloha, text), "uloha")
    return await run_in_threadpool(uloz)


def _nenalezeno():
    raise HTTPException(404)


# --- backups ------------------------------------------------------------------------------------

@router.get("/zalohy", response_class=HTMLResponse)
def backups_page(request: Request, stav: str = ""):
    prihlaseny(request)
    return _zalohy(request, zprava=STAVY.get(stav))


def _velikost(n: int) -> str:
    return (f"{n / 10**9:.1f} GB" if n >= 10**9 else f"{n / 10**6:.1f} MB").replace(".", ",")


def _zalohy(request: Request, **ctx):
    from .. import zaloha
    misto = zaloha.misto()
    return tpl.TemplateResponse(request, "admin/zalohy.html", {
        "zalohy": [{**z, "kdy": _hm(z["kdy"]), "mb": _velikost(z["velikost"])} for z in zaloha.seznam()],
        "misto": {"casti": [(n, _velikost(v)) for n, v in misto["casti"]], "volno": _velikost(misto["volno"]), "celkem": _velikost(misto["celkem"])},
        "u": _uloha("zaloha"), "nechat": config.parse(config.path().read_text(encoding="utf-8")).zalohy.nechat, "NECHAT": ZALOHY_NECHAT, "CASTO": ZALOHY_CASTO, "zprava": None, "smazat": None, **ctx,
    }, headers={"Cache-Control": "no-store"})


@router.post("/zalohy/smazat", response_class=HTMLResponse)
def backups_delete(request: Request, nazev: list[str] = Form(default=[]), potvrzeno: str = Form("")):
    """First a question with what will go and what stays, then the deletion: a backup can't be taken back."""
    kdo = prihlaseny(request)
    _own_origin(request)
    from .. import zaloha
    vse = zaloha.seznam()
    vybrane = [z for z in vse if z["nazev"] in nazev]
    if not vybrane:
        return _zpet("zaloha", "nic-nevybrano", "zalohy")
    if potvrzeno != "1":
        zbyde = [z for z in vse if z not in vybrane]
        return _zalohy(request, smazat={"nazvy": [z["nazev"] for z in vybrane], "kdy": [_hm(z["kdy"]) for z in vybrane], "misto": _velikost(sum(z["velikost"] for z in vybrane)),
                                        "zbyde": len(zbyde), "nejnovejsi": _hm(zbyde[0]["kdy"]) if zbyde else None})
    n = zaloha.smaz([z["nazev"] for z in vybrane])
    log.info("administrace: %s smazal(a) zálohy: %s", kdo, n)
    return _zpet("zaloha", "smazano", "zalohy")


@router.post("/zalohy/nechat")
def backups_keep(request: Request, kolik: int = Form()):
    prihlaseny(request)
    _own_origin(request)
    if kolik not in ZALOHY_NECHAT:
        raise HTTPException(400)
    data = config.path().read_bytes()
    try:
        save(formular.hodnota(data.decode("utf-8"), ["zalohy", "nechat"], kolik), config.otisk_dat(data))
    except Zmeneno:
        return _zpet("zaloha", "zmeneno", "zalohy")
    except (formular.NejdeUpravit, config.ConfigError) as e:
        log.warning("počet záloh nejde uložit: %s", e)
        return _zpet("zaloha", "nejde-nechat", "zalohy")
    return _zpet("zaloha", "nechat", "zalohy")


# how often a backup is made: the choices of /admin/zalohy; anything else can be written into `ulohy:`
ZALOHY_NECHAT = (1, 2, 3, 5, 7, 14, 30)
ZALOHY_CASTO = {"30 2 * * *": "každý den ve 2:30", "30 2 * * 0": "jednou týdně, v neděli ve 2:30"}


@router.post("/zalohy/rozvrh")
def backups_schedule(request: Request, jak: str = Form()):
    prihlaseny(request)
    _own_origin(request)
    if jak == "vypnuto":
        return switch_task(request, "zaloha", False, "zalohy")
    if jak not in ZALOHY_CASTO:
        raise HTTPException(400)
    return _zpet("zaloha", _uloz_rozvrh("zaloha", jak), "zalohy")


@router.get("/zalohy/{nazev}")
def backup_file(request: Request, nazev: str):
    prihlaseny(request)
    from .. import zaloha
    p = zaloha.soubor(nazev)
    if p is None:
        raise HTTPException(404)
    return FileResponse(p, media_type="application/gzip", filename=nazev, headers={"Cache-Control": "no-store"})


@router.post("/ulohy/uvolnit")
def release_document(request: Request, klic: str = Form()):
    prihlaseny(request)
    _own_origin(request)
    from ..sections import enabled
    if not enabled("usneseni"):
        raise HTTPException(404)
    from ..usneseni import jobs
    return RedirectResponse(f"/admin/ulohy?stav={'uvolneno' if jobs.uvolnit(klic) else 'neni'}", status_code=303)


@router.get("/api/schema")
def schema(request: Request):
    _guard(request)
    return config.schema()
