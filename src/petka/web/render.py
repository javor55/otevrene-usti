"""Shared Jinja environment for the portal and its sections. Section-specific globals and
filters come from each section's `template` hook (petka.section)."""

import datetime as dt
import functools
import hashlib
import os
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.templating import Jinja2Templates

from jinja2 import pass_context
from markupsafe import Markup, escape

from .. import config, llm, nav, obvody, posta, texty
from ..spolecne import cas, slova
from ..sections import ALL, ALL_BY_SLUG, SECTIONS, enabled
from ..spolecne.barvy import hexa, rgb, smes, ztmav
from . import ikony, podklad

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
    """The portal's name for the logo: the last word bold („Otevřené <b>Ústí</b>“), or all of it over `znacka.podtitul`."""
    if CFG.portal.znacka.podtitul:
        return Markup("{}<small>{}</small>").format(name, CFG.portal.znacka.podtitul)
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
    """The logo (`inv`: for the coloured header) or the icon (on white): a file in static/ or next to the
    configuration, or the generated monogram (/znacka.svg) for `auto` and for a file that is gone (docs/ZLEPSENI.md, 4)."""
    if path != "auto" and (HERE / "static" / path).is_file():
        return asset(path)
    if (own := ikony.soubor(path)):
        return f"/znacka/{'logo' if inv else 'ikona'}?v={hashlib.sha256(own.read_bytes()).hexdigest()[:10]}"
    v = hashlib.sha1(f"{CFG.portal.zkratka}{CFG.portal.znacka.barva}".encode()).hexdigest()[:8]
    return f"/znacka.svg?{'inv=1&' if inv else ''}v={v}"


def vzhled(z: config.Znacka) -> str:
    """The brand as CSS variables, only what differs from style.css. A link gets on the light surfaces the nearest
    darker shade that is readable there; one derived from the main colour is 78 % of it, as --red-ink is of --red."""
    v, plocha = {}, z.barva_ploch or "#e8ecf0"
    if z.barva.lower() != "#de091c":
        v |= {"red": z.barva, "red-ink": hexa(c * 0.78 for c in rgb(z.barva))}
    if z.barva_odkazu:
        v |= {"red-ink": z.barva_odkazu, "pas": z.barva_odkazu, "odkaz-plocha": ztmav(z.barva_odkazu, plocha)}
    if z.barva_textu:
        v |= {"ink": z.barva_textu, "ink-2": smes(z.barva_textu, "#ffffff", .14)}
    if z.barva_ploch:
        v |= {"grey": z.barva_ploch, "muted": ztmav("#5f6368", z.barva_ploch)}
    v |= {f"kl-{k}": b for k, b in z.kalendar.items()}
    return ":root { " + " ".join(f"--{k}: {b};" for k, b in v.items()) + " }" if v else ""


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
    from ..ulice.push import public_key as push_klic
    from .admin import token
    return {"ohlasy_dnu": DNU, "hlaseni": bool(os.environ.get("SENTRY_DSN")), "embed": bool(os.environ.get("EMBED_URL")),
            "push": bool(push_klic()), "email": posta.zapnuto(), "admin": bool(token())}


from ..oznameni import aktualni as _oznameni   # noqa: E402
tpl.env.globals.update(NASAZENI=_soukromi, OZNAMENI=_oznameni,
                       USN_V_GITU=(getattr(CFG.sekce.get("usneseni"), "model_extra", None) or {}).get("data"),
                       MCP_JMENO=(urlsplit(CFG.portal.url).hostname or "portal").removeprefix("www.").split(".")[0])
tpl.env.globals.update(LOGO=_icon(CFG.portal.znacka.logo, True), FAVICON=_icon(CFG.portal.znacka.favicon, False),
                       PATICKA=texty.paticka_html(CFG.portal), NAHLASIT=texty.nahlasit(CFG.portal), BRAND_COLOR=CFG.portal.znacka.barva, VZHLED=Markup(vzhled(CFG.portal.znacka)), ZNACKA=CFG.portal.znacka,
                       BRAND_TRIDA=" ".join(k for k, je in (("brand-logo", ikony.soubor(CFG.portal.znacka.logo)), ("brand-2", CFG.portal.znacka.podtitul)) if je))
tpl.env.filters["d"] = _date
tpl.env.filters["kdy"] = lambda t: f"{cas.mistni(t):%-d. %-m. v %-H:%M}"      # the town's time


@pass_context
def _jednotka(ctx, text: str) -> str:
    """`{{ hint|jednotka }}`: „obvod“ → „město“ on a web for the whole town (petka.obvody)."""
    return obvody.pro_jednotku(text, ctx.get("obvod"))


tpl.env.filters["jednotka"] = _jednotka


def _desetiny(s) -> Markup:
    """„5 086,2“ also rounded, „5 086“: a phone's chart has no room for the decimals (style.css .rz-pl, .rz-tel)."""
    try:
        cele = f"{Decimal(''.join(str(s).split()).replace(',', '.')).quantize(Decimal(1), ROUND_HALF_UP):,}".replace(",", "\u00a0")
    except InvalidOperation:
        return escape(s)
    return escape(s) if "," not in str(s) else Markup("<i class='rz-pl'>{}</i><i class='rz-tel'>{}</i>").format(s, cele)


tpl.env.filters["desetiny"] = _desetiny

for _s in ALL:                  # a switched-off section's macros and filters may still be named
    if _s.template:
        _globals, _filters = _s.template()
        tpl.env.globals.update(_globals)
        tpl.env.filters.update(_filters)
