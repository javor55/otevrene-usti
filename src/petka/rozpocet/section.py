"""Rozpočet as a section of the portal (see petka.section). `sekce.rozpocet.adapter` says where the
numbers come from:

- `monitor` (default): Monitor státní pokladny, any town by its IČO (petka.rozpocet.monitor); public
  pages at /finance/rozpocet (petka.rozpocet.obec).
- `gordic`: the rozklikávací rozpočet of Pardubice (petka.rozpocet.source) with kapitoly and invoices. The public
  /finance/rozpocet is the planned-section page; the preview under /finance/rozpocet/nahled/<token> is
  mounted for review.
"""

from .. import config
from ..section import Section

ADAPTERS = ("monitor", "gordic")


def adapter(cfg=None) -> str:
    s = (cfg or config.get()).sekce.get("rozpocet")
    return s.adapter if s and s.adapter else "monitor"


def problems(cfg) -> list[str]:
    """What `petka config validate` warns about."""
    s, u = cfg.sekce.get("rozpocet"), cfg.uzemi
    if adapter(cfg) == "gordic":
        from .source import UNITS
        if not ({o.id for o in u.obvody} | {u.obec.id}) & set(UNITS):
            return ["sekce.rozpocet.adapter gordic je rozklikávací rozpočet Pardubic; pro jiné město použijte monitor"]
        return []
    if not (u.obec.ico or s and (s.model_extra or {}).get("ico")):
        return ["sekce rozpocet potřebuje IČO obce (uzemi.obec.ico); bez něj ji vypněte (rozpocet: {zapnuto: false})"]
    return []


def _commands():
    from .cli import COMMANDS
    return COMMANDS


def _gordic() -> Section:
    def routers() -> list:
        from . import web
        return [web.pages]
    return Section(
        "rozpocet", "Rozpočet", "Rozpočet a hospodaření",
        "Kolik stojí obvod a kam jdou peníze?", "planned",
        examples=["Kolik obvod letos utratí za údržbu zeleně?",
                  "Jak se rozpočet změnil během roku?",
                  "Kolik šlo na dotace spolkům?"],
        bridges=[("rozpočtová opatření a změny rozpočtu", "/radnice/usneseni?q=rozpo%C4%8Dtov%C3%A9+opat%C5%99en%C3%AD"),
                 ("schválení rozpočtu a závěrečného účtu", "/radnice/usneseni?q=z%C3%A1v%C4%9Bre%C4%8Dn%C3%BD+%C3%BA%C4%8Det"),
                 ("dotace z rozpočtu obvodu", "/radnice/usneseni?tema=dotace")],
        sources=[("Monitor státní pokladny – rozpočty obcí a jejich částí", "https://monitor.statnipokladna.gov.cz/"),
                 ("Rozpočet a závěrečný účet na webu obvodu", "https://pardubice.eu/obvod5")],
        routers=routers, commands=_commands,
    )


def _monitor() -> Section:
    def routers() -> list:
        from . import obec
        return [obec.pages, obec.api]

    def sitemap(conn) -> list:
        from . import obec
        return obec.sitemap(conn)
    from .monitor import page_url
    return Section(
        "rozpocet", "Rozpočet", "Rozpočet a hospodaření",
        "Kolik město utrácí a za co?", "live",
        examples=["Kolik město letos utratí za sport?", "Jak se rozpočet změnil proti loňsku?", "Odkud má město peníze?"],
        sources=[("Monitor státní pokladny", page_url())],
        routers=routers, commands=_commands, sitemap=sitemap,
    )


SECTION = _gordic() if adapter() == "gordic" else _monitor()
