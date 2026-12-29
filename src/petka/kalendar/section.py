"""Kalendář as a section of the portal: everything with a day in one place – events, deadlines, public meetings,
waste, holidays (petka.kalendar.polozky). In the top row of the header, not in an area."""

from ..section import Section


def _routers() -> list:
    from .. import akce
    from . import web
    return [web.pages, akce.pages]


SECTION = Section("kalendar", "Kalendář", "Kalendář", "Co se děje, co je potřeba stihnout a kdy zasedá zastupitelstvo?", "live", listed=False, routers=_routers)
