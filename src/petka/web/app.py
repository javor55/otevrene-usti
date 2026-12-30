"""The open-data portal's web app (name, territory and sections from petka.config).

Portal pages (home, data catalog, planned sections), the sections' routers, REST API
(OpenAPI at /api/docs) and one MCP server for the whole portal at /mcp.
"""

import asyncio
import contextlib
import datetime as dt
import html
import logging
import os
import re
from collections import OrderedDict
from http import HTTPStatus
from urllib.parse import parse_qs, quote

from xml.sax.saxutils import escape

import httpx
import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from .. import config, db, nav, obvody
from ..mcp_server import mcp
from ..sections import BY_SLUG, REGISTRY, SECTIONS
from . import ikony, og, podklad
from .render import HERE, asset_version, tpl

log = logging.getLogger("petka.web")
PUBLIC_URL = os.environ.get("PUBLIC_URL", config.get().portal.url).rstrip("/")

if os.environ.get("SENTRY_DSN"):
    import sentry_sdk
    # errors only: no traces, no personal data, no count of requests ("neměříme návštěvnost", Soukromí)
    sentry_sdk.init(os.environ["SENTRY_DSN"], traces_sample_rate=0, send_default_pii=False, auto_session_tracking=False,
                    environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
                    release=os.environ.get("APP_VERSION") or None)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    db.migrate()
    _admin_check()
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        db.close()


app = FastAPI(title=f"{config.get().portal.nazev} – otevřená data {obvody.DEFAULT.gen}", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
class _Static(StaticFiles):
    """A URL carrying the file's own hash (?v=<asset_version>) never changes, so it may be
    cached for a year. Any other version – e.g. a new page asking an old pod during a rolling
    update – must not be: the browser would keep the old file under the new URL for good."""
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code in (200, 206):
            v = parse_qs(scope.get("query_string", b"").decode()).get("v", [""])[0]
            resp.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if v == asset_version(path)
                                             else "no-cache" if v else "public, max-age=604800")
        return resp


app.mount("/static", _Static(directory=HERE / "static"), name="static")
app.router.routes.extend(mcp.streamable_http_app().routes)  # POST /mcp
# every section's routers, before the planned-section pages (a planned section may mount some
# already: the rozpočet preview behind a secret token, /finance/rozpocet itself stays planned)
from .admin import router as _admin, zkontroluj as _admin_check   # noqa: E402  (administration, ADMIN_TOKEN)
app.include_router(_admin)

from .prehled import router as _prehled       # noqa: E402
app.include_router(_prehled)
from .zdroj import router as _zdroj           # noqa: E402
from .vzor import router as _vzor             # noqa: E402
app.include_router(_zdroj)
app.include_router(_vzor)
from .kalendar import router as _kalendar      # noqa: E402  (own days of the calendar)
app.include_router(_kalendar)
from .vzhled import router as _vzhled      # noqa: E402  (colours, typeface, own logo)
app.include_router(_vzhled)
from .prohlaseni import router as _prohlaseni      # noqa: E402  (who stands behind the portal, the footer)
app.include_router(_prohlaseni)
from .upozorneni import router as _upozorneni      # noqa: E402  (how Můj přehled reaches people)
app.include_router(_upozorneni)
from ..ohlasy import pages as _ohlasy         # noqa: E402  („Něco je tu špatně“)
app.include_router(_ohlasy)
from ..hledani import pages as _hledani       # noqa: E402  (one search over every section)
app.include_router(_hledani)

for s in REGISTRY:
    for router in (s.routers() if s.routers else []):
        app.include_router(router)


