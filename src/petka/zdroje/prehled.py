"""/zdroje: exactly where the portal's data come from, on one page (linked from the footer).

Everything follows the configuration and the sections that run, so a source added in /admin is
listed by itself. A row says the page for people, the address the portal really reads, how often,
when it last succeeded and how much it has. Headers and parameters of a source are never shown, nor
an address with a value from the environment in it (keys).
"""

import datetime as dt
import json
import logging
from dataclasses import dataclass, field

from .. import config, db
from ..beh import cron
from ..spolecne import cas

log = logging.getLogger(__name__)


@dataclass
class Radek:
    nazev: str
    stranka: str | None                          # the source's page for people
    adresy: list[str] = field(default_factory=list)   # what the portal reads, when it isn't `stranka`
    kde: tuple[str, str] | None = None           # (label, path) of the page here that shows it
    casto: str = ""
    naposledy: dt.datetime | None = None         # the last download that succeeded
    pozde: bool = False                          # it should have succeeded again by now
    pocet: str = ""
    archiv: bool = False                         # `adresy` are read besides `stranka`, not instead of it
    licence: str = ""


def verejna(url: str) -> str | None:
    """The address as it may be shown: None with a secret of the configuration (${NAME}) or a sign-in in it."""
    text = json.dumps(url, ensure_ascii=False)
    host = url.split("://", 1)[-1].split("/", 1)[0]
    return None if config.bez_hodnot(text) != text or "@" in host else url


def stranka(z) -> str | None:
    """Where a source's name leads: its page for people, else what the portal reads (if it may be shown)."""
    return next((u for u in (z.stranka, z.stahovani.url) if u and verejna(u)), None)


def jak_casto(rozvrh: str | None) -> str:
    """A cron expression in words, roughly: „každou hodinu“, „3× denně“."""
    if not rozvrh:
        return ""
    c = cron.parse(rozvrh)
    if len(c.months) < 12:
        return "několikrát do roka" if len(c.months) > 1 else "jednou ročně"
    if not c.any_day:
        return "jednou měsíčně" if len(c.days) == 1 and c.any_weekday else "několikrát měsíčně"
    if not c.any_weekday and len(c.weekdays) < 7:
        return "jednou týdně" if len(c.weekdays) == 1 else f"{len(c.weekdays)}× týdně"
    n, h = len(c.hours) * len(c.minutes), sorted(c.hours)
    if len(h) > 8 and h == list(range(h[0], h[-1] + 1)):
        kdy = "každou hodinu" if len(c.minutes) == 1 else f"každých {60 // len(c.minutes)} minut"
        return kdy if len(h) == 24 else f"{kdy} od {h[0]} do {h[-1]} h"
    return "jednou denně" if n == 1 else f"{n}× denně"


def _cislo(n: int, one: str, few: str, many: str) -> str:
    return f"{n:,}".replace(",", "\u00a0") + "\u00a0" + (one if n == 1 else few if 2 <= n <= 4 else many)


def _stav(cfg) -> dict:
    """What the database knows; {} without it, the page then says only where the data come from."""
    try:
        with db.pool().connection() as conn:
            q = lambda sql: conn.execute(sql).fetchall()                              # noqa: E731
            return {
                "zdroje": {r["zdroj"]: r["t"] for r in q("SELECT zdroj, max(konec) AS t FROM zdroje_behy WHERE ok GROUP BY zdroj")},
                "zaznamy": {r["zdroj"]: r["n"] for r in q("SELECT zdroj, count(*) AS n FROM zaznamy WHERE stav = 'aktivni' GROUP BY zdroj")},
                "desky": {r["id"]: r["t"] for r in q("SELECT id, checked_at AS t FROM notice_boards")},
                "oznameni": {r["board"]: r["n"] for r in q("SELECT board, count(*) AS n FROM notices WHERE removed_at IS NULL GROUP BY board")},
                "jednani": {r["organ"]: r for r in q("SELECT organ, count(*) AS n, max(date) AS d FROM meetings GROUP BY organ")},
                "ulohy": {r["uloha"]: r["t"] for r in q("SELECT uloha, max(konec) AS t FROM beh WHERE ok GROUP BY uloha")},
            }
    except Exception:
        log.exception("stav zdrojů nejde zjistit")
        return {}


