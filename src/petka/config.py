"""The portal's configuration: which territory it serves, how it is called, which bodies vote and
which sections run (docs/PLAN-UNIVERZALNI.md, ADR 0003).

One deployment serves one territory (a town, with or without městské obvody), described by one
YAML file. The file is found as:

  1. `PETKA_CONFIG` (a path), else
  2. `config/portal.yaml` in the repository, else
Without either the portal doesn't start and says what to copy (config/priklady/ has examples).

The models below are the single source of truth: `petka config schema` writes their JSON Schema
(for the web editor and for editors with YAML language servers), `petka config validate` checks a
file. Secrets never belong here; a string `${NAME}` is replaced by the environment variable NAME.
"""

import datetime as dt
import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .zdroje.model import Zdroj

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "config" / "portal.yaml"

_ID = r"^[a-z][a-z0-9_-]{0,31}$"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


_BARVA = r"^#[0-9a-fA-F]{6}$"


class Znacka(_Model):
    logo: str = Field("auto", description="Logo v hlavičce (na barevném pozadí): soubor vedle konfigurace (nahraje ho /admin/vzhled) nebo ve "
                                          "static/; `auto` = štít s prvním písmenem zkratky portálu.")
    favicon: str = Field("auto", description="Ikona webu a logo na bílém, soubor jako u loga; `auto` jako u loga.")
    podtitul: str = Field("", max_length=40, description="Druhý řádek vedle loga, např. „Ústí nad Labem“ pod „Otevřené Ústí“.")
    ikony: str = Field("auto", description="Složka s vlastními ikonami (favicon.ico, apple-touch-icon.png, icon-192.png, "
                                           "icon-512.png) a obrázkem pro sdílení (og.png, 1200 × 630, titulek stránky se "
                                           "kreslí do výšky 175–470): cesta ve static/ nebo vedle konfiguračního souboru. "
                                           "Co ve složce není, a při `auto` všechno, se nakreslí ze zkratky a barvy.")
    barva: str = Field("#de091c", pattern=r"^#[0-9a-fA-F]{6}$",
                       description="Hlavní barva webu (hlavička, pásy). Odkazy dostanou její tmavší odstín, když nemají vlastní `barva_odkazu`.")
    barva_odkazu: str | None = Field(None, pattern=_BARVA, description="Barva odkazů a pruhu pod hlavičkou, např. „#3273bf“.")
    barva_textu: str | None = Field(None, pattern=_BARVA, description="Barva textu a tmavých tlačítek; výchozí skoro černá.")
    barva_ploch: str | None = Field(None, pattern=_BARVA, description="Barva světlých ploch (rámečky, pruhy v seznamech); výchozí světle šedá.")
    pismo: Literal["bricolage", "roboto"] = Field("bricolage", description="Písmo webu: `bricolage` (Bricolage Grotesque) nebo `roboto`.")
    tvar: Literal["rovny", "seriznuty"] = Field("rovny", description="`seriznuty` = záhlaví a patička se seříznutým rohem (27°) a patička v hlavní barvě.")
    kalendar: dict[Literal["akce", "stihnout", "zasedani", "odpad", "vypadky", "zmeny", "volno"], Annotated[str, Field(pattern=_BARVA)]] = Field(
        default_factory=dict, description="Barvy teček v Kalendáři podle druhu, např. akce: „#3273bf“; ostatní zůstanou výchozí.")

    @model_validator(mode="after")
    def _citelne(self):
        """A colour nobody could read is a mistake of the setting, not of the reader's eyes."""
        from .spolecne.barvy import kontrast, rgb
        bila, plocha = "#ffffff", self.barva_ploch or "#e8ecf0"
        for co, barva, na, mez in (("barva_odkazu", self.barva_odkazu, bila, 4.5), ("barva_textu", self.barva_textu, plocha, 7),
                                   *((f"kalendar.{k}", v, bila, 3) for k, v in self.kalendar.items())):
            if barva and kontrast(rgb(barva), rgb(na)) < mez:
                raise ValueError(f"{co}: barva {barva} je na světlém pozadí špatně čitelná, zvolte tmavší")
        return self


class Soukromi(_Model):
    """What only the operator knows for the page Soukromí; what is empty the page doesn't claim."""
    server: str = Field("", description="Kde běží server portálu, 6. pád, např. „v Česku u společnosti …“.")
    hledani: str = Field("", description="Kde běží server hledání podle smyslu (`EMBED_URL`), např. „na našem serveru v Česku“.")
    chyby: str = Field("", description="Kde se ukládají hlášení chyb (`SENTRY_DSN`), např. „na našem serveru“.")
    chyby_dny: int | None = Field(None, ge=1, description="Po kolika dnech se hlášení chyb mažou.")
    posta: str = Field("", description="Kdo rozesílá e-maily Mého přehledu, např. „společnost Brevo (Francie)“ nebo „poštovní server města“.")
    platnost: dt.date | None = Field(None, description="Od kdy znění stránky platí (RRRR-MM-DD).")