class _Head:
    """FastAPI GET routes answer HEAD with 405; monitors and link checkers send HEAD.
    Run HEAD as GET on a copy of the scope; uvicorn still sees HEAD and drops the body."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "HEAD":
            scope = dict(scope, method="GET")
        await self.app(scope, receive, send)


class _Moved:
    """The URLs from before the header areas (petka.nav.MOVED): a page answers with a permanent
    redirect to the same subpath and query under its new prefix. A feed or a calendar (.xml,
    .ics) is served in place instead – some calendar apps and feed readers don't follow
    redirects, and the subscriptions people have must keep working. An area's own URL
    (/radnice) goes to its first page, as its link in the header does."""
    SUBSCRIPTIONS = (".ics", ".xml")

    def __init__(self, app):
        self.app = app
        self.areas = {g.path: g for g in nav.GROUPS}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            if (g := self.areas.get(path.rstrip("/"))):
                return await RedirectResponse(g.href, status_code=302)(scope, receive, send)
            if (new := nav.moved(path)):
                if path.endswith(self.SUBSCRIPTIONS):
                    scope = dict(scope, path=new, raw_path=quote(new).encode())
                else:
                    qs = scope.get("query_string", b"").decode("latin-1")
                    url = quote(new) + ("?" + qs if qs else "")
                    return await RedirectResponse(url, status_code=301)(scope, receive, send)
        await self.app(scope, receive, send)


class _Obvod:
    """Which obvod the request is for, from its host (ADR 0001): request.state.obvod."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"host"), None)
            scope.setdefault("state", {})["obvod"] = obvody.from_host(host)
        await self.app(scope, receive, send)


class _Gzip:
    """Compress pages and data files, but leave the MCP endpoint's responses alone."""
    def __init__(self, app):
        self.app, self.gzip = app, GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send):
        # MCP streams; PMTiles is read with Range requests, which compression would break
        if scope["type"] == "http" and not scope["path"].startswith("/mcp") and not scope["path"].endswith(".pmtiles"):
            return await self.gzip(scope, receive, send)
        await self.app(scope, receive, send)


class _Hlavicky:
    """Security headers of every response, pages, errors and files alike. The CSP lets the browser
    load only what this portal serves: a second lock should a text of a source or of a language
    model get into a page as HTML. Inline styles are allowed (charts are drawn with them), inline
    scripts are not: data for scripts goes as application/json."""
    CSP = "; ".join(("default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
                     "img-src 'self' data: blob:", "worker-src 'self' blob:", "connect-src 'self'", "object-src 'none'",
                     "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"))
    HEADERS = [(b"content-security-policy", CSP.encode()), (b"x-content-type-options", b"nosniff"),
               (b"referrer-policy", b"strict-origin-when-cross-origin"), (b"x-frame-options", b"DENY")]

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def with_headers(message):
            if message["type"] == "http.response.start":
                have = {k.lower() for k, _ in message.get("headers", [])}
                message = {**message, "headers": [*message.get("headers", []), *(h for h in self.HEADERS if h[0] not in have)]}
            await send(message)
        await self.app(scope, receive, with_headers)


app.add_middleware(_Moved)
app.add_middleware(_Obvod)
app.add_middleware(_Gzip)
app.add_middleware(_Head)
app.add_middleware(_Hlavicky)          # the outermost: whatever answers


# --- error pages: the portal's look for people, JSON for the API ------------------------

_ERRORS = {
    400: ("Tomuhle požadavku nerozumíme", "Zkuste se vrátit a zadat ho znovu."),
    401: ("Nejste přihlášeni", "Přihlaste se a zkuste to znovu."),
    403: ("Sem nemáte přístup", "Vraťte se na předchozí stránku a načtěte ji znovu."),
    405: ("Tohle tu nejde", "Adresa se nedá otevřít tímto způsobem."),
    409: ("Mezitím se něco změnilo", "Načtěte předchozí stránku znovu a akci zopakujte."),
    422: ("Neplatná adresa nebo údaj", "V adrese nebo ve formuláři je hodnota, kterou neznáme."),
    429: ("Příliš mnoho požadavků", "Zkuste to za chvíli."),
    404: ("Tahle stránka tu není", "Odkaz je možná starý nebo v něm je překlep. Zkuste to, co hledáte, najít vyhledáváním."),
    503: ("Data teď nejsou dostupná", "Databáze portálu neodpovídá. Zkuste stránku za pár minut načíst znovu."),
    500: ("Něco se pokazilo u nás", "Chybu jsme zaznamenali a podíváme se na ni. Zkuste stránku za chvíli načíst znovu."),
}


