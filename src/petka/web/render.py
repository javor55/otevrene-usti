"""Shared Jinja environment for the portal and its sections. Section-specific globals and
filters come from each section's `template` hook (petka.section)."""

import datetime as dt
import functools
import hashlib
import os
from pathlib import Path

from fastapi.templating import Jinja2Templates

from jinja2 import pass_context
from markupsafe import Markup

from .. import config, nav, obvody
from ..sections import ALL, ALL_BY_SLUG, SECTIONS, enabled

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
tpl.env.globals.update(asset=asset, CONTACT=CFG.portal.kontakt,
                       PUBLIC_URL=os.environ.get("PUBLIC_URL", CFG.portal.url).rstrip("/"),
                       PORTAL=CFG.portal, TOWN=CFG.uzemi.obec, TOWN_UNIT=obvody.TOWN_UNIT, TOWN_OBVODY=obvody.TOWN, MAP=CFG.uzemi.mapa,
                       ORGANY={o.id: o for o in CFG.organy}, BRAND=_brand,
                       SECTIONS=SECTIONS, SECTION=ALL_BY_SLUG, SECTION_ON=enabled, SITE_NAME=SITE_NAME,
                       obvod=obvody.DEFAULT)
tpl.env.globals.update(nav.TEMPLATE_GLOBALS)
tpl.env.filters["d"] = _date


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