class Posta(_Model):
    """The mail server Můj přehled sends through (/admin/upozorneni). The password is never here."""
    zapnuto: bool = Field(False, description="Nabízet na Mém přehledu souhrn e-mailem a posílat ho.")
    server: str = Field("", description="Poštovní server, např. „smtp-relay.brevo.com“.")
    port: int = Field(587, ge=1, le=65535)
    sifrovani: Literal["starttls", "tls", "bez"] = Field("starttls", description="`starttls` (port 587), `tls` (port 465), `bez` jen pro server ve vlastní síti bez přihlášení.")
    uzivatel: str = Field("", description="Přihlašovací jméno k serveru. Heslo je v administraci nebo v proměnné SMTP_HESLO, nikdy tady.")
    odesilatel: str = Field("", description="Adresa, ze které e-maily chodí, např. „prehled@otevreneusti.cz“.")

    @model_validator(mode="after")
    def _uplne(self):
        if self.zapnuto and not (self.server and self.odesilatel):
            raise ValueError("zapnutá pošta potřebuje `server` a `odesilatel`")
        if self.odesilatel and not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", self.odesilatel):
            raise ValueError("`odesilatel` není e-mailová adresa")
        if self.sifrovani == "bez" and self.uzivatel:
            raise ValueError("s přihlášením je šifrování nutné, jinak by heslo šlo sítí čitelně")
        return self


class Pristupnost(_Model):
    """The assessment behind the page Přístupnost. Without `datum` the page says there was none."""
    datum: dt.date | None = Field(None, description="Kdy byla přístupnost tohoto nasazení posouzena (RRRR-MM-DD).")
    zpusob: list[str] = Field(default_factory=list, description="Jak se posuzovalo: odrážky na stránce, např. "
                                                                "„automatické testy (axe) na všech typech stránek“.")
    prezkoumano: dt.date | None = Field(None, description="Kdy bylo prohlášení naposledy přezkoumáno; výchozí = datum.")
    povinny_subjekt: bool = Field(False, description="Provozuje portál povinný subjekt podle zákona č. 99/2019 Sb. (např. město)?")

    @model_validator(mode="after")
    def _how(self):
        if self.datum and not self.zpusob:
            raise ValueError("u data posouzení uveďte i `zpusob`: jak se přístupnost posuzovala")
        return self


class Portal(_Model):
    nazev: str = Field(min_length=1, description="Název portálu, např. „Otevřené Ústí“.")
    zkratka: str = Field(min_length=1, description="Krátký název (ikona na ploše telefonu, PWA), např. „Ústí“.")
    url: str = Field(description="Veřejná adresa portálu (kanonické odkazy, feedy, MCP).")
    popis: str = Field("", description="Popis webu do meta description a na úvod.")
    paticka: str = Field("", description="Celý text patičky: kdo za webem stojí a co je závazné (smí obsahovat <b>, <a>). Prázdné = "
                                         "složí se z `provozovatel` a `oficialni`.")
    provozovatel: str = Field("", description="Kdo portál provozuje; začátek patičky, dokud není vyplněná `paticka`.")
    oficialni: bool = Field(False, description="Provozuje portál město? Řídí se tím stránka Přístupnost (povinný subjekt podle zákona "
                                               "č. 99/2019 Sb.) a kontrola před spuštěním. `false` a prázdná `paticka`: patička dodá „Nejde o oficiální web města.“")
    nahlasit: str = Field("", description="Poznámka pod formulářem Nahlásit chybu, kam závady ve městě nepatří. Prázdné = výchozí.")
    zdroj_dat: str = Field("", description="Jak citovat data, např. „zdroj: Statutární město Ústí nad Labem“.")
    kontakt: str = Field("", description="Kontaktní e-mail (patička, security.txt, ochrana osobních údajů).")
    spravce: str = Field("", description="Správce osobních údajů (stránka Soukromí), např. jméno provozovatele.")
    o_projektu: list[str] = Field(default_factory=list,
                                  description="Odstavce „o projektu“ na úvodní stránce (smí obsahovat <b>, <a>).")
    repozitar: str = Field("https://github.com/javor55/otevrene-usti",
                           description="Zdrojový kód (patička, hlášení chyb: <repozitar>/issues/new).")
    uvodni_stranka: str = Field("ulice", description="Sekce, která dělá úvodní stránku (musí mít `front`).")
    priklad_ulice: str = Field("Masarykova", description="Ulice do nápovědy hledání („Napište ulici, třeba …“).")
    znacka: Znacka = Znacka()
    indexovat: bool = Field(True, description="Smí portál indexovat vyhledávače? Na uzavřený pilot `false` "
                                              "(robots.txt zakáže vše, stránky dostanou noindex).")
    soukromi: Soukromi = Soukromi()
    posta: Posta = Posta()
    pristupnost: Pristupnost = Pristupnost()
    casove_pasmo: str = Field("Europe/Prague", description="Časové pásmo rozvrhů úloh a zdrojů (IANA).")

    @field_validator("kontakt")
    @classmethod
    def _email(cls, v):
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("tohle není e-mailová adresa; nemáte-li ji zatím, nechte pole prázdné")
        return v

    @field_validator("casove_pasmo")
    @classmethod
    def _tz(cls, v):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"neznámé časové pásmo {v!r}") from None
        return v