_PROGRAMS = ("/api/", "/admin/api/", "/mcp")        # who asks here reads JSON


def _error_response(request: Request, status: int, detail=None, headers=None):
    if request.url.path.startswith(_PROGRAMS):
        return JSONResponse({"detail": detail or _ERRORS.get(status, ("Chyba",))[0]}, status_code=status, headers=headers)
    title, text = _ERRORS.get(status, ("Chyba", "Požadavek se nepodařilo zpracovat."))
    # what exactly is wrong, when we wrote it (Starlette's own detail is the English name of the status)
    if status not in (404, 500, 503) and isinstance(detail, str) and detail != HTTPStatus(status).phrase:
        text = detail
    return tpl.TemplateResponse(request, "error.html", {"title": title, "text": text, "error_page": True},
                                status_code=status, headers=headers)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code < 400:                  # a redirect said by an exception (the admin's sign-in)
        return Response(status_code=exc.status_code, headers=exc.headers)
    return _error_response(request, exc.status_code, exc.detail, exc.headers)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    if request.url.path.startswith(_PROGRAMS):
        return await request_validation_exception_handler(request, exc)
    names = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
    return _error_response(request, 422, "Tahle hodnota tu nedává smysl: " + ", ".join(names) + "." if names else None)


@app.exception_handler(psycopg.OperationalError)            # and psycopg_pool.PoolTimeout
async def no_database(request: Request, exc: psycopg.OperationalError):
    log.error("databáze neodpovídá: %s", str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__)
    return _error_response(request, 503, headers={"Retry-After": "60"})


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    # Starlette re-raises after this, so Sentry/GlitchTip still records the exception
    # and answers outside the middleware, so the headers are added here
    return _error_response(request, 500, headers={k.decode(): v.decode() for k, v in _Hlavicky.HEADERS})


# --- portal pages -------------------------------------------------------------------------

# The front page: a street search and what is going on in the obvod (petka.ulice)
FRONT_PAGE = config.get().portal.uvodni_stranka
if FRONT_PAGE not in BY_SLUG or not BY_SLUG[FRONT_PAGE].front:     # switched off: the first section that can
    FRONT_PAGE = next(s.slug for s in REGISTRY if s.front)
app.add_api_route("/", BY_SLUG[FRONT_PAGE].front(), response_class=HTMLResponse, include_in_schema=False)


def _merged(hook: str) -> dict:
    """The context the sections give one portal page (each section its own keys)."""
    ctx = {}
    for s in REGISTRY:
        if getattr(s, hook):
            ctx.update(getattr(s, hook)())
    return ctx


@app.get("/prehled", response_class=HTMLResponse, include_in_schema=False)
def home(request: Request):
    return tpl.TemplateResponse(request, "home.html", _merged("home"))


@app.get("/data", response_class=HTMLResponse, include_in_schema=False)
def catalog(request: Request):
    return tpl.TemplateResponse(request, "data.html", {**_merged("catalog"), "base": PUBLIC_URL})


@app.get("/data/usneseni", include_in_schema=False)
def dataset_usneseni_moved():
    return RedirectResponse("/data#usneseni", status_code=301)


# --- files crawlers, browsers and feed readers ask for at fixed paths ---------------------

