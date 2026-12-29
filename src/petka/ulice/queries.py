"""What the front page and a street page put together from the other sections: usnesení
(full-text search, petka.usneseni.search), the úřední deska (petka.uredni_deska), closures
(petka.uzavirky) and the records of the configured sources (petka.zdroje).

Reading is here; shaping (the rows of a street's „Aktuálně“, its chart of resolutions, the
front page's map) is pure and testable without a database."""

import datetime as dt
from collections.abc import Iterable

from .. import db
from ..usneseni import search as us
from . import zminky


# --- shaping ----------------------------------------------------------------------------------

def thousands(n: int) -> str:
    """'1 026' (a non-breaking space between thousands)."""
    return f"{n:,}".replace(",", "\u00a0")


def since_word(d: dt.datetime | dt.date | None) -> str:
    """'od listopadu 2024'."""
    from ..spolecne.slova import MONTH_GEN
    return f"od {MONTH_GEN[d.month - 1]} {d.year}" if d else ""


ROWS = 12               # rows of „Aktuálně“ at most before „Starší události“
CURRENT = 30            # „Aktuálně“: the last 30 days, and what is still to come
KIND_ORDER = {"uz": 0, "deska": 1, "res": 2, "zdroj": 3, "akce": 4}     # on one day, traffic first


def _label(d: dt.date, today: dt.date) -> dict:
    return {"label": dm(d), "year": d.year if d.year != today.year else None}


def _body_word(r: dict) -> str:
    """Whose resolution it is: the first word of the organ's name in lower case ('zastupitelstvo', 'rada'), the
    short name of another unit's organ („RMO Neštěmice“)."""
    from ..usneseni import organy
    body = r.get("organ") or r["body"]
    o = organy.get(body)
    return o.zkratka if o and o.zkratka else organy.nazev(body).split()[0].lower()


RES_WORD = {"prijato": ("přijato", "st st-ok"), "castecne": ("částečně", "st st-part")}


def resolution_row(r: dict, today: dt.date) -> dict:
    status = ("zrušeno", "st") if r.get("revoked_by") else RES_WORD.get(r.get("status"), ("přijato", "st st-ok"))
    body = _body_word(r)
    return {"key": f"z{r['uid']}", "kind": "res", "date": r["date"], **_label(r["date"], today),
            "title": r["title"] or r["agenda_title"] or f"Usnesení {r['number']}",
            "sub": f"{body}, usnesení {r['number'].replace(' ', NB)}", "status": status,
            "href": f"/radnice/usneseni/{r['uid']}"}


def notice_row(m: dict, today: dt.date) -> dict:
    """A notice of the úřední deska that names the street (a mark of board_marks)."""
    d = m.get("date") or today
    return {"key": f"d{m['id']}", "kind": "deska", "date": d, **_label(d, today), "title": m["what"],
            "sub": "úřední deska" + (f", {m['when']}" if m["when"] and m["traffic"] else ""),
            "status": (m["box"], "st") if m["traffic"] else ("visí", "st"),
            "href": f"/radnice/uredni-deska/{m['nid']}" if m["nid"] else None, "mark": m["id"]}


def closure_row(m: dict, today: dt.date) -> dict:
    """A closure from NDIC that names the street (a mark of web._closures): going on now (`open`,
    so it stays among the current rows however long ago it started) or starting within a week."""
    d = m.get("date") or today
    soon = bool(m["order"][0])
    return {"key": f"d{m['id']}", "kind": "uz", "date": d, **_label(d, today),
            "title": ("Uzavírka" if m.get("closed") else "Dopravní omezení") + f": {m['what']}",
            "sub": m["street"] + (f", {m['when']}" if m["when"] else ""),
            "status": (m["box"] or ("brzy" if soon else "platí"), "st" if soon else "st st-no"),
            "href": m.get("href"), "open": not soon, "mark": m["id"]}


def record_row(r: dict, today: dt.date) -> dict:
    """A record of a configured source that names the street (petka.zdroje.queries.o_ulici)."""
    when = r.get("zverejneno") or r.get("prvni")
    d = when.date() if isinstance(when, dt.datetime) else (when or today)
    return {"key": f"s{r['zdroj']}:{r['klic']}", "kind": "zdroj", "date": d, **_label(d, today),
            "title": r.get("titulek") or "Bez názvu", "sub": r.get("zdroj_nazev") or r["zdroj"],
            "status": ("zveřejněno", "st"), "href": r.get("url"), "ext": bool(r.get("url"))}


