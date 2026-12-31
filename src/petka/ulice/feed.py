"""What is new in the streets someone follows: one list of events for the page Můj přehled, its RSS, its
notifications (petka.ulice.push) and the morning e-mail (petka.ulice.odbery).

An event is a cut of water, power or heating in the street, a notice of the board that names it, a resolution that
mentions it, a closure on it (NDIC) and a record of a configured source (petka.zdroje) that names it; with the kind
`mesto` also the news of the whole town. Events of the last WINDOW days, newest first; nothing about the reader is stored
(the streets are in the URL). Only what is sent has reminders too: a planned cut the day before (`pripominky`).

`events` takes the sources as functions, so tests pass fakes and need no database.
"""

import datetime as dt
import functools
from dataclasses import dataclass
from typing import Callable
from zoneinfo import ZoneInfo

from .. import config, obvody
from . import queries as q

TZ = ZoneInfo(config.get().portal.casove_pasmo)
WINDOW = 60             # days back the feed reaches
LIMIT = 80              # items in the feed at most
NB = "\xa0"


@dataclass(frozen=True)
class Event:
    key: str            # stable: a reader's guid, a notification's id
    kind: str           # vypadek | pripominka | deska | usneseni | uzavirka | zaznam | mesto
    at: dt.datetime     # when it happened
    street: str
    title: str
    text: str
    path: str           # where on the portal (or an absolute link)
    head: str = ""      # a row of the page's preview: its bold line,
    sub: str = ""       # its grey line,
    status: tuple = ("", "")   # and its status word with its class (st-no: going on, ul-done: past)
    brief: str = ""     # a notification's body when `text` may not be shortened (NDIC's, petka.uzavirky)
    also: tuple = ()    # other keys of the same thing (a cut posted on two boards): who had one has had it
    now: bool = False   # cannot wait for the morning round
    source: str = ""    # who says so, where `head` doesn't


@dataclass
class Sources:
    notices: Callable[[str, dt.date], list[dict]]   # notices naming a street, posted since
    resolutions: Callable[[str], list[dict]]        # resolutions mentioning a street
    closures: Callable[[str], list] = lambda name: []   # closures naming the street (petka.uzavirky.queries.Closure)
    records: Callable[[str, dt.date], list[dict]] = lambda name, since: []   # records naming it (petka.zdroje.queries.o_ulici)
    cuts: Callable[[], list[dict]] = lambda: []     # what is or will be off in the whole unit (petka.vypadky.polozky)
    town: Callable[[], list[dict]] = lambda: []     # the news of the whole unit (petka.zdroje.web.novinky)


def sources(obvod: str) -> Sources:
    """The sources from the database: the obvod's notices, resolutions, closures and the
    records of the configured sources."""
    from ..uzavirky import queries as uq
    now = dt.datetime.now(TZ)
    try:
        cls = uq.closures(uq.seen_since(obvody.ObvodFilter.only(obvod), now - dt.timedelta(days=WINDOW)), now)
    except Exception:       # a database without the closures' tables (a test, a new town)
        cls = []
    from .streets import streets
    names = [s.name for s in streets(obvod).values()]
    # one Sources lasts one page or one round of messages: each street is looked up in it once, however many follow it
    jednou = functools.cache
    return Sources(notices=jednou(lambda name, since: q.street_notices(name, since, names)), resolutions=jednou(lambda name: q.resolutions(name, names)[0]),
                   closures=jednou(lambda name: [c for c in cls if uq.names(c, name)]),
                   records=jednou(lambda name, since: _records(name, since, names)), cuts=jednou(lambda: _cuts(obvod)), town=jednou(lambda: _town(obvod)))


def _cuts(obvod: str) -> list[dict]:
    from ..vypadky.polozky import bezpecne
    return bezpecne(obvody.ObvodFilter.only(obvod), obvod)


def _town(obvod: str) -> list[dict]:
    from ..zdroje.web import novinky
    try:
        return novinky(obvody.ObvodFilter.only(obvod))
    except Exception:       # no table yet
        return []


def _records(name: str, since: dt.date, names=()) -> list[dict]:
    from ..zdroje import queries as zq
    if not any(z.zapnuto for z in config.get().zdroje):
        return []
    try:
        return zq.o_ulici(name, since, names=names)
    except Exception:       # no table yet
        return []


def _local(d: dt.datetime | dt.date, hour: int = 8) -> dt.datetime:
    if isinstance(d, dt.datetime):
        return d if d.tzinfo else d.replace(tzinfo=TZ)
    return dt.datetime.combine(d, dt.time(hour), TZ)