def skupiny(cfg=None, now: dt.datetime | None = None) -> list[dict]:
    """[{id, nazev, popis, radky}] of the sources the portal runs."""
    from ..beh import ulohy
    from ..nav import PATHS
    from ..sections import BY_SLUG, OWN, enabled
    from ..uredni_deska.source import BOARDS
    cfg, now = cfg or config.get(), now or cas.ted()
    s = _stav(cfg)
    have = ulohy._provided()
    tasks = {u.name: u for u in ulohy.sestavit(cfg, have)}

    def cas_a_rozvrh(r: Radek, uloha: str, kdy: dt.datetime | None) -> Radek:
        u = tasks.get(uloha)
        r.casto, r.naposledy = jak_casto(u.rozvrh if u else None), kdy
        r.pozde = bool(s and u and kdy and now - kdy > u.mezera)
        return r

    def adresy(hlavni: str | None, urls: list[str]) -> list[str]:
        return [u for u in dict.fromkeys(urls) if verejna(u) and u != hlavni]

    out = []
    desky = {b.id for b in BOARDS} if enabled("uredni-deska") else set()
    ukazuje = {}
    for sec in OWN:
        if sec.slug in BY_SLUG:
            for z in (cfg.sekce[sec.slug].zdroje or [z.id for z in cfg.zdroje]):
                ukazuje.setdefault(z, (sec.title, PATHS.get(sec.slug, "/novinky")))
    rows = [cas_a_rozvrh(Radek(z.nazev, stranka(z), adresy(stranka(z), [z.stahovani.url]),
                               ukazuje.get(z.id, ("Kalendář", "/kalendar") if z.druh in ("akce", "jednani", "svoz") else ("Novinky", "/novinky")), licence=z.licence or "",
                               pocet=_cislo(n, "záznam", "záznamy", "záznamů") if (n := s.get("zaznamy", {}).get(z.id)) else ""),
                         f"zdroj-{z.id}", s.get("zdroje", {}).get(z.id))
            for z in cfg.zdroje if z.zapnuto and z.id not in desky]
    if rows and enabled("zdroje"):
        out.append({"id": "zpravy", "nazev": "Zprávy, zakázky a další data města", "popis": "Přebíráme je beze změny a u každého záznamu je odkaz na originál.", "radky": rows})

    if desky:
        deska = ("Úřední deska", PATHS["uredni-deska"])
        out.append({"id": "uredni-desky", "nazev": "Úřední desky", "popis": "Oznámení s odkazem na originál. Srozumitelné karty, kde jsou, napsal jazykový model z vyvěšených dokumentů.",
                    "radky": [cas_a_rozvrh(Radek(b.name, stranka(b.zdroj), adresy(stranka(b.zdroj), [b.zdroj.stahovani.url]), deska,
                                                 licence=b.zdroj.licence or "",
                                                 pocet=_cislo(n, "vyvěšené oznámení", "vyvěšená oznámení", "vyvěšených oznámení")
                                                 if (n := s.get("oznameni", {}).get(b.id)) else ""),
                                           "deska", s.get("desky", {}).get(b.id)) for b in BOARDS]})

    if enabled("usneseni"):
        from ..usneseni import store
        usn, stazeno, rows = ("Usnesení", PATHS["usneseni"]), store.stazeno(), []
        for o in cfg.organy:
            if o.zapisy:
                j = s.get("jednani", {}).get(o.id)
                rows.append(cas_a_rozvrh(Radek(
                    o.nazev, o.zapisy.stranky[0], adresy(None, o.zapisy.stranky[1:]), usn, archiv=True,
                    pocet=f"{_cislo(j['n'], 'jednání', 'jednání', 'jednání')}, poslední {j['d'].day}. {j['d'].month}. {j['d'].year}" if j else ""),
                    "update", stazeno.get(o.id)))
        if rows:
            out.append({"id": "usneseni", "nazev": "Usnesení rady a zastupitelstva", "popis": "Ze zveřejněných zápisů. Krátké názvy a shrnutí, kde jsou, napsal jazykový model, "
                        "úplné znění a odkaz na dokument jsou u každého z nich.", "radky": rows})

    if enabled("zastupitele"):
        zast, hlas, rows = ("Zastupitelé", PATHS["zastupitele"]), ("Hlasování", PATHS["zastupitele"] + "/hlasovani"), []
        for o in cfg.organy:
            if c := o.clenove:
                rows += [(f"{o.nazev}: složení", c.stranka, [c.vybory.stranka] if c.vybory else [], zast)]
                rows += [(f"{o.nazev}: hlasování podle jmen", d.stranky[0], d.stranky[1:], hlas) for d in (c.hlasovani,) if d]
                rows += [(f"{o.nazev}: účast na jednáních", c.ucast, [], ("Účast na jednáních", PATHS["zastupitele"] + "/ucast"))] if c.ucast else []
                rows += [(f"{o.nazev}: videozáznamy", d.stranky[0], d.stranky[1:], hlas) for d in (c.videa,) if d]
        if rows:
            out.append({"id": "zastupitele", "nazev": "Zastupitelé a hlasování", "popis": "Kdo v orgánech je, jak kdo hlasoval a na kolika jednáních byl, "
                        "z dokumentů města. Čte je program, ne jazykový model.",
                        "radky": [cas_a_rozvrh(Radek(n, url, adresy(url, dalsi), kde, archiv=True), "zastupitele", s.get("ulohy", {}).get("zastupitele"))
                                  for n, url, dalsi, kde in rows]})

    if enabled("okoli"):
        from ..okoli import queries as okoli
        rows = [cas_a_rozvrh(Radek(n, url, [], ("Služby u vás", PATHS["ulice"] if "ulice" in PATHS else "/verejny-prostor/ulice")), "okoli",
                             s.get("ulohy", {}).get("okoli")) for n, url in okoli.zdroje()]
        if rows:
            out.append({"id": "okoli", "nazev": "Služby u vás", "popis": "Ke kterým školám patří která adresa. Nejbližší místa jsou z OpenStreetMap a ze zdrojů výše.",
                        "radky": rows})

    from ..uzavirky.source import settings as ndic
    rows = [cas_a_rozvrh(Radek(label, url, [], (sec.nav, PATHS[slug]) if slug in PATHS else None), uloha, s.get("ulohy", {}).get(uloha))
            for slug, uloha in (("rozpocet", "rozpocet"), ("uzavirky", "doprava"), ("mista", "mista"), ("ulice", "ulice"))
            if (sec := BY_SLUG.get(slug)) and sec.status == "live" and (slug != "uzavirky" or ndic())
            for label, url in sec.sources]
    if rows:
        out.append({"id": "statni-data", "nazev": "Státní a otevřená data", "popis": "", "radky": rows})
    return out
