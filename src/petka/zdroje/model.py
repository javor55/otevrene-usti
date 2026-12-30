"""How a data source is described in the configuration (`zdroje:`), ADR 0004.

A source says where to download (`stahovani`), what format it is in, and how its items map to
the common record (`mapovani`). Pure models: no I/O, imported by petka.config.
"""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DO_KALENDARE = ("jednani", "svoz")     # kinds whose records are only days of the calendar (petka.kalendar); `akce` has pages too

_ID = r"^[a-z][a-z0-9_-]{0,47}$"

Format = Literal["json", "geojson", "csv", "xlsx", "xml", "rss", "html", "ofn-uredni-deska"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Stahovani(_Model):
    url: str = Field(description="Adresa zdroje (http/https). Tajné části jako ${PROMENNA}.")
    format: Format = Field(description="Formát odpovědi. ofn-* jsou hotové profily otevřených formálních norem.")
    hlavicky: dict[str, str] = Field(default_factory=dict, description="HTTP hlavičky, např. Authorization.")
    parametry: dict[str, str] = Field(default_factory=dict, description="Parametry dotazu (?klic=hodnota). „{dnes}“ je dnešní datum "
                                                                        "(2026-12-28), „{dnes:%d.%m.%Y}“ totéž v jiném tvaru.")
    kodovani: str | None = Field(None, description="Kódování textu (CSV), výchozí podle odpovědi / utf-8.")
    oddelovac: str = Field(",", min_length=1, max_length=1, description="Oddělovač sloupců CSV.")
    timeout: float = Field(60, gt=0, le=600, description="Kolik sekund čekat na odpověď.")
    list: str | None = Field(None, description="XLSX: název listu; výchozí první list.")
    radek_hlavicky: int = Field(1, ge=1, le=100, description="XLSX: řádek s názvy sloupců (nad ním bývá nadpis).")


class Mapovani(_Model):
    """Where each field of a record is in an item of the source.

    A path is: JSON / GeoJSON – dots and indexes from the item (`nazev.cs`, `prilohy[0].url`,
    `properties.name`); CSV and XLSX – the column's header; XML / RSS – a child element's tag
    (`title`, `pubDate`, `{namespace}tag`, `a/b` for nested) or `@attr`; HTML – a CSS selector
    inside the item (`h3 a`, `.datum`), its text, or `selector@attr` (`a@href`), `@attr` of the
    item itself, `.` the item's own text. `polozky` finds the items in the whole document (JSON:
    `data.items[*]`, XML: an ElementTree path `.//item`, HTML: a CSS selector `table.deska tr`).
    A value with `{path}` in it is a template: `https://mesto.cz/akce?id={id}`. After ` =~ ` a
    regular expression picks a part of the text: `strong =~ Datum svozu: (.+)` (its first group).
    HTML: `^ h1` is looked for in the whole page, not in the item (a year only its heading says).
    """
    polozky: str | None = Field(None, description="Kde jsou položky v dokumentu; výchozí podle formátu.")
    klic: str | None = Field(None, description="Id položky ve zdroji; bez něj se id počítá z obsahu.")
    titulek: str | None = None
    text: str | None = None
    url: str | None = None
    zverejneno: str | None = Field(None, description="Kdy se položka objevila.")
    od: str | None = Field(None, description="Platnost nebo termín od.")
    do: str | None = Field(None, description="Platnost nebo termín do.")
    lat: str | None = Field(None, description="Zeměpisná šířka (WGS84).")
    lon: str | None = Field(None, description="Zeměpisná délka (WGS84).")
    adresa: str | None = Field(None, description="Adresa nebo místo slovy (pro geokódování).")
    atributy: dict[str, str] = Field(default_factory=dict,
                                     description="Další pole záznamu: název → cesta (částka, dodavatel…).")

    def paths(self) -> list[tuple[str, str]]:
        """(field, path) of every mapped field, attributes as `atributy.<name>`."""
        own = [(k, getattr(self, k)) for k in ("klic", "titulek", "text", "url", "zverejneno", "od", "do",
                                               "lat", "lon", "adresa") if getattr(self, k)]
        return own + [(f"atributy.{k}", v) for k, v in self.atributy.items()]


class Podrobnosti(_Model):
    """What only the item's own page says: the same paths, in the whole page at the item's `url` (HTML). What
    is found there replaces the value from the list. A page is read once, then again only when the item changed."""
    text: str | None = None
    adresa: str | None = None
    atributy: dict[str, str] = Field(default_factory=dict)

    def paths(self) -> list[tuple[str, str]]:
        return [(k, v) for k, v in (("text", self.text), ("adresa", self.adresa)) if v] + [(f"atributy.{k}", v) for k, v in self.atributy.items()]


class Zdroj(_Model):
    id: str = Field(pattern=_ID, description="Krátké id zdroje: v API (`?zdroj=`) a datech.")
    nazev: str = Field(description="Název pro lidi, např. „Úřední deska ÚMO Střekov“.")
    druh: str = Field(pattern=_ID, description="Druh záznamů: oznameni, zprava, zakazka, misto… Do kalendáře patří akce, "
                                                 "jednani (zasedání zastupitelstva) a svoz (odpad); na stránku Výpadky vypadek.")
    zapnuto: bool = True
    rozvrh: str | None = Field(None, description="Kdy stahovat (cron, místní čas), např. „17 * * * *“; "
                                                 "bez rozvrhu jen ručně (`petka zdroj stahnout`).")
    stahovani: Stahovani
    mapovani: Mapovani = Mapovani()
    podrobnosti: Podrobnosti | None = Field(None, description="Co je až na vlastní stránce položky (HTML na její `url`): text, adresa, "
                                                              "atributy. Cesty jako v mapování. Stránka se čte znovu, jen když se položka změnila.")
    jen: dict[str, str] = Field(default_factory=dict,
        description="Uložit jen položky, kde pole (titulek, text, adresa nebo atribut) odpovídá regulárnímu výrazu, "
                    "např. obec: ^Ústí nad Labem$ u zdroje za celý kraj.")
    jednotky: list[str] = Field(default_factory=list,
                                description="Obvody (nebo obec), kterých se záznamy týkají; prázdné = celé město.")
    licence: str | None = Field(None, description="Licence dat; bez ní se záznamy neexportují jako otevřená data.")
    citace: str | None = Field(None, description="Jak zdroj citovat.")
    stranka: str | None = Field(None, description="Stránka zdroje pro lidi.")
    vynechat: list[str] = Field(default_factory=list,
        description="Položky, které se vůbec neuloží: regulární výrazy hledané v titulku, bez ohledu na velikost písmen.")
    kategorie: dict[str, list[str]] = Field(default_factory=dict,
        description="Sloučení podrobných druhů do několika pro lidi: název → hodnoty kteréhokoli atributu, např. "
                    "sport: [sportovní, hokej]. Vybraný název je v atributu `kategorie`; rozhoduje první shoda shora.")
    doplnit: dict[Annotated[str, Field(pattern=r"^(titulek|text|url|adresa|atributy\.[a-z0-9_]+)$")], str] = Field(default_factory=dict,
        description="Co položky samy neuvádějí: pole (titulek, text, url, adresa, atributy.název) → pevný text, např. "
                    "titulek: Zasedání zastupitelstva.")
    neukladat: list[str] = Field(default_factory=list,
                                 description="Atributy, které se nikdy neuloží (osobní údaje).")
    min_podil: float = Field(0.7, ge=0, le=1,
                             description="Když zdroj vrátí méně než tento podíl minulého počtu, neuloží se (výpadek).")
    po_zmizeni: Literal["sejmout", "ponechat"] = Field(
        "sejmout", description="Co se záznamem, který ze zdroje zmizel: označit jako sejmutý, nebo nechat.")

    @field_validator("rozvrh")
    @classmethod
    def _cron(cls, v):
        from ..beh.cron import check
        return check(v)

    @field_validator("vynechat")
    @classmethod
    def _regex(cls, v):
        for pattern in v:
            try:
                re.compile(pattern)
            except re.error as e:
                raise ValueError(f"vynechat: neplatný regulární výraz „{pattern}“ ({e})") from None
        return v

    @model_validator(mode="after")
    def _mapping_needed(self):
        if not self.stahovani.format.startswith("ofn-") and not (self.mapovani.titulek or self.mapovani.text or self.doplnit.get("titulek")):
            raise ValueError(f"zdroj {self.id}: mapovani potřebuje aspoň titulek nebo text")
        from .formaty import cesty, vyrazy
        podrobne = self.podrobnosti.paths() if self.podrobnosti else []
        if podrobne and not self.mapovani.url:
            raise ValueError(f"zdroj {self.id}: podrobnosti potřebují mapovani.url (adresu stránky položky)")
        for pole, vyraz in self.jen.items():
            try:
                re.compile(vyraz)
            except re.error as e:
                raise ValueError(f"zdroj {self.id}: jen.{pole}: neplatný regulární výraz „{vyraz}“ ({e})") from None
        for name, path in [*self.mapovani.paths(), *podrobne]:
            for cast in vyrazy(path):
                try:
                    re.compile(cast)
                except re.error as e:
                    raise ValueError(f"zdroj {self.id}: mapovani.{name}: neplatný regulární výraz „{cast}“ ({e})") from None
        if self.stahovani.format == "html":
            if not self.mapovani.polozky:
                raise ValueError(f"zdroj {self.id}: HTML potřebuje mapovani.polozky (CSS selektor položky, např. „table tr“)")
            from cssselect import GenericTranslator, SelectorError
            for name, path in [("polozky", self.mapovani.polozky), *((n, c) for n, p in [*self.mapovani.paths(), *podrobne] for c in cesty(p))]:
                sel = path.split("@", 1)[0].removeprefix("^").strip()
                if sel and sel != ".":
                    try:
                        GenericTranslator().css_to_xpath(sel)
                    except SelectorError as e:
                        raise ValueError(f"zdroj {self.id}: mapovani.{name}: neplatný CSS selektor „{sel}“ ({e})") from None
        return self
