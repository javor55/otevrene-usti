"""Zastupitelé as a section of the portal: who sits in the town's organs, how they vote and how they
come to meetings, from what the town publishes about it (`organy[].clenove`; docs/ZLEPSENI.md, 40).

Without `clenove` in the configuration the section is off and /radnice/zastupitele shows what
the minutes say (petka.usneseni), as in the original portal."""

from .. import config
from ..section import Section

ZAPNUTO = config.get().zastupitele()


def _routers() -> list:
    from . import web
    return [web.pages, web.api]


def _commands():
    from .cli import COMMANDS
    return COMMANDS


def _mcp():
    from . import mcp_tools
    return mcp_tools.INSTRUCTIONS, mcp_tools.TOOLS


def _sitemap(conn) -> list:
    return [("/radnice/zastupitele", None), ("/radnice/zastupitele/hlasovani", None), ("/radnice/zastupitele/ucast", None),
            *((f"/radnice/zastupitele/{r['id']}", None) for r in conn.execute("SELECT id FROM zast_osoby ORDER BY id")),
            *((f"/radnice/zastupitele/hlasovani/{r['id']}", r["datum"]) for r in conn.execute("SELECT id, datum FROM zast_zasedani ORDER BY datum DESC"))]


def _bootstrap() -> None:
    from . import jobs
    jobs.bootstrap()


SECTION = Section(
    "zastupitele", "Zastupitelé", "Zastupitelé", "Kdo obvod vede a jak hlasuje?", "live", listed=False,
    sources=[(f"{o.nazev}: složení", o.clenove.stranka) for o in config.get().organy if o.clenove],
    **({"routers": _routers, "commands": _commands, "mcp": _mcp, "sitemap": _sitemap, "bootstrap": _bootstrap} if ZAPNUTO else {}),
)
