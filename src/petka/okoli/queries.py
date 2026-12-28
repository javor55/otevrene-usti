"""What is around an address: the schools it belongs to, the nearest places, waste yards (petka.okoli)."""

import datetime as dt
import logging
import math
import re

from .. import config, db
from ..spolecne import cas
from ..spolecne.projekce import KX, KY
from ..spolecne.slova import bez_formy
from . import hodiny
from .nastaveni import Okoli, nacti

log = logging.getLogger(__name__)
NEJDAL = 5000           # metres: „nejblíž“ further than this is of no use


def _m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * KX, (a[1] - b[1]) * KY)


def daleko(m: float) -> str:
    return f"{max(10, round(m, -1)):.0f}\u00a0m" if m < 995 else f"{m / 1000:.1f}\u00a0km".replace(".", ",")


# --- the address --------------------------------------------------------------------------------------

def _cislo(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def adresy(ulice: int) -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute("SELECT * FROM okoli_adresy WHERE ulice = %s", (ulice,)).fetchall()


def najdi(rows: list[dict], cislo: str) -> dict | None:
    """The address of a house number: „1466/80“, the number on the street „80“, else the building's „1466“."""
    c = _cislo(cislo)
    if not c:
        return None
    for shoda in (lambda x: x == c, lambda x: "/" in x and x.split("/")[1] == c, lambda x: x.split("/")[0] == c):
        if hit := [r for r in rows if shoda(_cislo(r["cisla"]))]:
            return hit[0]
    return None


def _skola(s: str) -> str:
    """„Mateřská škola X (Základní škola a …, příspěvková organizace)“ -> „Mateřská škola X“."""
    return bez_formy(re.sub(r"\s*\([^()]*příspěvková organizace[^()]*\)$", "", s))


def _adresa(s: str | None) -> str | None:
    """Without the postal code and the town the page is about."""
    return re.sub(rf",?\s*(\d{{3}}\s?\d{{2}}\s+)?{re.escape(config.get().uzemi.obec.nazev)}(?=,|$)", "", s).strip(" ,") or None if s else None


def skoly(rows: list[dict], n: Okoli) -> list[dict]:
    """[{nazev, skoly: [school]}] of the addresses: one school each for one address, all of them for a street.
    Layers of a group (1st and 2nd stage) are told apart only when their schools differ."""
    sidy = {s for r in rows for s in r["skoly"].values()}
    if not sidy:
        return []
    with db.pool().connection() as conn:
        podle = {r["id"]: {**r, "nazev": _skola(r["nazev"]), "adresa": _adresa(r["adresa"])} for r in conn.execute("SELECT * FROM okoli_skoly WHERE id = ANY(%s)", (list(sidy),)).fetchall()}
    out = []
    for i, g in enumerate(n.skoly):
        po_vrstvach = []
        for j, v in enumerate(g.vrstvy):
            ids = list(dict.fromkeys(s for r in rows if (s := r["skoly"].get(f"{i}.{j}"))))
            po_vrstvach.append((v.stupen, sorted((podle[s] for s in ids), key=lambda x: x["nazev"])))
        po_vrstvach = [x for x in po_vrstvach if x[1]]
        if len({tuple(s["id"] for s in ss) for _, ss in po_vrstvach}) == 1:
            out.append({"nazev": g.nazev, "skoly": po_vrstvach[0][1]})
        else:
            out += [{"nazev": f"{g.nazev}, {stupen}" if stupen else g.nazev, "skoly": ss} for stupen, ss in po_vrstvach]
    return out


# --- the nearest ----------------------------------------------------------------------------------------

def _mista() -> list[dict]:
    from ..mista import queries as q
    from ..sections import enabled
    if not enabled("mista") or not (at := q.built()):
        return []
    return q.places(at)


def _ze_zdroje(zid: str) -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute("SELECT titulek, lat, lon, adresa, atributy FROM zaznamy WHERE zdroj = %s AND stav = 'aktivni' AND lat IS NOT NULL", (zid,)).fetchall()


def _stari(v, dnes: dt.date) -> str:
    """„ (stav 5/2025)“ of data more than half a year old."""
    from ..zdroje.formaty import when
    t = when(v)
    return f" (stav {t.month}/{t.year})" if t and dnes - t.date() > dt.timedelta(days=183) else ""


def nejbliz(bod: tuple[float, float], n: Okoli, dnes: dt.date) -> list[dict]:
    """The nearest place of every configured kind, in the configuration's order."""
    mista, out = _mista(), []
    for x in n.nejbliz:
        if x.zdroj:
            vse = [{"nazev": r["titulek"], "bod": (r["lon"], r["lat"]), "hodiny": None, "web": None,
                    "text": x.pred_text + re.sub(r"\s*,\s*", ", ", str(t)) + _stari((r["atributy"] or {}).get(x.stav or ""), dnes)
                    if x.text and (t := (r["atributy"] or {}).get(x.text)) else None} for r in _ze_zdroje(x.zdroj)]
        else:
            vse = [{"nazev": p.get("name"), "bod": tuple(p["at"]), "hodiny": p.get("hours"), "web": p.get("web"), "text": p.get("address")}
                   for p in mista if p["what"] == x.co]
        if x.jen:
            vse = [v for v in vse if re.search(x.jen, v["nazev"] or "", re.I)]
        if not vse:
            continue
        v = min(vse, key=lambda v: _m(bod, v["bod"]))
        m = _m(bod, v["bod"])
        if m > NEJDAL:
            continue
        ted = hodiny.dnes(v["hodiny"], dnes)
        out.append({"co": x.nazev, "nazev": v["nazev"].rstrip(".") if v["nazev"] and v["nazev"].lower() != x.nazev.lower() else None, "text": v["text"],
                    "dnes": ted and (ted if ted in ("zavřeno", "nonstop") else f"otevřeno {ted}"), "m": m, "daleko": daleko(m),
                    "mapa": f"https://www.openstreetmap.org/?mlat={v['bod'][1]:.6f}&mlon={v['bod'][0]:.6f}#map=18/{v['bod'][1]:.6f}/{v['bod'][0]:.6f}"})
    return out


def okoli(kod: int, stred: tuple[float, float], cislo: str = "") -> dict | None:
    """Everything of the section for a street (its RÚIAN code and middle) or a house in it; None when there is
    nothing to say. Each part on its own: one that can't be read is left out."""
    n, dnes = nacti(), cas.dnes()

    def zkus(f, *a):
        try:
            return f(*a)
        except Exception:
            log.exception("okolí: %s", f.__name__)
            return None

    domy = (zkus(adresy, kod) or []) if n.skoly else []
    dum = najdi(domy, cislo) if cislo else None
    bod = (dum["lon"], dum["lat"]) if dum else stred
    out = {"cisla": bool(domy), "cislo": cislo, "dum": dum, "nenalezeno": bool(cislo and domy and not dum),
           "skoly": zkus(skoly, [dum] if dum else domy, n) or [], "skoly_poznamka": n.skoly_poznamka, "nejbliz": zkus(nejbliz, bod, n, dnes) or [],
           "odpad": None}
    if n.odpad:
        dvory = sorted(({**d.model_dump(), "m": _m(bod, (d.lon, d.lat))} for d in n.odpad.dvory), key=lambda d: d["m"])
        out["odpad"] = {"dvory": [{**d, "daleko": daleko(d["m"])} for d in dvory], "dalsi": n.odpad.dalsi, "url": n.odpad.url, "overeno": n.odpad.overeno}
    return out if out["skoly"] or out["nejbliz"] or out["odpad"] else None


def zdroje() -> list[tuple[str, str]]:
    """(name, address) of the layers the schools come from (the page /zdroje)."""
    return [(f"{g.nazev}{f', {v.stupen}' if v.stupen else ''}: spádové obvody", v.url) for g in nacti(config.get()).skoly for v in g.vrstvy]