class Obvod(_Model):
    id: str = Field(pattern=_ID, description="Krátké id obvodu: v URL, API (`?obvod=`) a datech.")
    nazev: str = Field(description="Úplný název, např. „Městský obvod Pardubice V“.")
    zkratka: str = Field(description="Jak ho jmenují texty, např. „MO Pardubice V“.")
    kratky: str | None = Field(None, description="Nejkratší název, např. „Pardubice V“, „Neštěmice“ (výchozí: zkratka).")
    v: str | None = Field(None, description="6. pád s předložkou, např. „v Pardubicích V“, „v Neštěmicích“.")
    genitiv: str | None = Field(None, description="2. pád, např. „Pardubic V“, „Neštěmic“.")
    ruian_momc: int = Field(description="Kód MOMC v RÚIAN (ČÚZK).")
    ico: str | None = Field(None, description="IČO obvodu, pokud má vlastní úřad.")
    parametry: dict[str, Any] = Field(default_factory=dict,
                                      description="Parametry adaptérů zdrojů pro tento obvod (např. id desky).")


class Obec(_Model):
    id: str = Field(pattern=_ID, description="Krátké id obce.")
    nazev: str = Field(description="Název obce, např. „Ústí nad Labem“.")
    v: str | None = Field(None, description="6. pád s předložkou, např. „v Ústí nad Labem“, „v Pardubicích“.")
    genitiv: str | None = Field(None, description="2. pád, např. „Ústí nad Labem“, „Pardubic“.")
    ruian: int = Field(description="Kód obce v RÚIAN (ČÚZK).")
    ico: str | None = Field(None, description="IČO obce (registr smluv, Monitor státní pokladny).")


class Web(_Model):
    """One web the deployment answers: its hosts and which unit its pages are about."""
    jednotka: str = Field(description="Id obvodu (nebo obce), o kterém web je.")
    nazev: str | None = Field(None, description="Název portálu pro tento web; jinak portal.nazev.")
    domeny: list[str] = Field(default_factory=list, description="Domény webu (bez www.).")
    parametry: dict[str, Any] = Field(default_factory=dict)


Bbox = tuple[float, float, float, float]


class Mapa(_Model):
    """The base map and the boxes code needs; all boxes are (západ, jih, východ, sever) in WGS84."""
    pmtiles: str = Field(description="Mapový podklad (výřez Protomaps), např. map/usti.pmtiles. Hledá se v DATA_DIR/map/ "
                                     "(tam ho uloží `petka mapa stahnout`), potom podle cesty vedle konfigurace a v repozitáři.")
    obec: Bbox = Field(description="Obálka obce (RÚIAN): hledání adres, kontrola, že místo leží ve městě.")
    uvod: Bbox = Field(description="Co mapa ukáže po otevření.")
    max: Bbox = Field(description="Dál mapu posunout nejde (= rozsah výřezu podkladu).")
    adresy: Bbox | None = Field(None, description="Obálka pro hledání adres z usnesení; výchozí = obec.")

    @field_validator("obec", "uvod", "max", "adresy")
    @classmethod
    def _box(cls, b):
        if b is not None and not (b[0] < b[2] and b[1] < b[3]):
            raise ValueError("obálka musí být (západ, jih, východ, sever)")
        return b


