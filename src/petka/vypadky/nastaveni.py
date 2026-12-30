"""`sekce.vypadky` of the configuration: whom to call and what the page does not know. The data are the sources of the
kind `vypadek` (attributes `sluzba`, `typ`, `cast`, `poznamka`) and the board's notices of a cut."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .. import config

Sluzba = Literal["voda", "elektrina", "teplo", "plyn"]
# service -> (its name, what happens now, what will happen)
SLUZBY = {"voda": ("Voda", "Neteče voda", "Nepoteče voda"), "elektrina": ("Elektřina", "Nejde proud", "Nepůjde proud"),
          "teplo": ("Teplo", "Nejde teplo nebo teplá voda", "Nepůjde teplo nebo teplá voda"), "plyn": ("Plyn", "Nejde plyn", "Nepůjde plyn"),
          "jine": ("Ostatní", "Výpadek", "Odstávka")}
NESLEDUJEME = "Co firmy ani úřad nezveřejnily. Prázdný seznam proto neznamená, že všude všechno jde."


class Kontakt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    sluzba: Sluzba
    nazev: str | None = None            # „Voda, havárie“; default the service's name
    telefon: str | None = None
    text: str | None = None
    odkaz: str | None = None
    odkaz_text: str | None = None

    @field_validator("odkaz")
    @classmethod
    def _odkaz(cls, v):
        if v and not v.startswith(("https://", "http://")):
            raise ValueError("odkaz začíná https://")
        return v


class Vypadky(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kontakty: list[Kontakt] = Field(default_factory=list)
    nesledujeme: str = NESLEDUJEME


def nacti(cfg=None) -> Vypadky:
    s = (cfg or config.get()).sekce.get("vypadky")
    return Vypadky.model_validate(dict(getattr(s, "model_extra", None) or {}))


def zdroje(cfg=None) -> list:
    return [z for z in (cfg or config.get()).zdroje if z.zapnuto and z.druh == "vypadek"]


def zapnuto(cfg=None) -> bool:
    """With a source to show or when the configuration names the section (then the board's notices are enough)."""
    cfg = cfg or config.get()
    return "vypadky" in cfg.sekce or bool(zdroje(cfg))


def chyby(cfg) -> list[tuple[str, str]]:
    """Mistakes of `sekce.vypadky` and of its sources for the configuration's check."""
    out = [(f"zdroje.{z.id}", f"u výpadku je atribut sluzba jeden z: {', '.join(k for k in SLUZBY if k != 'jine')}")
           for z in cfg.zdroje if z.druh == "vypadek" and z.doplnit.get("atributy.sluzba", "voda") not in SLUZBY]
    try:
        nacti(cfg)
    except ValidationError as e:
        out += [(".".join(["sekce.vypadky", *map(str, x["loc"])]), x["msg"].removeprefix("Value error, ")) for x in e.errors()]
    return out
