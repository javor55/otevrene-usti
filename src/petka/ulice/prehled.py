"""What the page Můj přehled says about the chosen streets, before anything is sent: what is wrong right now, what is
ahead (the calendar's items that name a street, closures to come) and what is new (petka.ulice.feed)."""

import datetime as dt
import logging
import time

from .. import obvody
from ..kalendar import polozky as kal
from . import feed, queries as q, zminky

log = logging.getLogger(__name__)
DOPREDU = 30            # days ahead
NEJVYS = 12             # items ahead on the page
VIDET = 8               # news shown at once, the older ones fold away
_kalendar: dict[tuple, tuple[float, list]] = {}
PLATI = 300             # seconds a calendar is kept: the page asks for it with every change of the choice


def _polozky(obvod: str, dnes: dt.date) -> list[dict]:
    klic = (obvod, dnes)
    if (hit := _kalendar.get(klic)) and time.monotonic() - hit[0] < PLATI:
        return hit[1]
    try:
        rows, chyba = kal.polozky(obvody.ObvodFilter.only(obvod), dnes, dnes + dt.timedelta(days=DOPREDU))
    except Exception:
        log.exception("můj přehled: kalendář")
        return []
    if not chyba:
        _kalendar.clear()
        _kalendar[klic] = (time.monotonic(), rows)
    return rows


def _uzaviry(streets: list[tuple[str, str]], src: feed.Sources, now: dt.datetime) -> tuple[list, list]:
    """(closures in force, closures to come) in the streets, each once."""
    vse = {c.id: c for name, _ in streets for c in src.closures(name)}
    plati = [c for c in vse.values() if c.ends is None or c.ends > now]
    return [c for c in plati if c.now(now)], [c for c in plati if not c.now(now)]


def _den(d: dt.date, dnes: dt.date) -> str:
    from ..terminy import za
    dny = ("Pondělí", "Úterý", "Středa", "Čtvrtek", "Pátek", "Sobota", "Neděle")
    return f"{dny[d.weekday()]} {d.day}. {d.month}." + (f", {za(d, dnes)}" if 0 <= (d - dnes).days < 7 else "")


def sestav(obvod: str, streets: list[tuple[str, str]], kinds: list[str], src: feed.Sources, now: dt.datetime) -> dict:
    """{vypadky, uzavirky, ceka [(day, items)], ceka_dalsi, nove, starsi, counts, prazdne} for the page."""
    if not streets and "mesto" not in kinds:
        return {"vypadky": [], "uzavirky": [], "ceka": [], "ceka_dalsi": 0, "nove": [], "starsi": [], "counts": {}}
    dnes, slugs = now.date(), {s for _, s in streets}
    vypadky = [v for v in src.cuts() if slugs & {s for _, s in v["ulice"]} and v["stav"] in ("ted", "po")] if "vypadky" in kinds else []
    ted, potom = _uzaviry(streets, src, now) if "uzavirky" in kinds else ([], [])
    chysta = {f"vypadek-{v['id']}" for v in src.cuts() if slugs & {s for _, s in v["ulice"]} and v["stav"] == "chysta"} if "vypadky" in kinds else set()
    jmena = tuple(n for n, _ in streets)
    vse_jmena = zminky.jmena_mesta(_vsechny(obvod))
    ceka = []
    for p in _polozky(obvod, dnes):
        if p["druh"] == "volno":
            continue
        if p["druh"] == "vypadky":                      # they know their streets by themselves
            if p["id"] in chysta:
                ceka.append(p)
            continue
        if p["od"] < dnes and p["druh"] != "stihnout":              # a show that has been on for weeks is not ahead
            continue
        if p["druh"] == "zasedani" and "mesto" in kinds or any(zminky.jmenuje(n, p["nazev"], p["text"], p["kde"], jmena=vse_jmena) for n in jmena):
            ceka.append(p)
    ceka += [kal.polozka(f"uz-{c.id}", "zmeny", c.starts.astimezone(feed.TZ).date(), f"{c.place}: {c.what[:1].lower()}{c.what[1:]}",
                         do=c.ends.astimezone(feed.TZ).date() if c.ends else None, podrobne="uzavírka", url=f"/verejny-prostor/uzavirky#uz-{c.id}",
                         zdroje=[("NDIC", None)]) for c in potom if c.starts and c.starts < now + dt.timedelta(days=DOPREDU)]
    ceka.sort(key=lambda p: (p["od"], p["cas"] is not None, p["cas"] and p["cas"].zfill(5) or ""))
    dny: dict[dt.date, list] = {}
    for p in ceka[:NEJVYS]:
        dny.setdefault(p["od"], []).append(p)
    evs = [e for e in feed.events(streets, src, now, {k for k, _, _ in feed.KINDS}, limit=None) if e.at >= now - dt.timedelta(days=feed.PREVIEW)]
    rows = [{"date": q.dm(e.at.date()), "head": e.head, "sub": e.sub, "status": e.status[0], "cls": e.status[1], "href": e.path}
            for e in evs if feed.GROUP[e.kind] in kinds][:feed.LIMIT]
    return {"vypadky": vypadky, "uzavirky": [{"id": c.id, "place": c.place, "what": c.what, "do": c.ends and c.ends.astimezone(feed.TZ), "closed": c.closed} for c in ted],
            "ceka": [(_den(d, dnes), x) for d, x in dny.items()], "ceka_dalsi": max(0, len(ceka) - NEJVYS), "nove": rows[:VIDET], "starsi": rows[VIDET:],
            "counts": {k: sum(feed.GROUP[e.kind] == k for e in evs) for k, _, _ in feed.KINDS}}


def _vsechny(obvod: str) -> list[str]:
    from . import streets
    return [s.name for s in streets.streets(obvod).values()]
