"""Výpadky as a section of the portal: where water, power or heating is off now and what is planned (petka.vypadky.polozky)."""

from ..section import Section


def _routers() -> list:
    from . import web
    return [web.pages]


SECTION = Section("vypadky", "Výpadky", "Výpadky a odstávky", "Kde neteče voda nebo nejde proud?", "live", listed=False, routers=_routers,
                  sitemap=lambda conn: [("/verejny-prostor/vypadky", None)])
