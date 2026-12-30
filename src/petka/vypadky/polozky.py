"""Cuts of water, power, heating and gas in one list (/verejny-prostor/vypadky, docs/ZLEPSENI.md, 52).

From the sources of the kind `vypadek` (a company's page of faults and planned cuts) and from the notices of the
board that announce a cut. An item: {id, sluzba, typ, cast (where, its heading), ulice [(name, slug or None)], domy, poznamka,
od, do, cele_dny, stav, zdroje [(label, url)], zverejneno, overeno, sledovane, ids (of every place that posted it),
vyhlaseno (when it was first posted: when it is news)}.

`stav`: chysta (ahead), ted (now), po (the estimated end is over, but the company still lists it: nobody said the
water runs again), konec (over). Companies leave a fault in their list for hours after its estimated end."""

import datetime as dt
import logging
import re

from .. import db
from ..obvody import ObvodFilter
from ..spolecne import cas
from ..spolecne.slova import fold
from .nastaveni import SLUZBY, zdroje

log = logging.getLogger(__name__)
PO_KONCI = dt.timedelta(hours=24)            # how long after its estimated end a fault still listed is shown
BEZ_KONCE = dt.timedelta(days=3)             # and one without any end
CISLO = re.compile(r"\b\d{10,13}\b")         # the number of a cut: the same one on more boards


# --- reading of texts -----------------------------------------------------------------------------------------

_DOMY = re.compile(r"\s+(?:č\.|čp|čo|domy?\b|\d).*$|\s*[-–]\s*č\..*$", re.I)
_ULICE = re.compile(r"^(?:(?:v|ve|na)\s+)?(?:ulicích|ulicí|ulici|ulice|ulic|ul\.)\s+", re.I)


def ulice_v(text: str | None, jmena: dict[str, str], casti: frozenset[str] = frozenset(), vsechny: bool = False) -> list[tuple[str, str | None]]:
    """The streets of a list („v ulicích Drážďanská, Zolova – č. p. viz příloha“, „Bukov (Školní, Masarykova)“) as (name, slug);
    `jmena`: {name: slug}. A part of the town is no street. `vsechny`: the text is a list of streets, so also what RÚIAN does not know."""
    podle = {fold(n): (n, s) for n, s in jmena.items()}
    out: list[tuple[str, str | None]] = []

    def pridej(kus: str) -> bool:
        for t in (kus, _ULICE.sub("", kus)):
            for x in (t, _DOMY.sub("", t)):
                x = x.strip(" .–-")
                if x[:1].isupper() or x[:1].isdigit():
                    if fold(x) in podle and (vsechny or fold(x) not in casti):
                        out.append(podle[fold(x)])
                        return True
        return False
    for kus in re.split(r"[,;()\n]|\.\s+(?=[A-ZČŘŠŽÚ])", text or ""):
        kus = " ".join(kus.split())
        if not kus or pridej(kus):
            continue
        for x in re.split(r"\s+(?:a|i|až)\s+|\s[–-]\s", kus):
            if not pridej(x) and vsechny:
                x = _DOMY.sub("", _ULICE.sub("", x)).strip(" .–-")
                if re.fullmatch(r"[A-ZÁČĎÉÍŇŘŠŤÚŽ][^\d:]{2,40}", x) and fold(x) not in casti and not re.match(r"č\.|čp", x, re.I):
                    out.append((x, None))
    return list(dict.fromkeys(out))


_HODINY = re.compile(r"\b(\d{1,2})[:.](\d{2})\s*(?:hod\w*\.?\s*)?(?:do|až|[–-])\s*(\d{1,2})[:.](\d{2})\b(?!\.)")


def hodiny(text: str | None) -> tuple[dt.time, dt.time] | None:
    """The one „od 8:00 do 10:00“ of a text; None when there is none or more of them."""
    nalez = {tuple(map(int, m)) for m in _HODINY.findall(text or "")}
    nalez = {n for n in nalez if n[0] < 24 and n[1] < 60 and n[2] < 24 and n[3] < 60 and n[:2] < n[2:]}
    if len(nalez) != 1:
        return None
    a, b, c, d = nalez.pop()
    return dt.time(a, b), dt.time(c, d)