def cut_events(name: str, slug: str, cuts: list[dict], now: dt.datetime) -> list[Event]:
    """The cuts in one street: when it was posted, and on the day before a reminder of a planned one."""
    from ..vypadky.nastaveni import SLUZBY
    from ..vypadky.polozky import kdy
    out, dnes = [], now.astimezone(TZ).date()
    for v in cuts:
        if slug not in {s for _, s in v["ulice"]} or v["stav"] == "po":
            continue
        bezi, sluzba = v["stav"] == "ted", SLUZBY[v["sluzba"]]
        co, termin, ids = sluzba[1 if bezi else 2], kdy(v, dnes), v["ids"] or (v["id"],)
        path = f"/verejny-prostor/vypadky#v-{v['id']}"
        text = " ".join(x for x in (f"{sluzba[0]}, {v['typ']}: {termin}.", v["domy"] and f"{v['domy'].rstrip('.')}.") if x)
        spolecne = {"street": name, "text": text, "path": path, "head": sluzba[0], "source": ", ".join(n for n, _ in v["zdroje"][:2])}
        z_desky = tuple(f"deska-{u.rsplit('/', 1)[1]}" for _, u in v["zdroje"] if u.startswith("/radnice/uredni-deska/"))
        out.append(Event(f"vypadek-{ids[0]}", "vypadek", min(v["vyhlaseno"] or v["od"], now), title=f"{name}: {co[:1].lower()}{co[1:]} {termin}",
                         sub=f"{name}, {co[:1].lower()}{co[1:]} {termin}", status=("teď", "st-no") if bezi else ("", ""),
                         also=(*(f"vypadek-{i}" for i in ids[1:]), *z_desky), now=bezi or v["od"] - now < dt.timedelta(days=1), **spolecne))
        if not bezi and (za := (v["od"].date() - dnes).days) in (0, 1):
            den = "Zítra" if za else "Dnes"
            hodiny = termin.removeprefix("dnes ").removeprefix(f"{v['od'].day}. {v['od'].month}. ") if not v["cele_dny"] else ""
            out.append(Event(f"pripominka-{ids[0]}", "pripominka", min(dt.datetime.combine(v["od"].date() - dt.timedelta(days=1), dt.time(7), TZ), now),
                             title=f"{name}: {den.lower()} {co[:1].lower()}{co[1:]}{' ' + hodiny if hodiny else ''}", sub=f"{name}, {co[:1].lower()}{co[1:]} {termin}",
                             also=tuple(f"pripominka-{i}" for i in ids[1:]), **spolecne))
    return out


def town_events(rows: list[dict]) -> list[Event]:
    """The news of the whole town; a delivery to one addressee is nobody else's news."""
    from ..uredni_deska.source import BY_ID
    out = []
    for r in rows:
        if r["druh"] == "oznameni" and r["titulek"].startswith("Doručení písemnosti"):
            continue
        titulek, deska = r["titulek"] or "Bez názvu", r["zdroj"] in BY_ID and str(r.get("url") or "").startswith("/radnice/")
        out.append(Event(f"deska-{r['klic']}" if deska else f"zaznam-{r['zdroj']}-{r['klic']}", "mesto", _local(r["zverejneno"]), "", titulek,
                         (r.get("text") or "").strip()[:500], r.get("url") or r.get("sekce_url") or "/novinky", "Úřední deska" if deska else r["zdroj_nazev"], titulek))
    return out


def street_events(name: str, slug: str, src: Sources, now: dt.datetime) -> list[Event]:
    since = now - dt.timedelta(days=WINDOW)
    out: list[Event] = cut_events(name, slug, src.cuts(), now)
    for n in src.notices(name, since.date()):
        out.append(Event(f"deska-{n['id']}", "deska", _local(n["published"]), name,
                         f"{name}: na úřední desce – {n.get('card') or n['title']}",
                         f"Oznámení, které jmenuje ulici {name}." + (f" Úředně: {n['title']}" if n.get("card") else ""),
                         f"/radnice/uredni-deska/{n['id']}", "Úřední deska", f"{name}, {n.get('card') or n['title']}"))
    for r in src.resolutions(name):
        at = _local(r["date"])
        if at >= since:
            body = q._body_word(r)
            out.append(Event(f"usneseni-{r['uid']}", "usneseni", at, name,
                             f"{name}: {body} – {r['title'] or r.get('agenda_title') or 'usnesení ' + r['number']}",
                             f"Usnesení {r['number']} ze dne {q.dmy(r['date'])} zmiňuje ulici {name}.",
                             f"/radnice/usneseni/{r['uid']}", f"Usnesení {r['number']}",
                             f"{name}, {r['title'] or r.get('agenda_title') or body}"))
    for c in src.closures(name):
        at = c.seen or c.starts
        if at and at >= since:
            ends = f" do {q.dm(c.ends.astimezone(TZ).date())}" if c.ends else ""
            out.append(Event(f"uzavirka-{c.id}", "uzavirka", at.astimezone(TZ), name,
                             f"{name}: {c.what.lower() if c.what[:1].isupper() else c.what}{ends}",
                             f"{c.what}{ends}. {c.text} ({ATTRIBUTION})", f"/verejny-prostor/uzavirky#uz-{c.id}",
                             "Uzavírka", f"{name}, {c.what}", (f"do {q.dm(c.ends.astimezone(TZ).date())}" if c.ends else "",
                                                              "st-no" if c.closed and c.now(now) else ""),
                             brief=f"{c.what}{ends}. Podrobnosti na portálu {config.get().portal.nazev}."))
    for r in src.records(name, since.date()):
        when = r.get("zverejneno") or r.get("prvni")
        if not when:
            continue
        at = _local(when)
        title = r.get("titulek") or "Bez názvu"
        out.append(Event(f"zaznam-{r['zdroj']}-{r['klic']}", "zaznam", at, name, f"{name}: {title}",
                         ((r.get("text") or "").strip()[:500] or f"Záznam ze zdroje {r.get('zdroj_nazev') or r['zdroj']}, který jmenuje ulici {name}."),
                         r.get("url") or "/novinky", r.get("zdroj_nazev") or r["zdroj"], f"{name}, {title}"))
    return out


