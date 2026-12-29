"""What is new in the streets someone follows: one list of events for the RSS feed of chosen
streets and its push notifications.

An event is a notice of the board that names the street, a resolution that mentions it, a closure
on it (NDIC) and a record of a configured source (petka.zdroje) that names it. Events of the last
WINDOW days, newest first; nothing about the reader is stored (the streets are in the URL).

`events` takes the sources as functions, so tests pass fakes and need no database.
"""

import datetime as dt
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
    kind: str           # deska | usneseni | uzavirka | zaznam
    at: dt.datetime     # when it happened
    street: str
    title: str
    text: str
    path: str           # where on the portal (or an absolute link)
    head: str = ""      # a row of the page's preview: its bold line,
    sub: str = ""       # its grey line,
    status: tuple = ("", "")   # and its status word with its class (st-no: going on, ul-done: past)
    brief: str = ""     # a notification's body when `text` may not be shortened (NDIC's, petka.uzavirky)


@dataclass
class Sources:
    notices: Callable[[str, dt.date], list[dict]]   # notices naming a street, posted since
    resolutions: Callable[[str], list[dict]]        # resolutions mentioning a street
    closures: Callable[[str], list] = lambda name: []   # closures naming the street (petka.uzavirky.queries.Closure)
    records: Callable[[str, dt.date], list[dict]] = lambda name, since: []   # records naming it (petka.zdroje.queries.o_ulici)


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
    return Sources(notices=lambda name, since: q.street_notices(name, since, names), resolutions=lambda name: q.resolutions(name, names)[0],
                   closures=lambda name: [c for c in cls if uq.names(c, name)],
                   records=lambda name, since: _records(name, since, names))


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


def street_events(name: str, slug: str, src: Sources, now: dt.datetime) -> list[Event]:
    since = now - dt.timedelta(days=WINDOW)
    out: list[Event] = []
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


KINDS = (("deska", "Úřední deska", "Oficiální zprávy z úřadu: uzavírky, stavby, prodeje pozemků "
             "a další oznámení, která se týkají vybraných ulic."),
         ("uzavirky", "Uzavírky", "Kdy a kde se v ulici nedá projet: uzavírky a omezení dopravy z Národního "
             "dopravního informačního centra ŘSD."),
         ("usneseni", "Usnesení", "Co o ulici rozhodla rada nebo zastupitelstvo, třeba oprava chodníku nebo nová zakázka."),
         ("zaznamy", "Zveřejněné záznamy", "Co město zveřejnilo v dalších zdrojích, které portál sleduje "
             "(zprávy, akce, zakázky…), pokud ulici jmenují."))
OPT_IN: set[str] = set()   # kinds not chosen unless asked for
PREVIEW = 60            # days the page's preview shows, and its counts by kind cover
GROUP = {"deska": "deska", "uzavirka": "uzavirky", "usneseni": "usneseni", "zaznam": "zaznamy"}
ATTRIBUTION = "Zdrojem digitalizovaných informací o silničním provozu je NDIC."


def events(streets: list[tuple[str, str]], src: Sources, now: dt.datetime, kinds: set[str] | None = None) -> list[Event]:
    """The events of the streets ((name, slug) pairs) of the chosen kinds (KINDS keys; None: every
    one), newest first, at most LIMIT."""
    seen, out = set(), []
    for name, slug in streets:
        for e in street_events(name, slug, src, now):
            if kinds is not None and GROUP[e.kind] not in kinds:
                continue
            if e.key not in seen:
                seen.add(e.key)
                out.append(e)
    return sorted(out, key=lambda e: (e.at, e.key), reverse=True)[:LIMIT]


def rss(evs: list[Event], names: list[str], base: str, self_url: str) -> str:
    """RSS 2.0 of the events."""
    from email.utils import format_datetime
    from xml.sax.saxutils import escape
    title = config.get().portal.nazev + " – " + (names[0] if len(names) == 1 else ", ".join(names[:3]) + ("…" if len(names) > 3 else ""))
    items = []
    for e in evs:
        link = e.path if e.path.startswith("http") else base + e.path
        items.append(f"""<item><title>{escape(e.title)}</title><link>{escape(link)}</link><guid isPermaLink="false">{escape(base + "/feed/" + e.key)}</guid>
<description>{escape(e.text)}</description><category>{escape(e.kind)}</category><pubDate>{format_datetime(e.at)}</pubDate></item>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>{escape(title)}</title><link>{base}/verejny-prostor/ulice</link>
<atom:link href="{escape(self_url)}" rel="self" type="application/rss+xml"/>
<description>{escape("Co je nového ve vybraných ulicích: úřední deska, uzavírky, usnesení a zveřejněné záznamy.")}</description>
<language>cs</language>
{chr(10).join(items)}
</channel></rss>"""