def sluzba_z(text: str) -> str:
    t = fold(text)
    for k, vyraz in (("elektrina", r"elektr|\bproud|\bcez\b"), ("plyn", r"\bplyn"), ("teplo", r"\btepl"), ("voda", r"\b(pitn\w+ )?vod(y|u|a|ou|ovod\w*)\b")):
        if re.search(vyraz, t):
            return k
    return "jine"


def cast_z(where: str | None, casti: dict[str, str]) -> str | None:
    """The part of the town a place names; `casti`: {folded name: how to write it}."""
    nalez = [casti[fold(x.strip())] for x in re.split(r"[,;()]|\s+a\s+", where or "") if fold(x.strip()) in casti]
    return ", ".join(dict.fromkeys(nalez)) or None


def _den(s) -> dt.date | None:
    try:
        return dt.date.fromisoformat((s or "")[:10])
    except (TypeError, ValueError):
        return None


# --- the two sources ------------------------------------------------------------------------------------------

def z_oznameni(n: dict, jmena: dict[str, str], casti: dict[str, str]) -> dict | None:
    """A notice of the board that announces a cut (a row of uredni_deska.queries). None: without a day, called off."""
    from ..terminy import _deska
    from ..ulice import zminky
    d = n.get("digest") or {}
    vse = " ".join(str(x) for x in (n["title"], d.get("headline"), d.get("summary")) if x)
    if re.search(r"zrusen|rusi se|odvolan", fold(vse)):
        return None
    p = d.get("period") or {}
    od, do = _den(p.get("from")), _den(p.get("to"))
    if not od and (m := re.search(r"\bdne (\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})", n["title"])):
        try:
            od = dt.date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            od = None
    if not od:
        return None
    do = do if do and do >= od else od
    kdy = hodiny(p.get("text")) or hodiny(d.get("summary")) if od == do else None
    a, b = kdy or (dt.time(), dt.time())
    where, klice = d.get("where"), frozenset(casti)
    ulice = ulice_v(where, jmena, klice)
    if not ulice:
        znama = tuple(jmena)
        ulice = [(x, s) for x, s in jmena.items() if fold(x) not in klice and zminky.jmenuje(x, where, d.get("summary"), n["title"], jmena=znama)] if d else \
            ulice_v(n["title"].partition(" ul. ")[2], jmena, klice)
    komu = d.get("affects") or ""
    obec = re.search(r"\bčásti? obce ([^,(]+)", n["title"])
    chybi = [x for x, je in (("ulice", ulice), ("čas", kdy)) if not je] if od == do else []
    return {"id": n["id"], "sluzba": sluzba_z(vse), "typ": "plánovaná odstávka", "cast": cast_z(where, casti) or cast_z(obec and obec[1], casti), "kde": where or (obec and obec[1].strip()), "ulice": ulice,
            "domy": komu if re.search(r"\d", komu) else None, "poznamka": p.get("text") if od != do else f"{' a '.join(chybi).capitalize()} {'jsou' if len(chybi) > 1 or chybi == ['ulice'] else 'je'} v oznámení." if chybi else None,
            "od": cas.mistni(dt.datetime.combine(od, a)), "do": cas.mistni(dt.datetime.combine(do, b)), "cele_dny": kdy is None,
            "zdroje": [(_deska(n), f"/radnice/uredni-deska/{n['id']}")], "ids": (n["id"],), "vyhlaseno": cas.mistni(dt.datetime.combine(n["published"], dt.time(8))) if n.get("published") else None, "zverejneno": None, "overeno": None, "sledovane": False,
            "cisla": set(CISLO.findall(" ".join([n["title"], *(str(f.get("value")) for f in d.get("facts") or [])])))}