class Uzemi(_Model):
    obec: Obec
    mapa: Mapa
    obvody: list[Obvod] = Field(default_factory=list,
                                description="Městské obvody nebo části. Prázdné = město bez obvodů.")
    weby: list[Web] = Field(default_factory=list,
                            description="Weby nasazení; první je výchozí. Prázdné = jeden web o celé obci.")
    ulice_aliasy: dict[str, str] = Field(
        default_factory=dict,
        description="Lidové nebo starší názvy ulic v dokumentech → název v RÚIAN, např. „ČSA“: „Čs. armády“ "
                    "(hledání míst z usnesení a úřední desky na mapě).")

    @model_validator(mode="after")
    def _ids(self):
        ids = [o.id for o in self.obvody]
        if len(set(ids)) != len(ids):
            raise ValueError("id obvodů se opakují")
        if self.obec.id in ids:
            raise ValueError("id obce se nesmí shodovat s id obvodu")
        known = set(ids) | {self.obec.id}
        for w in self.weby:
            if w.jednotka not in known:
                raise ValueError(f"web: neznámá jednotka {w.jednotka!r} (známé: {', '.join(sorted(known))})")
        hosts = [h for w in self.weby for h in w.domeny]
        if len(set(hosts)) != len(hosts):
            raise ValueError("doména je u dvou webů")
        return self


class Zapisy(_Model):
    """Where an organ's minutes and resolutions are published (petka.usneseni.scrape): pages with
    links to the documents; a link whose title fits `vzor` is a meeting's document."""
    stranky: list[str] = Field(min_length=1, description="Stránky s odkazy na dokumenty (i archiv).")
    podstranky: str | None = Field(None, description="CSS selektor odkazů na podstránky (např. roky), "
                                                     "které se projdou o úroveň níž.")
    odkazy: str = Field("a[href]", description="CSS selektor odkazů na dokumenty.")
    nazev: str | None = Field(None, description="CSS selektor názvu uvnitř odkazu; jinak text odkazu.")
    vzor: str | None = Field(
        None, description="Regulární výraz nad názvem odkazu se skupinami num (číslo jednání), d, m, y "
                          "(datum; m i slovem – „září“) a nepovinně kind (ustavující jednání smí být bez num); jen odkazy, které mu odpovídají, jsou dokumenty "
                          "jednání. Bez něj názvy typu „Usnesení z 20. řádného jednání … ze dne 17.12.2025“.")
    cislo: str | None = Field(
        None, description="Regulární výraz čísla usnesení na samostatném řádku PDF, např. "
                          "„\\d+/\\d+Z/\\d{2}“ (Ústí: 156/10Z/23). Jen dokumenty bez hlasování.")

    @field_validator("vzor")
    @classmethod
    def _vzor(cls, v):
        return _vzor_jednani(v) if v else v

    @field_validator("cislo")
    @classmethod
    def _cislo(cls, v):
        if v:
            _regex(v)
        return v


class Dokumenty(_Model):
    """Links on pages, one document (or video) per meeting; its title gives the number and the day."""
    stranky: list[str] = Field(min_length=1, description="Stránky s odkazy (i archiv).")
    odkazy: str = Field("a[href]", description="CSS selektor odkazů.")
    vzor: str = Field(description="Regulární výraz nad textem odkazu se skupinami num (číslo jednání), d, m, y (datum). "
                                  "Odkazy, které mu neodpovídají, se přeskočí.")

    @field_validator("vzor")
    @classmethod
    def _vzor(cls, v):
        return _vzor_jednani(v)


class Vybory(_Model):
    """Committees: a page linking one page per committee with a table „předseda: | jméno“."""
    stranka: str = Field(description="Stránka s odkazy na výbory.")
    odkazy: str = Field(description="CSS selektor odkazů na jednotlivé výbory; text odkazu je název výboru.")
    radky: str = Field("table tr", description="CSS selektor řádků: v první buňce funkce, v druhé jména pod sebou.")


class Clenove(_Model):
    """Who sits in an organ and how they vote (petka.zastupitele)."""
    stranka: str = Field(description="Stránka se složením orgánu.")
    skupina: str = Field("h2, h3", description="CSS selektor nadpisu skupiny: u zastupitelstva strana, u rady funkce. Jména pod ním do ní patří.")
    jmeno: str = Field("strong", description="CSS selektor jména.")
    nazvy: dict[str, str] = Field(default_factory=dict,
                                  description="Jak skupinu psát na webu, když ji město píše jinak: „Náměstci primátora“: „náměstek primátora“, "
                                              "„VÚ+ZLS“: „Vaše Ústí s podporou Za lepší Střekov“.")
    jmena: dict[str, str] = Field(default_factory=dict,
                                  description="Jeden člověk pod dvěma jmény (změna příjmení): starší jméno: nynější, bez titulů.")
    hlasovani: Dokumenty | None = Field(None, description="PDF s hlasováním podle jmen, jedno za jednání.")
    ucast: str | None = Field(None, description="PDF s tabulkou účasti na jednáních.")
    videa: Dokumenty | None = Field(None, description="Videozáznamy jednání.")
    vybory: Vybory | None = None


