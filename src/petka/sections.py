"""The registry of the portal's sections (the interface is petka.section.Section).

A section with code supplies its own record (`<package>/section.py`); a planned section
without code is only metadata here. The header navigation groups them itself (petka.nav)."""

from .ankety.section import SECTION as ANKETY
from .cisteni.section import SECTION as CISTENI
from .knihovna.section import SECTION as KNIHOVNA
from .mista.section import SECTION as MISTA
from .podnety.section import SECTION as PODNETY
from .rozpocet.section import SECTION as ROZPOCET
from . import config
from .section import Section
from .parkovani.section import SECTION as PARKOVANI
from .ulice.section import SECTION as ULICE
from .uredni_deska.section import SECTION as UREDNI_DESKA
from .uzavirky.section import SECTION as UZAVIRKY
from .odpady.section import SECTION as ODPADY
from .usneseni.section import SECTION as USNESENI
from .zdroje.section import SECTION as ZDROJE

SMLOUVY = Section(
    "smlouvy", "Smlouvy", "Smlouvy a zakázky",
    "Kdo pro obvod pracuje a za kolik?", "planned",
    examples=["Kdo opravoval chodníky a za kolik?",
              "Které zakázky šly bez soutěže?",
              "S kým má obvod nejvíc smluv?"],
    bridges=[("přímá zadání zakázek", "/radnice/usneseni?q=p%C5%99%C3%ADm%C3%A9+zad%C3%A1n%C3%AD"),
             ("výběrová řízení a jejich výsledky", "/radnice/usneseni?tema=zakazky")],
    sources=[("Registr smluv", "https://smlouvy.gov.cz/"),
             ("Hlídač státu", "https://www.hlidacstatu.cz/")],
)

# Every section the code has; which of them run is the configuration's `sekce` (ADR 0003).
ALL: list[Section] = [UREDNI_DESKA, USNESENI, ROZPOCET, SMLOUVY, UZAVIRKY, ANKETY, PODNETY, CISTENI, ULICE, MISTA, ODPADY, PARKOVANI, KNIHOVNA, ZDROJE]
ALL_BY_SLUG = {s.slug: s for s in ALL}

BUILTIN = {s.slug for s in ALL}     # sections with code


def config_errors(cfg) -> list[tuple[str, str]]:
    """What the configuration's `sekce` says that no section can do: an unknown slug without
    `typ`, an own section named like a section with code. Checked at start and by the editor."""
    return [*((f"sekce.{k}", f"neznámá sekce; známé jsou {', '.join(sorted(BUILTIN))}, vlastní sekce potřebuje `typ`")
              for k, s in cfg.sekce.items() if not s.typ and k not in BUILTIN),
            *((f"sekce.{k}", "tento slug má sekce s kódem; vlastní sekci pojmenujte jinak")
              for k, s in cfg.sekce.items() if s.typ and k in BUILTIN)]


_cfg = config.get()
if config_errors(_cfg):
    raise config.ConfigError(str(config.path()), config_errors(_cfg))

# own sections over records, from the configuration alone (petka.zdroje.obecne)
from .zdroje import obecne  # noqa: E402
OWN: list[Section] = [obecne.section(k, s) for k, s in _cfg.sekce.items() if s.typ]
ALL = ALL + OWN
ALL_BY_SLUG = {s.slug: s for s in ALL}

# The sections that run: routers, MCP tools, commands, jobs. A switched-off section is only
# metadata (templates may still name it, ALL_BY_SLUG).
REGISTRY: list[Section] = [s for s in ALL if _cfg.sekce_zapnuta(s.slug)]

SECTIONS = [s for s in REGISTRY if s.listed]    # what the portal's pages show
BY_SLUG = {s.slug: s for s in REGISTRY}


def enabled(slug: str) -> bool:
    return slug in BY_SLUG


__all__ = ["Section", "ALL", "ALL_BY_SLUG", "REGISTRY", "SECTIONS", "BY_SLUG", "enabled"]