def event_row(a: dict, today: dt.date) -> dict:
    """An event in the street (petka.akce.v_ulici), on its day."""
    d = a["od"].date()
    return {"key": f"a{a['id']}", "kind": "akce", "date": d, **_label(d, today), "title": a["nazev"],
            "sub": ", ".join(x for x in (a["cas"], a["misto"]) if x) or "akce", "status": ("akce", "st"), "href": f"/akce/{a['id']}"}


VIEWS = (("", "Aktuální", "Co se chystá a co se stalo za posledních 30 dnů"),
         ("vse", "Celá historie", "Všechno, co o ulici víme: usnesení, úřední deska, uzavírky a zveřejněné záznamy"))   # ?radky=


def count(rows: list[dict]) -> int:
    return len(rows)


def view(rows: list[dict], key: str, today: dt.date) -> list[dict]:
    """The rows of „Aktuálně“ for one view: what is current (at most ROWS), or everything."""
    if key == "vse":
        return rows
    return current(rows, today)[:ROWS]


def current(rows: list[dict], today: dt.date) -> list[dict]:
    """What „Aktuálně“ shows by default, in the list and on the map alike: what is still to come,
    the last CURRENT days and what still holds (a closure going on); the rest is a click away."""
    since = today - dt.timedelta(days=CURRENT)
    return [r for r in rows if r["date"] >= since or r.get("open")]


def rows(*groups: list[dict]) -> list[dict]:
    """Every row newest first (what is still to come on top); on one day by KIND_ORDER."""
    every = [r for g in groups for r in g]
    return sorted(every, key=lambda r: (r["date"], -KIND_ORDER[r["kind"]]), reverse=True)


def short_title(t: str, n: int = 70) -> str:
    """A resolution's title to follow 'Naposledy 3. 6., ': lower case (unless it starts with an
    abbreviation), cut at a word to about n characters."""
    t = " ".join(t.split())
    if len(t) > 1 and t[1].islower():
        t = t[:1].lower() + t[1:]
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0].rstrip(",;:–-") + "…"
    return t


FIRST_YEAR = 2018       # the chart's first year at most (it starts with the first resolution found)


def nice_step(top: int) -> int:
    """A round step of the chart's ticks: at most four of them up to `top`."""
    for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if top / s <= 4:
            return s
    return 10000


