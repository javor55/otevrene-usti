"""Reading records: the API's filters, full text without diacritics (like usnesení)."""

import datetime as dt

from .. import db
from ..obvody import ObvodFilter, WHOLE_TOWN

COLUMNS = """zdroj, klic, druh, titulek, text, url, zverejneno, plati_od, plati_do, lat, lon, adresa, jednotky,
             atributy, odvozeno, stav, prvni, zmeneno"""


def hledat(q: str = "", zdroj: list[str] | None = None, druh: list[str] | None = None,
           obvod: ObvodFilter = WHOLE_TOWN, aktivni: bool = True, od: dt.date | None = None,
           limit: int = 50, offset: int = 0) -> list[dict]:
    """Records matching the filters, newest first (by relevance when there is `q`)."""
    from ..usneseni.search import tsquery
    where, args = ["TRUE"], []
    if zdroj:
        where.append("zdroj = ANY(%s)"); args.append(zdroj)
    if druh:
        where.append("druh = ANY(%s)"); args.append(druh)
    if aktivni:
        where.append("stav = 'aktivni'")
    if od:
        where.append("coalesce(zverejneno, prvni) >= %s"); args.append(od)
    if not obvod.whole_town:     # a record for the whole town ({}) concerns every obvod
        where.append("(jednotky = '{}' OR jednotky && %s)"); args.append(list(obvod.ids))
    order = "coalesce(zverejneno, prvni) DESC"
    tq = tsquery(q) if q else None
    if tq:
        where.append("hledani @@ to_tsquery('simple', %s)"); args.append(tq)
        order = f"ts_rank_cd(hledani, to_tsquery('simple', %s), 32) DESC, {order}"
        args.append(tq)
    sql = f"SELECT {COLUMNS} FROM zaznamy WHERE {' AND '.join(where)} ORDER BY {order} LIMIT %s OFFSET %s"
    with db.pool().connection() as conn:
        return conn.execute(sql, [*args, limit, offset]).fetchall()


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