def ze_zaznamu(r: dict, z, jmena: dict[str, str], overeno: dt.datetime | None = None) -> dict | None:
    """A record of a source of the kind `vypadek`; None without a start."""
    if not r["plati_od"]:
        return None
    a = r["atributy"] or {}
    od, do = cas.mistni(r["plati_od"]), cas.mistni(r["plati_do"]) if r["plati_do"] else None
    cele = (od.hour, od.minute) == (0, 0) and (do is None or (do.hour, do.minute) == (0, 0))
    adresa = re.sub(r"\s*[-–]?\s*č\.\s?p\. viz příloha\.?", "", r["adresa"] or "").strip()
    ulice = ulice_v(adresa, jmena, vsechny=True)
    bez = adresa
    for n, _ in ulice:
        bez = bez.replace(n, "")
    typ = str(a.get("typ") or "výpadek")
    return {"id": f"{r['zdroj']}-{r['klic']}", "sluzba": a.get("sluzba") if a.get("sluzba") in SLUZBY else sluzba_z(r["titulek"]), "typ": typ,
            "cast": a.get("cast"), "kde": r["titulek"], "ulice": ulice,
            "domy": adresa[0].upper() + adresa[1:] if re.search(r"\d", bez) and len(adresa) < 400 else "Čísla domů jsou v příloze hlášení." if adresa != (r["adresa"] or "") else None,
            "poznamka": a.get("poznamka"), "od": od, "do": do, "cele_dny": cele, "zdroje": [(z.citace or z.nazev, r["url"] or z.stranka or z.stahovani.url)],
            "ids": (f"{r['zdroj']}-{r['klic']}",), "vyhlaseno": cas.mistni(t) if (t := r["zverejneno"] or r.get("prvni")) else None,
            "zverejneno": cas.mistni(r["zverejneno"]) if r["zverejneno"] else None, "overeno": overeno, "sledovane": "havár" in typ.lower() or "poruch" in typ.lower(),
            "cisla": set()}


# --- together --------------------------------------------------------------------------------------------------

def konec(v: dict) -> dt.datetime | None:
    """When it is over: the end of the last day for one given in days."""
    if v["cele_dny"]:
        posledni = (v["do"] or v["od"]).date() + dt.timedelta(days=1)
        return cas.mistni(dt.datetime.combine(posledni, dt.time()))
    return v["do"]


def stav(v: dict, ted: dt.datetime) -> str:
    if ted < v["od"]:
        return "chysta"
    k = konec(v)
    if k is None:
        return "ted" if ted - v["od"] < BEZ_KONCE else "konec"
    if ted < k:
        return "ted"
    return "po" if v["sledovane"] and ted - k < PO_KONCI else "konec"


def spoj(rows: list[dict]) -> list[dict]:
    """One cut posted on more boards once, with every place that posted it: the same number, or the same service,
    time and a street."""
    out: list[dict] = []
    for r in rows:
        stejny = next((o for o in out if o["cisla"] & r["cisla"] and o["od"].date() == r["od"].date()
                       or not (o["cisla"] and r["cisla"]) and (o["sluzba"], o["od"], o["do"]) == (r["sluzba"], r["od"], r["do"]) and set(o["ulice"]) & set(r["ulice"])), None)
        if stejny:
            stejny["ulice"] = list(dict.fromkeys(stejny["ulice"] + r["ulice"]))
            stejny["zdroje"] += [z for z in r["zdroje"] if z not in stejny["zdroje"]]
            stejny["cisla"] |= r["cisla"]
            stejny["ids"] += r.get("ids", ())
            stejny["vyhlaseno"] = min((x for x in (stejny["vyhlaseno"], r.get("vyhlaseno")) if x), default=None)
            for k in ("cast", "domy", "poznamka"):
                stejny[k] = stejny[k] or r[k]
        else:
            out.append({**r, "zdroje": list(r["zdroje"]), "cisla": set(r["cisla"]), "ids": r.get("ids", ()), "vyhlaseno": r.get("vyhlaseno")})
    return out


def _jmena(obvod_id: str) -> dict[str, str]:
    from ..ulice import streets
    return {s.name: s.slug for s in streets.streets(obvod_id).values()}


