"""`sekce.kalendar` of the configuration: the district (school holidays differ by it) and days that come every year."""

import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .. import config

# kind -> (name of the filter, what one item is called)
DRUHY = {"akce": ("Akce", "akce"), "stihnout": ("Stihnout do", "poslední den"), "zasedani": ("Zasedání", "zasedání"), "odpad": ("Odpady", "svoz odpadu"),
         "vypadky": ("Výpadky", "odstávka"),
         "zmeny": ("Uzavírky a změny", "změna"), "volno": ("Prázdniny a svátky", "volno")}
PRAZDNINY = Path(__file__).with_name("prazdniny.json")


def den_mesic(s: str) -> tuple[int, int]:
    """(day, month) of „31. 3.“; ValueError otherwise."""
    m = re.fullmatch(r"\s*(\d{1,2})\.\s*(\d{1,2})\.?\s*", s)
    if not m:
        raise ValueError("den a měsíc napište jako „31. 3.“")
    dt.date(2024, int(m[2]), int(m[1]))               # a leap year: 29. 2. is a day
    return int(m[1]), int(m[2])


class Kazdorocne(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    den: str
    nazev: str
    text: str | None = None
    odkaz: str | None = None
    druh: str = "stihnout"

    @field_validator("den")
    @classmethod
    def _den(cls, v):
        den_mesic(v)
        return v

    @field_validator("druh")
    @classmethod
    def _druh(cls, v):
        if v not in DRUHY:
            raise ValueError(f"druh je jeden z: {', '.join(DRUHY)}")
        return v


class Kalendar(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    okres: str | None = None
    kazdorocne: list[Kazdorocne] = Field(default_factory=list)


def nacti(cfg=None) -> Kalendar:
    s = (cfg or config.get()).sekce.get("kalendar")
    return Kalendar.model_validate(dict(getattr(s, "model_extra", None) or {}))


@lru_cache(maxsize=1)
def prazdniny() -> dict:
    """School years of scripts/prazdniny.py: {"2026/2027": {zdroj, vsude, jarni: {okres: [od, do]}}}."""
    return json.loads(PRAZDNINY.read_text(encoding="utf-8"))


def okres(cfg=None) -> str | None:
    """The district of the town: said, or the town that is its seat. None: spring holidays are not known."""
    cfg = cfg or config.get()
    zname = {o for r in prazdniny().values() for o in r["jarni"]}
    return next((o for o in (nacti(cfg).okres, cfg.uzemi.obec.nazev) if o in zname), None)


def chyby(cfg) -> list[tuple[str, str]]:
    """Mistakes of `sekce.kalendar` for the configuration's check."""
    try:
        k = nacti(cfg)
    except ValidationError as e:
        return [(".".join(["sekce.kalendar", *map(str, x["loc"])]), x["msg"].removeprefix("Value error, ")) for x in e.errors()]
    if k.okres and okres(cfg) != k.okres:
        return [("sekce.kalendar.okres", f"okres {k.okres!r} ministerstvo školství neuvádí; Praha je „Praha 1 až 5“ nebo „Praha 6 až 10“")]
    return []
