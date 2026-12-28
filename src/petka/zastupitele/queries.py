"""Reads for the pages, the API and MCP."""

from .. import config, db
from ..usneseni.text import fold

HLAS = {"pro": "pro", "proti": "proti", "zdrzel": "zdržel se", "nehlasoval": "nehlasoval", "nepritomen": "nepřítomen", "bez": "bez hlasu"}
PORADI = list(HLAS)
# voted differently than it turned out: against what passed, for what didn't
JINAK = "((h.prijato AND x.hlas IN ('proti', 'zdrzel')) OR (NOT h.prijato AND x.hlas = 'pro'))"


def _q(sql: str, *a) -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute(sql, a).fetchall()


def organ(oid: str):
    return next((o for o in config.get().organy if o.id == oid), None)


def kvorum(oid: str) -> int:
    o = organ(oid)
    return o.mandatu // 2 + 1 if o else 0


def _typ(rows: list[dict]) -> list[dict]:
    for r in rows:
        o = organ(r["organ"])
        r["rada"], r["organ_nazev"] = bool(o and o.typ == "rada"), o.nazev if o else r["organ"]
    return rows


def obdobi() -> list[str]:
    return [r["obdobi"] for r in _q("SELECT DISTINCT obdobi FROM zast_mandaty ORDER BY 1 DESC")]


def mandaty(t: str) -> list[dict]:
    """Everybody of a term in every organ, as the town lists them."""
    return _typ(_q("""SELECT m.*, o.jmeno, o.razeni FROM zast_mandaty m JOIN zast_osoby o ON o.id = m.osoba
                      WHERE m.obdobi = %s ORDER BY m.poradi, o.razeni""", t))


def osoba(oid: str) -> dict | None:
    r = _q("SELECT * FROM zast_osoby WHERE id = %s", oid)
    if not r:
        return None
    return {**r[0], "mandaty": _typ(_q("SELECT * FROM zast_mandaty WHERE osoba = %s ORDER BY obdobi DESC, organ DESC", oid)),
            "vybory": _q("SELECT * FROM zast_vybory WHERE osoba = %s ORDER BY vybor", oid),
            "kluby": _q("""SELECT z.obdobi, x.klub, min(z.datum) AS od FROM zast_hlasy x JOIN zast_hlasovani h ON h.id = x.hlasovani
                           JOIN zast_zasedani z ON z.id = h.zasedani WHERE x.osoba = %s GROUP BY 1, 2 ORDER BY 3""", oid),
            "souhrn": souhrn(oid)}


def souhrn(oid: str | None = None, t: str | None = None) -> list[dict]:
    """How often who voted how: per person, organ and term."""
    return _typ(_q(f"""SELECT x.osoba, z.organ, z.obdobi, count(*) AS celkem, {", ".join(f"count(*) FILTER (WHERE x.hlas = '{h}') AS {h}" for h in HLAS)}
                  FROM zast_hlasy x JOIN zast_hlasovani h ON h.id = x.hlasovani JOIN zast_zasedani z ON z.id = h.zasedani
                  WHERE (%s::text IS NULL OR x.osoba = %s) AND (%s::text IS NULL OR z.obdobi = %s)
                  GROUP BY 1, 2, 3 ORDER BY 3 DESC, 2 DESC""", oid, oid, t, t))


def hlasy_osoby(oid: str, *, co: str = "vecna", limit: int = 50, offset: int = 0) -> list[dict]:
    """A person's votes, newest first. `co`: vecna (without procedural ones) | jinak | vse."""
    kde = {"vse": "", "jinak": f"AND NOT h.procedurni AND {JINAK}"}.get(co, "AND NOT h.procedurni")
    return _q(f"""SELECT h.*, z.datum, z.organ, x.hlas, x.klub, count(*) OVER () AS celkem FROM zast_hlasy x
                  JOIN zast_hlasovani h ON h.id = x.hlasovani JOIN zast_zasedani z ON z.id = h.zasedani
                  WHERE x.osoba = %s {kde} ORDER BY z.datum DESC, h.poradi DESC LIMIT %s OFFSET %s""", oid, limit, offset)


def zasedani() -> list[dict]:
    return _typ(_q("""SELECT z.*, count(h.id) AS hlasovani, count(h.id) FILTER (WHERE h.prijato) AS prijato,
                        count(h.id) FILTER (WHERE NOT h.prijato AND NOT h.procedurni) AS neproslo
                      FROM zast_zasedani z LEFT JOIN zast_hlasovani h ON h.zasedani = z.id GROUP BY z.id ORDER BY z.datum DESC"""))