def casti() -> dict[str, str]:
    """{folded name: how to write it} of the town's parts (RÚIAN, once `petka ulice-update` has fetched them) and obvody."""
    from .. import config
    from ..usneseni.geo import OBEC
    obec = config.get().uzemi.obec.nazev
    with db.pool().connection() as conn:
        row = conn.execute("SELECT value FROM ruian_cache WHERE key = %s", (f"parts:{OBEC}",)).fetchone()
    out = {}
    for n in [*(row["value"] if row else []), *(o.kratky for o in config.get().uzemi.obvody if o.kratky)]:
        kratce = n.removeprefix(f"{obec}-")
        out[fold(n)] = kratce[0].upper() + kratce[1:]
    out.pop(fold(obec), None)
    return out


def _oznameni(conn, obvod: ObvodFilter) -> list[dict]:
    from ..sections import enabled
    from ..uredni_deska import queries as q
    if not enabled("uredni-deska"):
        return []
    rows = conn.execute(f"""SELECT {q.COLUMNS} FROM notices n WHERE {q.NOT_MEMBER} AND NOT n.redacted AND n.removed_at IS NULL
                            AND (n.kind = 'energie' OR EXISTS (SELECT 1 FROM notice_digests d WHERE d.notice_id = n.id AND d.status = 'published'
                                                               AND d.data->>'cluster' = 'energie'))""").fetchall()
    return [n for n in rows if q.tyka_se(n, obvod)]


def overeni() -> dict[str, dict]:
    """{source: {overeno (the last good run), od (since when it fails)}}."""
    ids = [z.id for z in zdroje()]
    with db.pool().connection() as conn:
        rows = conn.execute("""SELECT z AS zdroj, (SELECT max(konec) FROM zdroje_behy WHERE zdroj = z AND ok) AS overeno
                               FROM unnest(%s::text[]) z""", (ids,)).fetchall()
    return {r["zdroj"]: r["overeno"] and cas.mistni(r["overeno"]) for r in rows}


def overeno(kdy: dict[str, dt.datetime | None]) -> dt.datetime | None:
    """When the page last asked about faults: of the sources of faults the oldest answer. A list of summer cuts is
    asked once a day and says nothing about now."""
    havarie = {z.id for z in zdroje() if re.search("havár|poruch", str(z.doplnit.get("atributy.typ", "")), re.I)}
    return min((t for z, t in kdy.items() if t and (z in havarie or not havarie)), default=None)


def nevime(ted: dt.datetime, kdy: dict[str, dt.datetime | None]) -> list[dict]:
    """The sources that have not answered for longer than two of their runs (at least an hour): the page must not
    read their silence as „all runs“."""
    from ..beh.cron import parse
    out = []
    for z in zdroje():
        o = kdy.get(z.id)
        mez = max(dt.timedelta(hours=1), 2 * parse(z.rozvrh).max_gap() if z.rozvrh else dt.timedelta(days=2))
        if o is None or ted - o > mez:
            out.append({"sluzba": z.doplnit.get("atributy.sluzba", "jine"), "nazev": z.nazev, "od": o, "odkaz": z.stranka or z.stahovani.url})
    return out


def polozky(obvod: ObvodFilter, obvod_id: str, ted: dt.datetime | None = None) -> list[dict]:
    """Every cut that is not over, by its start."""
    ted = ted or cas.ted()
    jmena, z_ = _jmena(obvod_id), {z.id: z for z in zdroje()}
    kde, args = "", [list(z_), ted - PO_KONCI - dt.timedelta(days=1), ted - BEZ_KONCE]
    if not obvod.whole_town:
        kde = "AND (jednotky = '{}' OR jednotky && %s)"
        args.append(list(obvod.ids))
    out = []
    with db.pool().connection() as conn:
        oznameni = _oznameni(conn, obvod)
        rows = conn.execute(f"""SELECT zdroj, klic, titulek, text, url, zverejneno, prvni, plati_od, plati_do, adresa, atributy FROM zaznamy
                                WHERE stav = 'aktivni' AND zdroj = ANY(%s) AND (plati_do >= %s OR plati_do IS NULL AND plati_od >= %s) {kde}""", args).fetchall() if z_ else []
    c = casti() if oznameni else {}
    kdy = overeni() if rows else {}
    out += [x for n in oznameni if (x := z_oznameni(n, jmena, c))]
    out += [x for r in rows if (x := ze_zaznamu(r, z_[r["zdroj"]], jmena, kdy.get(r["zdroj"])))]
    out = [{**v, "stav": stav(v, ted), "nadpis": v["cast"] or ", ".join(n for n, _ in v["ulice"][:3]) or v["kde"] or "Místo je v oznámení"} for v in spoj(sorted(out, key=lambda v: v["od"]))]
    return [v for v in out if v["stav"] != "konec"]