KINDS = (("vypadky", "Výpadky a odstávky", "Kdy v ulici nepoteče voda nebo nepůjde proud a teplo, a co nejde právě teď."),
         ("deska", "Úřední deska", "Oficiální zprávy z úřadu: uzavírky, stavby, prodeje pozemků "
             "a další oznámení, která se týkají vybraných ulic."),
         ("uzavirky", "Uzavírky", "Kdy a kde se v ulici nedá projet: uzavírky a omezení dopravy z Národního "
             "dopravního informačního centra ŘSD."),
         ("usneseni", "Usnesení", "Co o ulici rozhodla rada nebo zastupitelstvo, třeba oprava chodníku nebo nová zakázka."),
         ("zaznamy", "Zveřejněné záznamy", "Co město zveřejnilo v dalších zdrojích, které portál sleduje "
             "(zprávy, akce, zakázky…), pokud ulici jmenují."),
         ("mesto", "Novinky z celého města", "Všechno nové na úřední desce a ve zprávách města, i když se netýká vašich ulic. Bývá toho několik denně."))
OPT_IN = {"mesto"}      # kinds not chosen unless asked for
PREVIEW = 60            # days the page's preview shows, and its counts by kind cover
GROUP = {"vypadek": "vypadky", "pripominka": "vypadky", "mesto": "mesto", "deska": "deska", "uzavirka": "uzavirky", "usneseni": "usneseni", "zaznam": "zaznamy"}
ATTRIBUTION = "Zdrojem digitalizovaných informací o silničním provozu je NDIC."


def events(streets: list[tuple[str, str]], src: Sources, now: dt.datetime, kinds: set[str] | None = None,
           pripominky: bool = False, limit: int | None = LIMIT) -> list[Event]:
    """The events of the streets ((name, slug) pairs) of the chosen kinds (KINDS keys; None: every one but the opt-in
    ones), newest first, at most `limit`. A cut stands for the notice that announced it."""
    kinds = {k for k, _, _ in KINDS} - OPT_IN if kinds is None else kinds
    seen, out = set(), []
    for skupina in [*(street_events(n, s, src, now) for n, s in streets), town_events(src.town()) if "mesto" in kinds else []]:
        for e in sorted(skupina, key=lambda e: e.kind != "vypadek"):
            if GROUP[e.kind] not in kinds or e.kind == "pripominka" and not pripominky or seen & {e.key, *e.also}:
                continue
            seen |= {e.key, *e.also}
            out.append(e)
    return sorted(out, key=lambda e: (e.at, e.key), reverse=True)[:limit]


def klice(evs: list[Event]) -> list[str]:
    """Every key the events go by: what is kept as sent."""
    return list(dict.fromkeys(k for e in evs for k in (e.key, *e.also)))


def k_odeslani(new: list[Event]) -> list[Event]:
    """New events as they are told: a reminder says all its announcement would."""
    pripomenute = {e.key.partition("-")[2] for e in new if e.kind == "pripominka"}
    return [e for e in new if not (e.kind == "vypadek" and e.key.partition("-")[2] in pripomenute)]


def rss(evs: list[Event], names: list[str], base: str, self_url: str) -> str:
    """RSS 2.0 of the events."""
    from email.utils import format_datetime
    from xml.sax.saxutils import escape
    title = config.get().portal.nazev + " – " + ("celé město" if not names else names[0] if len(names) == 1 else ", ".join(names[:3]) + ("…" if len(names) > 3 else ""))
    items = []
    for e in evs:
        link = e.path if e.path.startswith("http") else base + e.path
        items.append(f"""<item><title>{escape(e.title)}</title><link>{escape(link)}</link><guid isPermaLink="false">{escape(base + "/feed/" + e.key)}</guid>
<description>{escape(e.text)}</description><category>{escape(e.kind)}</category><pubDate>{format_datetime(e.at)}</pubDate></item>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>{escape(title)}</title><link>{base}/verejny-prostor/ulice</link>
<atom:link href="{escape(self_url)}" rel="self" type="application/rss+xml"/>
<description>{escape("Co je nového ve vybraných ulicích: výpadky, úřední deska, uzavírky, usnesení a zveřejněné záznamy.")}</description>
<language>cs</language>
{chr(10).join(items)}
</channel></rss>"""