def jednani(zid: str) -> dict | None:
    r = _typ(_q("SELECT * FROM zast_zasedani WHERE id = %s", zid))
    return {**r[0], "hlasovani": _q("SELECT * FROM zast_hlasovani WHERE zasedani = %s ORDER BY poradi", zid)} if r else None


def hlasovani(zid: str, poradi: int) -> dict | None:
    """One vote with every name."""
    r = _typ(_q("""SELECT h.*, z.organ, z.obdobi, z.cislo, z.datum, z.url, z.video,
                     (SELECT max(n.poradi) FROM zast_hlasovani n WHERE n.zasedani = z.id AND n.poradi < h.poradi) AS predchozi,
                     (SELECT min(n.poradi) FROM zast_hlasovani n WHERE n.zasedani = z.id AND n.poradi > h.poradi) AS dalsi
                   FROM zast_hlasovani h JOIN zast_zasedani z ON z.id = h.zasedani WHERE h.id = %s""", f"{zid}-{poradi}"))
    if not r:
        return None
    return {**r[0], "hlasy": _q("""SELECT x.osoba, x.klub, x.hlas, o.jmeno, o.razeni FROM zast_hlasy x JOIN zast_osoby o ON o.id = x.osoba
                                   WHERE x.hlasovani = %s ORDER BY o.razeni""", r[0]["id"])}


def _slova(q: str) -> list[str]:
    return [w for w in fold(q).replace("%", " ").replace("_", " ").replace("\\", " ").split() if len(w) > 1][:8]


def hledat(q: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """Votes whose point or wording has every word, whatever the accents."""
    slova = _slova(q)
    if not slova:
        return []
    return _q(f"""SELECT h.*, z.datum, z.organ, count(*) OVER () AS celkem FROM zast_hlasovani h JOIN zast_zasedani z ON z.id = h.zasedani
                  WHERE {" AND ".join(["h.hledani LIKE %s"] * len(slova))} ORDER BY z.datum DESC, h.poradi DESC LIMIT %s OFFSET %s""",
              *[f"%{w}%" for w in slova], limit, offset)


def najit_osoby(q: str) -> list[dict]:
    slova = _slova(q)
    if not slova:
        return []
    return _q(f"""SELECT o.*, (SELECT max(obdobi) FROM zast_mandaty m WHERE m.osoba = o.id) AS obdobi FROM zast_osoby o
                  WHERE {" AND ".join(["' ' || o.razeni LIKE %s"] * len(slova))} ORDER BY 4 DESC, o.razeni LIMIT 8""", *[f"% {w}%" for w in slova])


# --- the resolution of a vote ----------------------------------------------------------------------

def _stejne(a: str, b: str) -> bool:
    """The same point under two titles: the same words but for spaces and punctuation."""
    a, b = ("".join(c for c in fold(x) if c.isalnum()) for x in (a, b))
    return len(min(a, b, key=len)) >= 20 and (a == b or (a.startswith(b) or b.startswith(a)) and min(len(a), len(b)) >= 0.8 * max(len(a), len(b)))


def usneseni_k(h: dict) -> dict | None:
    """The resolution a vote passed: of the same organ and day, with the same title, the only one such.
    The documents have no common number; no link is better than a wrong one."""
    if not h["prijato"]:
        return None
    try:
        rows = _q("SELECT uid, number, title, agenda_title FROM resolutions WHERE organ = %s AND date = %s", h["organ"], h["datum"])
    except Exception:       # the section Usnesení never ran here
        return None
    ok = [r for r in rows if _stejne(r["agenda_title"] or "", h["nazev"])]
    return ok[0] if len(ok) == 1 else None


def hlasovani_k(organ_id: str, datum, nazev: str | None) -> dict | None:
    """The other way: the vote behind a resolution."""
    rows = _q("""SELECT h.* FROM zast_hlasovani h JOIN zast_zasedani z ON z.id = h.zasedani
                 WHERE z.organ = %s AND z.datum = %s AND h.prijato AND NOT h.procedurni""", organ_id, datum)
    ok = [r for r in rows if _stejne(nazev or "", r["nazev"])]
    return ok[0] if len(ok) == 1 else None