def _vzor_jednani(v: str) -> str:
    missing = {"num", "d", "m", "y"} - set(_regex(v).groupindex)
    if missing:
        raise ValueError(f"vzor potřebuje skupiny (?P<num>…), (?P<d>…), (?P<m>…), (?P<y>…); chybí {', '.join(sorted(missing))}")
    return v


def _regex(v: str) -> re.Pattern:
    try:
        return re.compile(v)
    except re.error as e:
        raise ValueError(f"neplatný regulární výraz: {e}") from None


class Organ(_Model):
    id: str = Field(pattern=_ID, description="Id orgánu, např. zm, rm, zmo, rmo, zmo-nestemice. Je v adresách "
                                             "jednání; usnesení orgánů jiné jednotky, než o které je web, ho mají i v adrese.")
    nazev: str
    zkratka: str | None = Field(None, description="Zkratka v textech, např. ZMO Střekov; výchozí id velkými písmeny.")
    jednotka: str = Field(description="Id obce nebo obvodu, jehož je orgán.")
    mandatu: int = Field(gt=0, description="Počet členů; kvorum je nadpoloviční většina.")
    druh: Literal["zastupitelstvo", "rada"] | None = Field(
        None, description="Zastupitelstvo, nebo rada; výchozí podle id (z…, r…).")
    zapisy: Zapisy | None = Field(None, description="Kde orgán zveřejňuje zápisy a usnesení (sběr dokumentů).")
    clenove: Clenove | None = Field(None, description="Kdo v orgánu je, jak hlasuje a jak chodí na jednání (stránka Zastupitelé).")

    @property
    def typ(self) -> str:
        """zastupitelstvo | rada (from `druh`, else the first letter of the id)."""
        return self.druh or ("rada" if self.id.startswith("r") else "zastupitelstvo")

    @property
    def body(self) -> str:
        """The organ's code in the resolutions' data: zmo (an assembly) or rmo (a council)."""
        return "rmo" if self.typ == "rada" else "zmo"


class Sekce(BaseModel):
    """A section's switch and its source settings. Which keys a section reads is the section's
    business (they get validated by its adapter); unknown keys are allowed here."""
    model_config = ConfigDict(extra="allow", frozen=True)
    zapnuto: bool = True
    adapter: str | None = Field(None, description="Odkud sekce bere data, má-li na výběr. Rozpočet: `monitor` (výchozí; Monitor "
                                              "státní pokladny, kterákoli obec podle IČO) nebo `gordic` (rozklikávací "
                                              "rozpočet Pardubic).")
    # an own section over the records of sources, without code (docs/ZDROJE.md, kap. 6)
    typ: Literal["seznam"] | None = Field(
        None, description="Vlastní sekce nad záznamy zdrojů bez programování: `seznam` (hledání, filtr obvodu, "
                          "odkaz na mapu). Bez `typ` jde o sekci s vlastním kódem.")
    nazev: str | None = Field(None, description="Název sekce v menu a nadpisu (sekce s `typ`).")
    otazka: str | None = Field(None, description="Otázka, na kterou sekce odpovídá, např. „Co se ve městě chystá?“.")
    popis: str | None = Field(None, description="Odstavec pod nadpisem (smí obsahovat <b>, <a>).")
    zdroje: list[str] = Field(default_factory=list, description="Id zdrojů, jejichž záznamy sekce ukazuje; prázdné = všechny.")
    druhy: list[str] = Field(default_factory=list, description="Jen tyto druhy záznamů; prázdné = všechny.")
    skupina: str = Field("Město", description="Skupina v menu (Radnice, Finance, Veřejný prostor nebo nová).")

    @model_validator(mode="after")
    def _own_section(self):
        if self.typ and not (self.nazev and self.otazka):
            raise ValueError("sekce s `typ` potřebuje `nazev` a `otazka`")
        return self


class Uloha(_Model):
    """A scheduled task's settings (petka.beh.ulohy); a missing task runs on its default schedule."""
    zapnuto: bool = Field(True, description="Vypnutá úloha neběží a hlídač ji nepostrádá.")
    rozvrh: str | None = Field(None, description="Jiný rozvrh než výchozí (cron, místní čas), např. „15 6 * * *“.")

    @field_validator("rozvrh")
    @classmethod
    def _cron(cls, v):
        from .beh.cron import check
        return check(v)


class Zalohy(_Model):
    """How many backups stay on the server (petka.zaloha); when they are made is `ulohy.zaloha`."""
    nechat: int = Field(7, ge=1, le=30, description="Kolik posledních záloh nechávat na serveru; starší smaže další záloha.")


