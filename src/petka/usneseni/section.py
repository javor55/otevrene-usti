"""Usnesení as a section of the portal: metadata and hooks (see petka.section)."""

from ..section import Section

PAGES = ["/radnice/usneseni", "/radnice/usneseni/mapa", "/radnice/usneseni/jednani", "/radnice/usneseni/metodika"]


def _clenove() -> bool:
    """The members' pages from the minutes, unless the town publishes them itself (petka.zastupitele)."""
    from ..sections import enabled
    return not enabled("zastupitele")


def _routers() -> list:
    from . import web
    return [*([web.members] if _clenove() else []), web.pages, web.api]


def _mcp():
    from . import mcp_tools
    return mcp_tools.INSTRUCTIONS, mcp_tools.TOOLS


def _commands():
    from .cli import COMMANDS
    return COMMANDS


def _initials(name: str) -> str:
    """'Ing. Lic. Jaroslav Kňava' -> 'JK', 'Jiří Rejda, DiS.' -> 'JR' (tile labels)."""
    from .text import strip_titles
    t = strip_titles(name)
    return (t[0][0] + t[-1][0]) if len(t) > 1 else (t[0][:2] if t else "?")


def _updated():
    """When the last minutes were loaded („Odkud to víme“ on the section's pages); None
    without a database."""
    from . import queries
    try:
        u = queries.stats()["updated_at"]
    except Exception:
        return None
    return u.date() if u else None


def _template():
    from . import queries
    return ({"STATUS": queries.STATUS_LABEL, "BODY": queries.BODY_LABEL, "CHOICE": queries.CHOICE_LABEL,
             "usn_updated": _updated},
            {"initials": _initials})


def _sitemap(conn) -> list:
    urls = [(u, None) for u in PAGES]
    urls += [(f"/radnice/usneseni/jednani/{r['id']}", r["date"]) for r in conn.execute(
        "SELECT id, date FROM meetings ORDER BY date DESC")]
    urls += [(f"/radnice/usneseni/{r['uid']}", r["date"]) for r in conn.execute(
        "SELECT uid, date FROM resolutions ORDER BY date DESC, seq DESC")]
    if _clenove():
        urls += [("/radnice/zastupitele", None), ("/radnice/zastupitele/ucast", None)]
        urls += [(f"/radnice/zastupitele/{r['id']}", None) for r in conn.execute("SELECT id FROM members ORDER BY id")]
    return urls


def _home() -> dict:
    from . import queries, search
    hits, _ = search.search("", filters=search.Filters(status="usneseni"), limit=3)
    return {"stats": queries.stats(), "latest": [h.row for h in hits]}


def _catalog() -> dict:
    from . import queries, web
    return {"stats": queries.stats(), "tables": queries.opendata_tables(), "updated": web.opendata_updated()}


def _bootstrap() -> None:
    from . import jobs
    jobs.bootstrap()


def _zapisy() -> list[tuple[str, str]]:
    """Where the minutes are (`sekce.usneseni.zapisy` in the configuration, see web/render.py)."""
    from .. import config
    z = getattr(config.get().sekce.get("usneseni"), "zapisy", None) or {}
    if not z:      # each organ's first page of documents (`organy[].zapisy`)
        return [(f"Zápisy a usnesení – {o.nazev}", o.zapisy.stranky[0]) for o in config.get().organy if o.zapisy]
    return [(z.get("nazev") or f"Zápisy a usnesení na {z.get('web') or z['url']}", z["url"])]


def _hlasovani() -> bool:
    from .. import config
    return config.get().hlasovani()


# who voted how only where some organ publishes it
SECTION = Section(
    "usneseni", "Usnesení", "Usnesení a hlasování" if _hlasovani() else "Usnesení",
    "Co se rozhodlo a kdo jak hlasoval?" if _hlasovani() else "Co rozhodla rada a zastupitelstvo?", "live",
    sources=_zapisy(),
    routers=_routers, mcp=_mcp, commands=_commands, template=_template, sitemap=_sitemap,
    home=_home, catalog=_catalog, bootstrap=_bootstrap,
)