def bezpecne(obvod: ObvodFilter, obvod_id: str) -> list[dict]:
    """The same for other pages (the front page, a street): nothing when it can't be read or the section is off."""
    from ..sections import enabled
    if not enabled("vypadky"):
        return []
    try:
        return polozky(obvod, obvod_id)
    except Exception:
        log.exception("výpadky")
        return []


def _hm(t: dt.datetime) -> str:
    return f"{t.hour}:{t.minute:02d}"


def kdy(v: dict, dnes: dt.date, jen_konec: bool = False) -> str:
    """„dnes 9:00 – 13:00“, „7. 1. 12:30 – 14:30“, „31. 5. – 5. 6.“, „od 28. 12. 22:00 do 29. 12. 6:00“; its end alone „dnes 13:00“."""
    den = lambda t: "dnes" if t.date() == dnes else f"{t.day}. {t.month}."                                     # noqa: E731
    od, do = v["od"], v["do"]
    if jen_konec:
        return den(do or od) + ("" if v["cele_dny"] or do is None else f" v {_hm(do)}")
    if v["cele_dny"]:
        return den(od) if do is None or do.date() == od.date() else f"{den(od)} – {den(do)}"
    if do is None:
        return f"od {_hm(od)}" if od.date() == dnes else f"od {den(od)} {_hm(od)}"
    if do.date() == od.date():
        return f"{den(od)} {_hm(od)} – {_hm(do)}"
    return f"od {den(od)} {_hm(od)} do {den(do)} {_hm(do)}"


def pruh(rows: list[dict], dnes: dt.date) -> dict | None:
    """The line on the front page about what is off right now, None when nothing is."""
    ted = [v for v in rows if v["stav"] == "ted"]
    if not ted:
        return None
    if len(ted) == 1:
        v = ted[0]
        jmena = [n for n, _ in v["ulice"] if n not in v["nadpis"]]
        dal = len(jmena) - 2
        kde = (", ".join(jmena) if dal < 1 else f"{jmena[0]}, {jmena[1]} a {dal} další{'' if dal < 5 else 'ch'} {'ulice' if dal < 5 else 'ulic'}") if jmena else ""
        kdy_ = "" if v["do"] is None or v["cele_dny"] else (", " + ("asi " if v["sledovane"] else "") + "do " + (_hm(v["do"]) if v["do"].date() == dnes else f"{v['do'].day}. {v['do'].month}. {_hm(v['do'])}"))
        return {"sluzba": v["sluzba"], "tucne": f"{_male(SLUZBY[v['sluzba']][1])}: {v['nadpis']}", "text": f"{kdy_}.{' ' + kde + '.' if kde else ''}"}
    podle: dict[str, list[str]] = {}
    for v in ted:
        podle.setdefault(v["sluzba"], []).append(v["nadpis"])
    casti_ = [f"{_male(SLUZBY[k][1])} ({', '.join(list(dict.fromkeys(m))[:3])}{' a jinde' if len(set(m)) > 3 else ''})" for k, m in podle.items()]
    return {"sluzba": ted[0]["sluzba"], "tucne": ", ".join(casti_), "text": ""}


def _male(s: str) -> str:
    return s[0].lower() + s[1:]