class Config(_Model):
    portal: Portal
    uzemi: Uzemi
    organy: list[Organ] = Field(default_factory=list)
    sekce: dict[str, Sekce] = Field(default_factory=dict,
                                    description="Sekce podle slugu; chybějící sekce je zapnutá s výchozím nastavením.")
    ulohy: dict[str, Uloha] = Field(default_factory=dict,
                                    description="Plánované úlohy podle jména (`petka scheduler --plan`): vypnutí nebo jiný rozvrh.")
    zalohy: Zalohy = Zalohy()
    zdroje: list[Zdroj] = Field(default_factory=list,
                                description="Zdroje dat bez programování: odkud, v jakém formátu, jak na záznamy (ADR 0004).")

    @field_validator("sekce", mode="before")
    @classmethod
    def _none_is_default(cls, v):
        return {k: (s if s is not None else {}) for k, s in (v or {}).items()}

    @model_validator(mode="after")
    def _organy(self):
        known = {self.uzemi.obec.id} | {o.id for o in self.uzemi.obvody}
        for o in self.organy:
            if o.jednotka not in known:
                raise ValueError(f"orgán {o.id}: neznámá jednotka {o.jednotka!r}")
        kinds = [(o.jednotka, o.typ) for o in self.organy if o.zapisy]
        if len(set(kinds)) != len(kinds):
            raise ValueError("každá obec a každý obvod má se zápisy (`zapisy`) nejvýš jedno zastupitelstvo a jednu radu")
        ids = [o.id for o in self.organy]
        if len(set(ids)) != len(ids):
            raise ValueError("id orgánů se opakují")
        ids = [z.id for z in self.zdroje]
        if len(set(ids)) != len(ids):
            raise ValueError("id zdrojů se opakují")
        for z in self.zdroje:
            bad = sorted(set(z.jednotky) - known)
            if bad:
                raise ValueError(f"zdroj {z.id}: neznámá jednotka {', '.join(bad)}")
        for slug, s in self.sekce.items():
            bad = sorted(set(s.zdroje) - set(ids))
            if bad:
                raise ValueError(f"sekce {slug}: neznámý zdroj {', '.join(bad)} (známé: {', '.join(ids) or 'žádné'})")
            if s.typ and not re.match(_ID, slug):
                raise ValueError(f"sekce {slug}: slug jen z malých písmen bez diakritiky, číslic a pomlček")
        return self

    def hlasovani(self) -> bool:
        """Whether some organ publishes who voted how (not only the list of adopted resolutions, `zapisy.cislo`)."""
        return any(not o.zapisy.cislo for o in self.organy if o.zapisy)

    def zastupitele(self) -> bool:
        """Whether an organ says where its members are (`organy[].clenove`), so the page Zastupitelé comes from there."""
        return any(o.clenove for o in self.organy)

    def sekce_zapnuta(self, slug: str) -> bool:
        s = self.sekce.get(slug)
        return s is None or s.zapnuto


_ENV = re.compile(r"\$\{([A-Z0-9_]+)\}")


PROMENNE: set[str] = set()      # names of the variables the configurations read so far used (${…})


def _expand(value):
    if isinstance(value, str):
        PROMENNE.update(_ENV.findall(value))
        return _ENV.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


def bez_hodnot(text: str) -> str:
    """A JSON text with the values of the configuration's variables (keys, passwords) back as ${NAME}."""
    values = {n: os.environ.get(n) for n in PROMENNE}
    for name, v in sorted(((n, v) for n, v in values.items() if v), key=lambda x: (-len(x[1]), x[0])):
        text = text.replace(json.dumps(v, ensure_ascii=False)[1:-1], f"${{{name}}}")
    return text


_NEZAVISLY = re.compile(r"nezávisl\w* (?:\w+ )?projekt|ne(?:jde o|ní) (?:\w+ )?web (?:města|úřadu)", re.I)