def resolution_years(res: list[dict], today: dt.date) -> dict | None:
    """The resolutions by year for the column chart (_portal.html column_chart; every column all dark)."""
    if not res:
        return None
    years = list(range(min(FIRST_YEAR, min(r["date"].year for r in res)), today.year + 1))
    n = {y: sum(r["date"].year == y for r in res) for y in years}
    step = nice_step(max(n.values()))
    top = step * max(1, -(-max(n.values()) // step))
    busiest = sorted((y for y in years if n[y]), key=lambda y: (-n[y], -y))[:2]
    return {"cols": [{"n": n[y], "done": n[y], "h": n[y] / top, "dh": n[y] / top, "now": False,
                      "tip": f"{y}: {n[y]} usnesení", "abbr": str(y), "year_m": None} for y in years],
            "ticks": [{"v": v, "f": v / top} for v in range(0, top + 1, step)],
            "busiest": [f"v roce {y} ({n[y]})" for y in busiest],
            "label": "Usnesení podle let: " + ", ".join(f"{y} {n[y]}" for y in years)}


# --- reading ----------------------------------------------------------------------------------

def resolutions(name: str, names: Iterable[str] = ()) -> tuple[list[dict], int]:
    """Resolutions that name the street, newest first, and how many there are. The database only narrows them down
    by the beginnings of the words; whether the text means the street is petka.ulice.zminky."""
    dotaz, zacatek = zminky.predvyber(name)
    if not dotaz:
        return [], 0
    jmena = zminky.jmena_mesta(names)
    with db.pool().connection() as conn:
        rows = conn.execute("""SELECT r.uid, r.title, r.agenda_title, r.text FROM resolutions r WHERE r.status <> 'neprijato'
                               AND r.tsv @@ to_tsquery('simple', %s) AND position(%s IN concat_ws(' ', r.title, r.agenda_title, r.text)) > 0""",
                            (dotaz, zacatek)).fetchall()
        uids = [r["uid"] for r in rows if zminky.jmenuje(name, r["title"], r["agenda_title"], r["text"], jmena=jmena)]
        return conn.execute(f"SELECT {us.COLUMNS} FROM resolutions r WHERE r.uid = ANY(%s) ORDER BY r.date DESC, r.seq DESC", (uids,)).fetchall(), len(uids)


def street_notices(name: str, since: dt.date, names: Iterable[str] = ()) -> list[dict]:
    """Notices of the obvod posted since a day that name the street (every word), with our
    plain-language headline where there is one (a digest's, its group's, or what a traffic order
    does: „Zábrany na chodníku“)."""
    tq = zminky.predvyber(name)[0]
    if not tq:
        return []
    with db.pool().connection() as conn:
        rows = conn.execute("""SELECT n.id, n.title, n.published,
                                      COALESCE(d.data->>'headline', o.data->>'headline', m.what) AS card FROM notices n
                               LEFT JOIN notice_measures m ON m.notice_id = n.id
                               LEFT JOIN notice_digests d ON d.notice_id = n.id AND d.status = 'published'
                               LEFT JOIN (SELECT m, x.notice_id, x.data FROM notice_digests x, unnest(x.members) m WHERE x.status = 'published') o ON o.m = n.id
                               WHERE n.vlastni AND n.published >= %s AND n.tsv @@ to_tsquery('simple', %s)""",
                            (since, tq)).fetchall()
    jmena = zminky.jmena_mesta(names)
    return [r for r in rows if zminky.jmenuje(name, r["title"], r["card"], jmena=jmena)]


def notices_posted(name: str, names: Iterable[str] = ()) -> int:
    """Notices of the obvod on the board now that name the street (every word)."""
    tq = zminky.predvyber(name)[0]
    if not tq:
        return 0
    with db.pool().connection() as conn:
        rows = conn.execute("""SELECT n.title FROM notices n WHERE n.vlastni AND n.removed_at IS NULL
                               AND n.tsv @@ to_tsquery('simple', %s)""", (tq,)).fetchall()
    jmena = zminky.jmena_mesta(names)
    return sum(zminky.jmenuje(name, r["title"], jmena=jmena) for r in rows)


# --- "Aktuálně": the front page's map --------------------------------------------------------

WEEK = 7                # days ahead: traffic measures that start soon enough
NB = " "


def dm(d: dt.date) -> str:
    """'18. 11.' with a non-breaking space."""
    return f"{d.day}.{NB}{d.month}."


def dmy(d: dt.date) -> str:
    return f"{dm(d)}{NB}{d.year}"


def days(ds: list[dt.date]) -> str:
    """'18. 11.', '18. a 19. 11.', '18., 19. a 20. 11.', '30. 11. a 1. 12.' (the month always there)."""
    ds = sorted(set(ds))
    if len({(d.year, d.month) for d in ds}) == 1:
        head = [f"{d.day}." for d in ds[:-1]] + [dm(ds[-1])]
    else:
        head = [dm(d) for d in ds]
    return head[0] if len(head) == 1 else ", ".join(head[:-1]) + " a " + head[-1]


def period(a: dt.date | None, b: dt.date | None) -> str:
    """'16. 11. – 16. 12. 2026', '15. 11. 2026 – 31. 8. 2028', '5. 11. 2026'."""
    if a and b and a != b:
        return f"{dm(a) if a.year == b.year else dmy(a)} – {dmy(b)}"
    return dmy(b or a)


def short_until(a: dt.date | None, b: dt.date, today: dt.date) -> str:
    """The box's right column: 'od 20. 11.' (not yet), 'do 16. 12.', 'do 31. 8. 2028'."""
    if a and a > today:
        return "od " + (dm(a) if a.year == today.year else dmy(a))
    return "do " + (dm(b) if b.year == today.year else dmy(b))


def point_on(geometry: dict, at: float = 0.5) -> tuple[float, float]:
    """A point on a street's line `at` of its length (its longest connected piece)."""
    from shapely.geometry import shape
    from shapely.ops import linemerge
    g = shape(geometry)
    if g.geom_type == "MultiLineString":
        g = linemerge(g)
    if g.geom_type == "MultiLineString":
        g = max(g.geoms, key=lambda x: x.length)
    if g.geom_type == "LineString":
        p = g.interpolate(at, normalized=True)
    else:
        p = g.representative_point()
    return round(p.x, 6), round(p.y, 6)


SPOTS = (0.5, 0.32, 0.68, 0.2, 0.8, 0.1, 0.9, 0.4, 0.6)
CLEAR = 0.001         # degrees, ~70–110 m, about a marker at the overview zoom: a mark this close to another covers it


def board_marks(notices: list[dict], streets: dict, today: dt.date, avoid: list[dict] | None = None, names: Iterable[str] = ()) -> list[dict]:
    """Notices on the board that name a street of the obvod, one mark per street, on its line.
    Traffic orders show their measure's validity (gone once it ended, not yet when it starts
    more than WEEK days ahead); the others, and orders we couldn't read, when they were posted.
    A notice with a published plain-language card speaks with the card's headline, and an annex
    shown inside another notice's card is that card: one mark and one link per card. Marks keep
    clear of the `avoid` geometries and of each other where the street allows, so each stays
    pointable."""
    from shapely.geometry import Point, shape
    from shapely.ops import unary_union
    from ..uredni_deska.measures import permanent, streets_in, subject
    from ..uredni_deska.source import KIND_LABEL
    by_name, jmena = {s.name: s for s in streets.values()}, zminky.jmena_mesta(names or [s.name for s in streets.values()])
    blocked = [unary_union([shape(g) for g in avoid])] if avoid else []
    out, seen = [], set()

    def spot(geometry: dict) -> tuple[float, float]:
        best, far = None, -1.0
        for at in SPOTS:
            lng, lat = point_on(geometry, at)
            p = Point(lng, lat)
            d = min([g.distance(p) for g in blocked] + [p.distance(Point(m["lng"], m["lat"])) for m in out] + [9.0])
            if d >= CLEAR:
                return lng, lat
            if d > far:
                best, far = (lng, lat), d
        return best

    for n in sorted(notices, key=lambda n: (n["published"] or dt.date.min, n["id"]), reverse=True):
        found = [x for x in streets_in(n["title"], list(by_name)) if zminky.jmenuje(x, n["title"], jmena=jmena)]
        if not found:
            continue
        traffic = n["kind"] == "doprava"
        lasting = traffic and permanent(n["title"])
        a, b = n.get("valid_from"), n.get("valid_to")
        if traffic and b and (b < today or (a and a > today + dt.timedelta(days=WEEK))):
            continue
        if n.get("card"):
            what = n["card"]
        elif traffic:
            what = n.get("what") or "Přechodná úprava provozu"
            if lasting:
                what = what.replace("Přechodná úprava provozu", "Trvalá změna dopravního značení", 1)
        else:
            what = f"{KIND_LABEL.get(n['kind'], 'Úřední deska')}: {subject(n['title'], found)}"
        dated = traffic and b
        when = period(a, b) if dated else (f"vyvěšeno {dm(n['published'])}" if n["published"] else "")
        link = n.get("owner") or n["id"]      # the card's notice where this one is its annex
        for name in found:
            key = (name, what, when)
            if key in seen or (link, name) in seen:   # an annex or the same order posted twice
                continue
            seen.update({key, (link, name)})
            lng, lat = spot(by_name[name].geometry)
            label = (f"{'Dopravní značení' if lasting else 'Dopravní omezení'}: {name}, {what}" if traffic else f"{name}, {what}") + (f", {when}" if when else "")
            out.append({"id": f"m{len(out)}", "nid": link, "kind": n["kind"], "traffic": traffic,
                        "street": name, "what": what, "when": when, "label": label,
                        "box": short_until(a, b, today) if dated else when, "lng": lng, "lat": lat, "date": n["published"],
                        "order": (a > today, a if a and a > today else b) if dated else (True, dt.date.max)})
    return out


def place_notices() -> list[dict]:
    """Posted notices of the obvod that can be about a place, with what we read from them."""
    from ..uredni_deska.measures import PLACE_KINDS
    with db.pool().connection() as conn:
        return conn.execute(
            """SELECT n.id, n.title, n.kind, n.published, m.valid_from, m.valid_to, m.what,
                      COALESCE(d.data->>'headline', o.data->>'headline') AS card, o.notice_id AS owner
               FROM notices n LEFT JOIN notice_measures m ON m.notice_id = n.id
               LEFT JOIN notice_digests d ON d.notice_id = n.id AND d.status = 'published'
               LEFT JOIN (SELECT m, x.notice_id, x.data FROM notice_digests x, unnest(x.members) m WHERE x.status = 'published') o ON o.m = n.id
               WHERE n.vlastni AND n.removed_at IS NULL AND n.kind = ANY(%s)""", (list(PLACE_KINDS),)).fetchall()