@app.get("/znacka.svg", include_in_schema=False)
def znacka(inv: bool = False):
    """The generated logo for `znacka.logo: auto` (docs/ZLEPSENI.md, 4): the portal's shield with
    the first letter of its short name; `inv` white on the coloured header, else coloured."""
    from xml.sax.saxutils import escape
    cfg = config.get().portal
    letter, color = escape(ikony.pismeno(cfg)), ikony.rgb(cfg.znacka.barva)
    shield, ink = (("#fff", ikony.hexa(ikony.pismeno_na_bile(color))) if inv
                   else (cfg.znacka.barva, ikony.hexa(ikony.pismo_na(color))))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           f'<path d="M6 5 Q32 2 58 5 L58 31 C58 46 47 55 32 61 C17 55 6 46 6 31 Z" fill="{shield}"/>'
           f'<text x="32" y="43" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" '
           f'font-size="34" fill="{ink}">{letter}</text></svg>')
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/znacka/{co}", include_in_schema=False)
def vlastni_znacka(co: str):
    """The town's own logo next to the configuration (`znacka.logo`, `favicon`). An SVG is an uploaded document:
    opened by itself it may run nothing."""
    z = config.get().portal.znacka
    f = ikony.soubor({"logo": z.logo, "ikona": z.favicon}.get(co, "auto"))
    if f is None:
        raise HTTPException(404)
    return Response(f.read_bytes(), media_type=ikony.TYPY[f.suffix.lower()], headers={
        "Cache-Control": "public, max-age=604800", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


def _ikona(name: str) -> Response:
    """The town's own file, or one drawn from the brand (petka.web.ikony)."""
    return Response(ikony.ikona(name), media_type="image/x-icon" if name.endswith(".ico") else "image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return _ikona("favicon.ico")


@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
def apple_touch_icon():
    return _ikona("apple-touch-icon.png")


@app.get("/icons/{size}.png", include_in_schema=False)
def app_icon(size: int):
    """The icons of the web app manifest and of notifications (sw.js)."""
    if size not in (192, 512):
        raise HTTPException(404)
    return _ikona(f"icon-{size}.png")


@app.get("/og.png", include_in_schema=False)
def og_general():
    """The share image of pages without their own (error pages)."""
    return Response(og.obecny(), media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/site.webmanifest", include_in_schema=False)
def manifest(request: Request):
    return JSONResponse({
        "name": request.state.obvod.brand, "short_name": config.get().portal.zkratka, "lang": "cs", "start_url": "/",
        # added to the home screen it opens as an app: iPhones send notifications only then
        "display": "standalone", "background_color": "#ffffff", "theme_color": config.get().portal.znacka.barva,
        "icons": [{"src": "/icons/192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/icons/512.png", "sizes": "512x512", "type": "image/png"}],
    }, media_type="application/manifest+json")


@app.get(podklad.URL, include_in_schema=False)
def base_map(v: str = ""):
    """The base map, read by the browser in parts (Range; not compressed, see _Gzip)."""
    p = podklad.podklad()
    if not p:
        raise HTTPException(404)
    return FileResponse(p.soubor, media_type="application/octet-stream", headers={
        "Cache-Control": "public, max-age=31536000, immutable" if v == p.verze else "no-cache"})


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    # at the root, so its scope is the whole portal (Můj přehled's notifications open any page)
    return FileResponse(HERE / "static" / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/robots.txt", include_in_schema=False)
def robots():
    if not config.get().portal.indexovat:          # a closed pilot: nothing for search engines
        return PlainTextResponse("User-agent: *\nDisallow: /\n")
    # The API and MCP are for programs; the bulk files are linked from /data
    return PlainTextResponse(f"User-agent: *\nDisallow: /api/\nDisallow: /mcp\nDisallow: /hledat\nDisallow: /nahlasit\n\nSitemap: {PUBLIC_URL}/sitemap.xml\n")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    urls = [(u, None) for u in ["/prehled", "/data", "/soukromi", "/pristupnost"]]
    urls += [("/zdroje", None)] if "zdroje" in BY_SLUG else []
    urls += [(s.path, None) for s in SECTIONS if s.status == "planned"]
    with db.pool().connection() as conn:
        for s in REGISTRY:
            if s.sitemap:
                urls += s.sitemap(conn)
    body = "".join(f"<url><loc>{escape(PUBLIC_URL + u)}</loc>{f'<lastmod>{d.isoformat()}</lastmod>' if d else ''}</url>"
                   for u, d in urls)
    return Response('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    + body + "</urlset>", media_type="application/xml")


@app.get("/.well-known/security.txt", include_in_schema=False)
def security_txt():
    kontakt = config.get().portal.kontakt
    if not kontakt:                  # the file must have a contact; an issue on GitHub is public
        raise HTTPException(404)
    expires = dt.datetime.now(dt.UTC).date() + dt.timedelta(days=330)
    return PlainTextResponse(f"Contact: mailto:{kontakt}\nExpires: {expires}T00:00:00Z\n"
                             f"Preferred-Languages: cs, en\nCanonical: {PUBLIC_URL}/.well-known/security.txt\n")


@app.get("/soukromi", response_class=HTMLResponse, include_in_schema=False)
def privacy(request: Request):
    return tpl.TemplateResponse(request, "privacy.html", {})


@app.get("/pristupnost", response_class=HTMLResponse, include_in_schema=False)
def accessibility(request: Request):
    return tpl.TemplateResponse(request, "accessibility.html", {})


@app.get("/api/docs", response_class=HTMLResponse, include_in_schema=False)
def api_docs(request: Request):
    """Swagger UI from this server (FastAPI's own page loads it from a CDN and starts it inline)."""
    return tpl.TemplateResponse(request, "api_docs.html", {"openapi": app.openapi_url})


@app.get("/healthz", include_in_schema=False)
def healthz():
    try:
        with db.pool().connection(timeout=2) as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError:
        return JSONResponse({"ok": False, "chyba": "databáze neodpovídá"}, status_code=503)
    return {"ok": True}


# --- share images ---------------------------------------------------------------------------

_OG_TITLE = re.compile(r'<meta property="og:title" content="([^"]*)"')
_og_cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()


_OG_PATH = re.compile(r"(?:[a-z0-9_-]+(?:\.[a-z0-9_-]+)*/)*[a-z0-9_-]+\.png")   # no "..", "//", "%", "?"


@app.get("/og/{path:path}", include_in_schema=False)
async def og_image(request: Request, path: str):
    """The share image of page /<path> (og:image is /og/<path>.png, the front page /og/index.png).
    The title comes from the page itself, rendered in-process, so only text the page shows gets drawn."""
    if request.headers.get("x-petka-og") or not _OG_PATH.fullmatch(path) or path.startswith("og/"):
        raise HTTPException(404)        # the header marks our own request: never render recursively
    page = "/" if path == "index.png" else "/" + path[:-4]
    page = nav.moved(page) or page      # a page's image from before the areas (/og/usneseni/…)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url=PUBLIC_URL) as client:
        r = await client.get(page, headers={"accept": "text/html", "x-petka-og": "1"})
    m = _OG_TITLE.search(r.text) if r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html") else None
    if not m:
        raise HTTPException(404)
    key = (page, html.unescape(m[1]), _kicker(page))
    if key not in _og_cache:
        _og_cache[key] = await asyncio.to_thread(og.render, key[1], key[2])
        while len(_og_cache) > 300:
            _og_cache.popitem(last=False)
    return Response(_og_cache[key], media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


def _kicker(page: str) -> str:
    """The line above the title in a page's share image: its section (or its item in the header)."""
    _, item = nav.current(page)
    s = BY_SLUG.get(item.slug if item else page.strip("/").split("/")[0])
    return s.title if s else (item.label if item else "")


# the planned sections' pages, at their place in the header – keep them last (a section's own
# routers come first)
def _planned_page(s):
    def page(request: Request):
        return tpl.TemplateResponse(request, "planned.html", {"s": s})
    return page


for _s in REGISTRY:
    if _s.status == "planned" or _s.path in nav.SOON:
        app.add_api_route(_s.path, _planned_page(_s), methods=["GET"], response_class=HTMLResponse,
                          include_in_schema=False)


__all__ = ["app", "SECTIONS"]
