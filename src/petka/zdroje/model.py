"""How a data source is described in the configuration (`zdroje:`), ADR 0004.

A source says where to download (`stahovani`), what format it is in, and how its items map to
the common record (`mapovani`). Pure models: no I/O, imported by petka.config.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_ID = r"^[a-z][a-z0-9_-]{0,47}$"

Format = Literal["json", "geojson", "csv", "xml", "rss", "ofn-uredni-deska"]
FORMATY: tuple[str, ...] = Format.__args__


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Stahovani(_Model):
    url: str = Field(description="Adresa zdroje (http/https). Tajné části jako ${PROMENNA}.")
    format: Format = Field(description="Formát odpovědi. ofn-* jsou hotové profily otevřených formálních norem.")
    hlavicky: dict[str, str] = Field(default_factory=dict, description="HTTP hlavičky, např. Authorization.")
    parametry: dict[str, str] = Field(default_factory=dict, description="Parametry dotazu (?klic=hodnota).")
    kodovani: str | None = Field(None, description="Kódování textu (CSV), výchozí podle odpovědi / utf-8.")
    oddelovac: str = Field(",", min_length=1, max_length=1, description="Oddělovač sloupců CSV.")
    timeout: float = Field(60, gt=0, le=600, description="Kolik sekund čekat na odpověď.")


class Mapovani(_Model):
    """Where each field of a record is in an item of the source.

    A path is: JSON / GeoJSON – dots and indexes from the item (`nazev.cs`, `prilohy[0].url`,
    `properties.name`); CSV – the column's header; XML / RSS – a child element's tag
    (`title`, `pubDate`, `{namespace}tag`, `a/b` for nested) or `@attr`. `polozky` finds the
    items in the whole document (JSON: `data.items[*]`, XML: an ElementTree path `.//item`).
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


class Zdroj(_Model):
    id: str = Field(pattern=_ID, description="Krátké id zdroje: v API (`?zdroj=`) a datech.")
    nazev: str = Field(description="Název pro lidi, např. „Úřední deska ÚMO Střekov“.")
    druh: str = Field(pattern=_ID, description="Druh záznamů: oznameni, smlouva, akce, uzavirka…")
    zapnuto: bool = True
    rozvrh: str | None = Field(None, description="Kdy stahovat (cron, místní čas), např. „17 * * * *“; "
                                                 "bez rozvrhu jen ručně (`petka zdroj stahnout`).")
    stahovani: Stahovani
    mapovani: Mapovani = Mapovani()
    jednotky: list[str] = Field(default_factory=list,
                                description="Obvody (nebo obec), kterých se záznamy týkají; prázdné = celé město.")
    licence: str | None = Field(None, description="Licence dat; bez ní se záznamy neexportují jako otevřená data.")
    citace: str | None = Field(None, description="Jak zdroj citovat.")
    stranka: str | None = Field(None, description="Stránka zdroje pro lidi.")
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

    @model_validator(mode="after")
    def _mapping_needed(self):
        if not self.stahovani.format.startswith("ofn-") and not (self.mapovani.titulek or self.mapovani.text):
            raise ValueError(f"zdroj {self.id}: mapovani potřebuje aspoň titulek nebo text")
        return self