def pred_spustenim(c: "Config") -> list[tuple[str, str]]:
    """(place in the configuration, what to do) of what a public portal needs and the schema can't require."""
    p, out = c.portal, []
    if not p.indexovat:
        out.append(("portal.indexovat", "Web zakazuje vyhledávače: Google ho nenajde a sítě nemusejí ukázat náhled odkazu. Pro veřejný web to povolte."))
    if not p.spravce:
        out.append(("portal.spravce", "Doplňte správce osobních údajů, stránka Soukromí píše, že není zveřejněný."))
    if not p.kontakt:
        out.append(("portal.kontakt", "Doplňte kontaktní e-mail, je v patičce, na stránkách Soukromí a Přístupnost."))
    if p.posta.zapnuto and not p.soukromi.posta:
        out.append(("portal.soukromi.posta", "Doplňte, kdo rozesílá e-maily. Stránka Soukromí to musí lidem říct."))
    if not p.oficialni and p.znacka.logo != "auto":
        out.append(("portal.znacka.logo", "Web má vlastní logo, ale není označený jako projekt města. Je-li to značka města, použijte ji jen s jeho souhlasem."))
    if p.oficialni:
        out += [(f"portal.{k}", "Text říká, že portál je nezávislý nebo není webem města, ale je označený jako projekt města.")
                for k, v in (("popis", p.popis), ("paticka" if p.paticka else "provozovatel", p.paticka or p.provozovatel), ("o_projektu", " ".join(p.o_projektu))) if _NEZAVISLY.search(v)]
        if not p.pristupnost.datum:
            out.append(("portal.pristupnost", "Město je povinný subjekt podle zákona č. 99/2019 Sb.: nechte posoudit přístupnost a doplňte `datum` a `zpusob`. "
                                              "Prohlášení zatím píše, že posouzená nebyla."))
    return out


def nenastavene(text: str) -> list[tuple[str, str]]:
    """(place in the configuration, NAME) of every ${NAME} the environment doesn't have (or has
    empty): the portal starts, but the source gets no key. Switched-off sources don't matter."""
    try:
        data = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError:
        return []
    out = []

    def walk(v, kde):
        if isinstance(v, str):
            out.extend((kde, n) for n in _ENV.findall(v) if not os.environ.get(n))
        elif isinstance(v, dict) and v.get("zapnuto") is not False:
            for k, x in v.items():
                walk(x, f"{kde}.{k}" if kde else str(k))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{kde}.{x['id'] if isinstance(x, dict) and x.get('id') else i}")
    if isinstance(data, dict):
        walk({k: v for k, v in data.items() if not str(k).startswith("x-")}, "")
    return out


class ConfigError(ValueError):
    """An invalid configuration: `errors` are (location, message) pairs, readable for people."""

    def __init__(self, path: str, errors: list[tuple[str, str]]):
        self.path, self.errors = path, errors
        super().__init__(f"{path}: " + "; ".join(f"{loc}: {msg}" if loc else msg for loc, msg in errors))


class _Loader(yaml.SafeLoader):
    """safe_load that refuses a key twice in one mapping: YAML would quietly keep the last one, and
    a second `usneseni:` under `sekce` would throw away the first block without a word."""

    def construct_mapping(self, node, deep=False):
        if isinstance(node, yaml.MappingNode):
            seen = set()
            for k, _ in node.value:
                if k.tag == "tag:yaml.org,2002:merge":       # << anchors may override, on purpose
                    continue
                key = self.construct_object(k, deep=True)
                if key in seen:
                    raise yaml.constructor.ConstructorError(
                        None, None, f"klíč „{key}“ je v jedné mapě dvakrát (platil by jen poslední)", k.start_mark)
                seen.add(key)
        return super().construct_mapping(node, deep)


# what pydantic says about a value, for people who don't read English
_CESKY = {
    "missing": "chybí povinná hodnota", "extra_forbidden": "neznámý klíč (překlep, nebo patří jinam)",
    "string_type": "má být text (případně ho dejte do uvozovek)", "string_too_short": "nesmí být prázdné",
    "string_pattern_mismatch": "nemá správný tvar ({pattern})", "bool_type": "má být true, nebo false",
    "bool_parsing": "má být true, nebo false", "int_type": "má být celé číslo", "int_parsing": "má být celé číslo",
    "int_from_float": "má být celé číslo", "float_type": "má být číslo", "float_parsing": "má být číslo",
    "list_type": "má být seznam (řádky s pomlčkou nebo [a, b])", "tuple_type": "má být seznam (řádky s pomlčkou nebo [a, b])",
    "dict_type": "má být mapa (klíč: hodnota)", "model_type": "má být mapa (klíč: hodnota)",
    "model_attributes_type": "má být mapa (klíč: hodnota)", "literal_error": "má být jedna z hodnot: {expected}",
    "greater_than_equal": "má být aspoň {ge}", "greater_than": "má být víc než {gt}",
    "less_than_equal": "má být nejvýš {le}", "less_than": "má být méně než {lt}",
    "too_short": "má mít aspoň {min_length} položek", "too_long": "má mít nejvýš {max_length} položek",
    "date_from_datetime_parsing": "má být datum, např. 2027-01-31", "date_type": "má být datum, např. 2027-01-31",
    "date_parsing": "má být datum, např. 2027-01-31",
}


