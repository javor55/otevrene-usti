"""Shared Jinja environment for the portal and its sections. Section-specific globals and
filters come from each section's `template` hook (petka.section)."""

import datetime as dt
import functools
import hashlib
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.templating import Jinja2Templates

from jinja2 import pass_context
from markupsafe import Markup

from .. import config, llm, nav, obvody
from ..spolecne import cas, slova
from ..sections import ALL, ALL_BY_SLUG, SECTIONS, enabled
from . import podklad

HERE = Path(__file__).parent


@functools.cache
def asset_version(path: str) -> str:
    """Short hash of a static file; it goes into the URL so a changed file gets a new URL."""
    f = HERE / "static" / path
    return hashlib.sha256(f.read_bytes()).hexdigest()[:10] if f.is_file() else "0"


def asset(path: str) -> str:
    return f"/static/{path}?v={asset_version(path)}"


def _date(d) -> str:
    """'1. 2. 2018' from a date or an ISO string (digests keep dates as text)."""
    if isinstance(d, str):
        try:
            d = dt.date.fromisoformat(d[:10])
        except ValueError:
            return d
    return f"{d.day}. {d.month}. {d.year}" if d else ""


SITE_NAME = obvody.DEFAULT.brand     # outside a request (tests, macros); a page gets its obvod's


def _obvod(request) -> dict:
    """Every page knows its obvod (set by the app from the host, petka.web.app)."""
    o = getattr(request.state, "obvod", None) or obvody.DEFAULT
    return {"obvod": o, "SITE_NAME": o.brand}


tpl = Jinja2Templates(directory=HERE / "templates", context_processors=[_obvod])
def _brand(name: str) -> Markup:
    """The portal's name for the logo: the last word bold („Otevřené <b>Ústí</b>“)."""
    head, _, last = name.rpartition(" ")
    return Markup("{}<b>{}</b>").format(head + " " if head else "", last)


CFG = config.get()


def _organ_key(row) -> str:
    get = row.get if isinstance(row, dict) else (lambda k: getattr(row, k, None))
    return get("organ") or get("body") or ""


def kdo(row, pad: int = 1) -> str:
    """Who decided, for a meeting or resolution: the web's own organ by its kind („Zastupitelstvo“,
    pad=2 „zastupitelstva“), another unit's organ by its name („Rada městského obvodu Střekov“)."""
    from ..usneseni import organy
    key = _organ_key(row)
    o = organy.get(key) or organy.organ(key)
    if o is None or organy.primary(o.id):
        rada = (o.typ == "rada") if o else key.startswith("r")
        return ("Rada" if rada else "Zastupitelstvo") if pad == 1 else ("rady" if rada else "zastupitelstva")
    return o.nazev if pad == 1 else organy.genitiv(o.id)


tpl.env.globals.update(kdo=kdo, AI=llm.label()[0], AI_KDO=llm.label()[1], ORGANY_ZAPISY=[o for o in CFG.organy if o.zapisy], HLASOVANI=CFG.hlasovani())
tpl.env.globals.update(asset=asset, CONTACT=CFG.portal.kontakt,
                       PUBLIC_URL=os.environ.get("PUBLIC_URL", CFG.portal.url).rstrip("/"),
                       PORTAL=CFG.portal, PODKLAD=podklad.url, TOWN=CFG.uzemi.obec, TOWN_UNIT=obvody.TOWN_UNIT, TOWN_OBVODY=obvody.TOWN, MAP=CFG.uzemi.mapa,
                       ORGANY={o.body: o for o in reversed(CFG.organy) if o.jednotka == obvody.DEFAULT.id}
                       | {o.id: o for o in CFG.organy}, BRAND=_brand,
                       SECTIONS=SECTIONS, SECTION=ALL_BY_SLUG, SECTION_ON=enabled, SITE_NAME=SITE_NAME,
                       obvod=obvody.DEFAULT)
tpl.env.globals.update(nav.TEMPLATE_GLOBALS)
tpl.env.globals.update(slova.TEMPLATE_GLOBALS)
tpl.env.filters.update(slova.TEMPLATE_FILTERS)


def _icon(path: str, inv: bool) -> str:
    """The logo (`inv`: for the coloured header) or the icon (on white): a file in static/, or
    the generated monogram (/znacka.svg) for `auto` (docs/ZLEPSENI.md, 4)."""
    if path != "auto":
        return asset(path)
    v = hashlib.sha1(f"{CFG.portal.zkratka}{CFG.portal.znacka.barva}".encode()).hexdigest()[:8]
    return f"/znacka.svg?{'inv=1&' if inv else ''}v={v}"


def _ink(hex_color: str) -> str:
    """The brand colour darkened to 78 % for text on white (links), as --red-ink is to --red."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(*(round(c * 0.78) for c in (r, g, b)))


def _usn_zdroj() -> dict:
    """Where the minutes come from, for the „Odkud to víme“ lines: `sekce.usneseni.zapisy`
    ({url, web}) in the configuration, else the first page of an organ's `zapisy`."""
    z = getattr(CFG.sekce.get("usneseni"), "zapisy", None) or {}
    url = z.get("url") or next((o.zapisy.stranky[0] for o in CFG.organy if o.zapisy and o.zapisy.stranky), CFG.portal.url)
    return {"url": url, "web": z.get("web") or (urlsplit(url).hostname or "").removeprefix("www.")}


tpl.env.globals.update(USN_ZDROJ=_usn_zdroj())
def _soukromi() -> dict:
    """What this deployment really does with data (petka.web.templates privacy.html): from the
    environment, so that the page can't promise something else."""
    from ..ohlasy import DNU
    from .admin import token
    return {"ohlasy_dnu": DNU, "hlaseni": bool(os.environ.get("SENTRY_DSN")), "embed": bool(os.environ.get("EMBED_URL")),
            "push": bool(os.environ.get("VAPID_PUBLIC_KEY")), "admin": bool(token())}


from ..oznameni import aktualni as _oznameni   # noqa: E402
tpl.env.globals.update(NASAZENI=_soukromi, OZNAMENI=_oznameni,
                       USN_V_GITU=(getattr(CFG.sekce.get("usneseni"), "model_extra", None) or {}).get("data"),
                       MCP_JMENO=(urlsplit(CFG.portal.url).hostname or "portal").removeprefix("www.").split(".")[0])
tpl.env.globals.update(LOGO=_icon(CFG.portal.znacka.logo, True), FAVICON=_icon(CFG.portal.znacka.favicon, False),
                       BRAND_COLOR=CFG.portal.znacka.barva, BRAND_INK=_ink(CFG.portal.znacka.barva),
                       BRAND_DEFAULT=CFG.portal.znacka.barva.lower() == "#de091c")
tpl.env.filters["d"] = _date
tpl.env.filters["kdy"] = lambda t: f"{cas.mistni(t):%-d. %-m. v %-H:%M}"      # the town's time


@pass_context
def _jednotka(ctx, text: str) -> str:
    """`{{ hint|jednotka }}`: „obvod“ → „město“ on a web for the whole town (petka.obvody)."""
    return obvody.pro_jednotku(text, ctx.get("obvod"))


tpl.env.filters["jednotka"] = _jednotka

for _s in ALL:                  # a switched-off section's macros and filters may still be named
    if _s.template:
        _globals, _filters = _s.template()
        tpl.env.globals.update(_globals)
        tpl.env.filters.update(_filters)
