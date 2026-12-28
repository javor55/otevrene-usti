"""Configured data sources as a section of the portal: no pages of its own yet, the API
(/api/v1/zdroje, /api/v1/zaznamy), an MCP tool and the `zdroj` command. Pages over records
(seznam, mapa, kalendář) come with the generic sections (plan, kap. 3.3)."""

from ..section import Section


def _routers() -> list:
    from .. import akce
    from . import web
    return [web.api, web.pages, akce.pages]


def _commands():
    from .cli import COMMANDS
    return COMMANDS


def _mcp():
    from .mcp_tools import INSTRUCTIONS, TOOLS
    return INSTRUCTIONS, TOOLS


SECTION = Section(
    "zdroje", "Zdroje", "Zdroje dat",
    "Co nového je v datech města?", "live", listed=False,
    routers=_routers, commands=_commands, mcp=_mcp,
)