def _yaml_cesky(e: yaml.YAMLError) -> str:
    m = getattr(e, "problem_mark", None) or getattr(e, "context_mark", None)
    if m is None:
        return str(e)
    co = getattr(e, "problem", None) or ""
    co = {"mapping values are not allowed here": "dvojtečka tady nemá být (text s dvojtečkou dejte do uvozovek), nebo nesedí odsazení",
          "could not find expected ':'": "chybí dvojtečka za klíčem",
          "found character '\\t' that cannot start any token": "odsazuje se mezerami, ne tabulátorem"}.get(co) or (
        co if "klíč" in co else "nesedí odsazení, závorky nebo uvozovky" + (f" ({co})" if co else ""))
    return f"řádek {m.line + 1}: {co}"


def _cesky(err: dict) -> str:
    if err["type"] == "value_error":                 # our own validators already speak Czech
        return err["msg"].removeprefix("Value error, ")
    t = _CESKY.get(err["type"])
    if err["type"] == "string_pattern_mismatch" and str(err["loc"][-1]) == "barva":
        t = "barva se píše jako # a šest znaků, např. #1d4f91"
    try:
        return t.format(**{k: str(v).replace(" or ", " nebo ") for k, v in (err.get("ctx") or {}).items()}) if t else err["msg"]
    except KeyError:
        return err["msg"]


def parse(text: str, path: str = "<text>") -> Config:
    """A configuration from YAML text; raises ConfigError listing every problem."""
    try:
        data = yaml.load(text, Loader=_Loader)   # a SafeLoader (no arbitrary objects)
    except yaml.YAMLError as e:
        raise ConfigError(path, [("", f"neplatný YAML: {_yaml_cesky(e)}")]) from None
    if not isinstance(data, dict):
        raise ConfigError(path, [("", "konfigurace musí být mapa (klíč: hodnota)")])
    # top-level keys starting with x- are the file's own: blocks shared through YAML anchors
    # (&deska … *deska), as in docker-compose; the portal ignores them
    data = {k: v for k, v in data.items() if not str(k).startswith("x-")}
    try:
        return Config.model_validate(_expand(data))
    except ValidationError as e:
        raise ConfigError(path, [(".".join(str(p) for p in err["loc"]), _cesky(err)) for err in e.errors()]) from None


def path() -> Path:
    """The file the configuration is read from."""
    if os.environ.get("PETKA_CONFIG"):
        return Path(os.environ["PETKA_CONFIG"])
    return DEFAULT_PATH


def soubor(cesta: str) -> Path:
    """A file or a folder the configuration names: beside the configuration, or in the repository."""
    own = path().parent / cesta
    return own if own.exists() else ROOT / cesta


def load(p: str | Path | None = None) -> Config:
    p = Path(p) if p else path()
    return parse(_cti(p).decode("utf-8"), str(p))


def _cti(p: Path) -> bytes:
    try:
        return p.read_bytes()
    except (FileNotFoundError, IsADirectoryError):
        raise ConfigError(str(p), [("", "soubor s konfigurací neexistuje. Zkopírujte vzor z config/priklady/ "
                                        f"(cp config/priklady/usti.yaml {p}), nebo nastavte proměnnou PETKA_CONFIG. "
                                        "Postup: docs/NASAZENI.md, krok 4")]) from None


@lru_cache(maxsize=1)
def _nactena() -> tuple[Config, str]:
    p = path()
    data = _cti(p)                    # one read: the fingerprint is of what is parsed
    return parse(data.decode("utf-8"), str(p)), otisk_dat(data)


def get() -> Config:
    """The configuration of this process, read once."""
    return _nactena()[0]


def otisk_dat(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def otisk() -> str:
    """The fingerprint of the file as it is now; "" = there is none."""
    try:
        return otisk_dat(path().read_bytes())
    except FileNotFoundError:
        return ""


def otisk_behu() -> str:
    """The fingerprint of the configuration this process runs."""
    return _nactena()[1]


def schema() -> dict:
    """JSON Schema of the configuration file."""
    s = Config.model_json_schema()
    s["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    s["title"] = "Konfigurace portálu otevřených dat"
    s["patternProperties"] = {"^x-": {"description": "Vlastní blok souboru (sdílený přes YAML kotvy &jmeno / *jmeno); portál ho nečte."}}
    return s


def schema_json() -> str:
    return json.dumps(schema(), ensure_ascii=False, indent=2)


def user_agent() -> str:
    """How every job that downloads something introduces itself: what it is and whose, so that an
    administrator of the source knows where to turn."""
    return f"otevrene-mesto/1 (+{get().portal.url.rstrip('/')})"
