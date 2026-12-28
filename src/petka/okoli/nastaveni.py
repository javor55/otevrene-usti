"""What the section „Služby u vás“ shows (`sekce.okoli` in the configuration). Without any setting the
nearest places come from OpenStreetMap (petka.mista) in every town; schools and waste need their town's data."""

import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .. import config


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Nejblizsi(_M):
    """One row „nejblíž“: from the places of OpenStreetMap (`co`, the word they are called), or from a source."""
    nazev: str
    co: str | None = None
    zdroj: str | None = None        # id of a source with positions
    text: str | None = None         # its attribute to show (the lines of a stop)
    pred_text: str = ""
    stav: str | None = None         # the attribute with the day the data are from: said when it is half a year ago
    jen: str | None = None          # a regular expression the name must fit

    @field_validator("jen")
    @classmethod
    def _regex(cls, v):
        if v:
            re.compile(v)
        return v


class Vrstva(_M):
    """An ArcGIS layer with a point for every address and the school it belongs to."""
    url: str
    stupen: str | None = None       # said only when the layers of a group differ
    kod: str = "KOD_ADRES"
    ulice: str = "ulice"
    cisla: str = "cisla"
    skola: str = "NAZEV"
    adresa: str | None = None
    web: str | None = None


class Skoly(_M):
    nazev: str
    vrstvy: list[Vrstva] = Field(min_length=1)


class Dvur(_M):
    nazev: str
    adresa: str | None = None
    hodiny: str | None = None
    lat: float
    lon: float


class Odkaz(_M):
    nazev: str
    text: str | None = None
    url: str | None = None


class Odpad(_M):
    dvory: list[Dvur] = Field(default_factory=list)
    dalsi: list[Odkaz] = Field(default_factory=list)
    url: str | None = None          # everything about waste on the town's web
    overeno: str | None = None      # when a person last compared this with it


NEJBLIZ = [Nejblizsi(nazev="Lékárna", co="Lékárna"), Nejblizsi(nazev="Pošta", co="Pobočka České pošty"), Nejblizsi(nazev="Supermarket", co="Supermarket"),
           Nejblizsi(nazev="Kontejnery na tříděný odpad", co="Kontejnery na tříděný odpad"), Nejblizsi(nazev="Dětské hřiště", co="Dětské hřiště"),
           Nejblizsi(nazev="Bankomat", co="Bankomat"), Nejblizsi(nazev="Knihovna", co="Knihovna"), Nejblizsi(nazev="Veřejné WC", co="Toaleta")]


class Okoli(_M):
    nejbliz: list[Nejblizsi] = Field(default_factory=lambda: list(NEJBLIZ))
    skoly: list[Skoly] = Field(default_factory=list)
    skoly_poznamka: str | None = None
    odpad: Odpad | None = None


def nacti(cfg=None) -> Okoli:
    s = (cfg or config.get()).sekce.get("okoli")
    return Okoli.model_validate(dict(getattr(s, "model_extra", None) or {}))


def chyby(cfg) -> list[tuple[str, str]]:
    """Mistakes of `sekce.okoli` for the configuration's check."""
    try:
        o = nacti(cfg)
    except ValidationError as e:
        return [(".".join(["sekce.okoli", *map(str, x["loc"])]), x["msg"].removeprefix("Value error, ")) for x in e.errors()]
    except re.error as e:
        return [("sekce.okoli.nejbliz", f"neplatný regulární výraz ({e})")]
    zname = {z.id for z in cfg.zdroje}
    return [(f"sekce.okoli.nejbliz.{i}", f"neznámý zdroj {n.zdroj!r}" if n.zdroj else "potřebuje `co`, nebo `zdroj`")
            for i, n in enumerate(o.nejbliz) if (n.zdroj not in zname if n.zdroj else not n.co)]
