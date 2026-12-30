"""Reading records: the API's filters, full text without diacritics (like usnesení)."""

import datetime as dt

from .. import config, db
from ..obvody import ObvodFilter, WHOLE_TOWN

COLUMNS = """zdroj, klic, druh, titulek, text, url, zverejneno, plati_od, plati_do, lat, lon, adresa, jednotky,
             atributy, odvozeno, stav, prvni, zmeneno"""


def zapnute() -> list[str]:
    """The sources the configuration has switched on. Only their records are current: a source that
    was removed or switched off isn't downloaded any more, so its records would stay „aktivni“
    for good. They are not deleted: `aktivni=False` (API: vse=true) reads them as an archive."""
    return [z.id for z in config.get().zdroje if z.zapnuto]


def ma_zaznamy(zdroje: list[str]) -> set[str]:
    """Which of `zdroje` have records in the database."""
    with db.pool().connection() as conn:
        return {r["z"] for r in conn.execute("SELECT z FROM unnest(%s::text[]) z WHERE EXISTS "
                                             "(SELECT 1 FROM zaznamy WHERE zdroj = z)", (zdroje,)).fetchall()}


def hledat(q: str = "", zdroj: list[str] | None = None, druh: list[str] | None = None,
           obvod: ObvodFilter = WHOLE_TOWN, aktivni: bool = True, od: dt.date | None = None,
           limit: int = 50, offset: int = 0, jen_nove: bool = False, krome: list[str] | None = None, bez_kalendare: bool = False,
           celkem: bool = False) -> list[dict]:
    """Records matching the filters, newest first (by relevance when there is `q`). `jen_nove`: without
    the undated ones that came with their source's first download – a list of the town's playgrounds
    is not news on the day the portal starts to follow it, a playground added later is. `krome`: not these
    sources, `bez_kalendare`: not events of a calendar, which say when they are and not when they were announced
    (petka.akce has their page); `celkem`: every row says how many match in all."""
    from ..usneseni.search import tsquery
    where, args = ["TRUE"], []
    if zdroj:
        where.append("zdroj = ANY(%s)"); args.append(zdroj)
    if krome:
        where.append("NOT zdroj = ANY(%s)"); args.append(krome)
    if druh:
        where.append("druh = ANY(%s)"); args.append(druh)
    if bez_kalendare:
        where.append("NOT (druh = ANY('{akce,jednani,svoz,vypadek}') AND zverejneno IS NULL)")
    if aktivni:
        where.append("stav = 'aktivni' AND zdroj = ANY(%s)"); args.append(zapnute())
    if od:
        where.append("coalesce(zverejneno, prvni) >= %s"); args.append(od)
    if jen_nove:
        where.append("(zverejneno IS NOT NULL OR prvni > (SELECT min(p.prvni) FROM zaznamy p WHERE p.zdroj = zaznamy.zdroj)"
                     " + interval '1 hour')")
    if not obvod.whole_town:     # a record for the whole town ({}) concerns every obvod
        where.append("(jednotky = '{}' OR jednotky && %s)"); args.append(list(obvod.ids))
    # a town may date its news ahead (the day of the event): it was news on the day it came
    order = f"{'least' if jen_nove else 'coalesce'}(zverejneno, prvni) DESC"
    tq = tsquery(q) if q else None
    if tq:
        where.append("hledani @@ to_tsquery('simple', %s)"); args.append(tq)
        order = f"ts_rank_cd(hledani, to_tsquery('simple', %s), 32) DESC, {order}"
        args.append(tq)
    pocet = ", count(*) OVER () AS celkem" if celkem else ""
    sql = f"SELECT {COLUMNS}{pocet} FROM zaznamy WHERE {' AND '.join(where)} ORDER BY {order} LIMIT %s OFFSET %s"
    with db.pool().connection() as conn:
        return conn.execute(sql, [*args, limit, offset]).fetchall()


def o_ulici(nazev: str, od: dt.date, limit: int = 100, names=()) -> list[dict]:
    """Active records published (or first seen) since `od` whose title, text or address names the
    street (petka.ulice.zminky; the database only narrows them down). Newest first. Not a place (a stop, a playground: it is no
    news, `mista_u`) and not an event of a calendar (petka.akce has it by its day), nor a planned cut its company only lists (petka.vypadky)."""
    from .web import zdroj_nazvy
    from ..ulice import zminky
    vzor = "%" + fold_sql(zminky.predvyber(nazev)[1]) + "%"
    jmena = zminky.jmena_mesta(names)
    with db.pool().connection() as conn:
        rows = conn.execute(
            f"""SELECT {COLUMNS} FROM zaznamy WHERE stav = 'aktivni' AND zdroj = ANY(%s) AND coalesce(zverejneno, prvni) >= %s
                AND druh <> 'misto' AND NOT (druh = ANY('{{akce,jednani,svoz,vypadek}}') AND zverejneno IS NULL)
                AND public.unaccent(lower(concat_ws(' ', titulek, text, adresa))) LIKE %s
                ORDER BY coalesce(zverejneno, prvni) DESC LIMIT %s""", (zapnute(), od, vzor, 20 * limit)).fetchall()
    zdroje = zdroj_nazvy()
    return [{**r, "zdroj_nazev": zdroje.get(r["zdroj"], r["zdroj"])} for r in rows
            if zminky.jmenuje(nazev, r["titulek"], r["text"], r["adresa"], jmena=jmena)][:limit]


def mista_u(geometrie: dict, metru: int = 60) -> list[dict]:
    """The places (druh `misto`) of the configured sources by a street: {titulek, zdroj_nazev, lat, lon}."""
    from shapely.geometry import shape

    from ..spolecne.projekce import KY, to_m
    from .web import zdroj_nazvy
    ulice = to_m(geometrie)
    x0, y0, x1, y1 = shape(geometrie).buffer(3 * metru / KY).bounds
    with db.pool().connection() as conn:
        rows = conn.execute("""SELECT zdroj, titulek, lat, lon FROM zaznamy WHERE stav = 'aktivni' AND druh = 'misto' AND zdroj = ANY(%s)
                               AND lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s ORDER BY titulek""", (zapnute(), x0, x1, y0, y1)).fetchall()
    names = zdroj_nazvy()
    return [{**r, "zdroj_nazev": names.get(r["zdroj"], r["zdroj"])} for r in rows if ulice.distance(to_m({"type": "Point", "coordinates": [r["lon"], r["lat"]]})) <= metru]


def fold_sql(s: str) -> str:
    """Lower case without diacritics, LIKE's own characters escaped."""
    from ..spolecne.slova import fold
    return fold(" ".join(s.split())).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def behy() -> dict[str, dict]:
    """The last run of every source: {zdroj: {...}}."""
    with db.pool().connection() as conn:
        rows = conn.execute("""SELECT DISTINCT ON (zdroj) zdroj, zacatek, konec, ok, pocet, nove, zmenene,
                                      sejmute, chyba FROM zdroje_behy ORDER BY zdroj, zacatek DESC""").fetchall()
        counts = conn.execute("""SELECT zdroj, count(*) FILTER (WHERE stav = 'aktivni') AS aktivni, count(*) AS vse
                                 FROM zaznamy GROUP BY zdroj""").fetchall()
    out = {r["zdroj"]: dict(r) for r in rows}
    for c in counts:
        out.setdefault(c["zdroj"], {}).update(aktivni=c["aktivni"], vse=c["vse"])
    return out
