"""What stands in the calendar (/kalendar, docs/ZLEPSENI.md, 49): one list of items from everything the portal knows by its day.

An item: {id, druh (nastaveni.DRUHY), od, do (None: one day), cas, nazev, text, kde, podrobne, url (its page here, else the
original), zdroje [(label, url)] – the original first –, vstupenky}. Each part is read on its own: one that fails
leaves the others in place."""

import datetime as dt
import logging
import re
from urllib.parse import urlparse

from .. import akce, config, db, terminy
from ..obvody import ObvodFilter, TOWN_UNIT
from ..spolecne import cas
from ..spolecne.slova import fold
from ..spolecne.svatky import svatky
from . import nastaveni, rucne

log = logging.getLogger(__name__)
ZE_ZDROJU = {"jednani": "zasedani", "svoz": "odpad"}          # kinds of records -> kinds of items; `akce` has petka.akce
PORADI = {k: i for i, k in enumerate(("volno", "zasedani", "stihnout", "odpad", "vypadky", "zmeny", "akce"))}
ZAKON = "https://www.zakonyprolidi.cz/cs/2000-245"


def domena(url: str | None) -> str:
    return urlparse(url or "").netloc.removeprefix("www.") or "web"


def polozka(id: str, druh: str, od: dt.date, nazev: str, **kw) -> dict:
    return {"do": None, "cas": None, "text": None, "kde": None, "podrobne": None, "url": None, "zdroje": [], "vstupenky": None, **kw,
            "id": id, "druh": druh, "od": od, "nazev": nazev}


# --- the parts -----------------------------------------------------------------------------------------------

def z_akci(obvod: ObvodFilter, dnes: dt.date) -> list[dict]:
    nazvy = {z.id: z.nazev for z in config.get().zdroje}
    out = []
    for a in akce.akce(obvod, dnes):
        zdroje = [(domena(a["web"]), a["web"])] if a["web"] else []
        if a["url"] and domena(a["url"]) not in {n for n, _ in zdroje}:
            zdroje.append((nazvy.get(a["zdroj"], domena(a["url"])), a["url"]))
        out.append(polozka(a["id"], "akce", a["od"].date(), a["nazev"], do=a["do"].date() if a["vicedenni"] else None, cas=a["cas"], text=a["text"],
                           kde=a["misto"] or a["adresa"], podrobne=a["podrobne"] or a["kategorie"], typ=a["kategorie"], url=f"/akce/{a['id']}",
                           zdroje=zdroje, poradatel=bool(a["web"]), vstupenky=a["vstupenky"], akce=a))
    return out


def _kmeny(s: str) -> set[str]:
    return {w[:5] for w in re.findall(r"\w+", fold(s)) if len(w) > 3}


def spoj(rows: list[dict]) -> list[dict]:
    """The same thing posted on more boards once, with every place that posted it. Only across boards: two
    offers of one office on one day are two offers."""
    out: list[dict] = []
    for r in rows:
        k = _kmeny(f"{r['nazev']} {r['text'] or ''}")
        jinde = next((o for o in out if o["od"] == r["od"] and o["druh"] == r["druh"] and not {n for n, _ in o["zdroje"]} & {n for n, _ in r["zdroje"]}
                      and len(k & o["_k"]) >= .5 * min(len(k), len(o["_k"])) and len(k & o["_k"]) >= 4), None)
        if jinde:
            jinde["zdroje"] += r["zdroje"]
        else:
            out.append({**r, "_k": k, "zdroje": list(r["zdroje"])})
    return [{k: v for k, v in r.items() if k != "_k"} for r in out]


def z_terminu(obvod: ObvodFilter, dnes: dt.date) -> list[dict]:
    stihnout, deje = terminy.terminy(obvod, dnes)
    zdroj = lambda r: [(r["zdroj"], r.get("puvod") or r["url"])]                            # noqa: E731
    out = [polozka(r["id"], "stihnout", r["den"], r["co"], text=r["nazev"], kde=r["kde"], url=r["url"], zdroje=zdroj(r), termin=r) for r in stihnout]
    out += [polozka(r["id"], "zasedani" if r.get("skupina") == "jednani" else "zmeny", r["den"], r["nazev"], kde=r["kde"], podrobne=r["co"], url=r["url"],
                    zdroje=zdroj(r)) for r in deje]
    return spoj(out)


def ze_zdroju(obvod: ObvodFilter, dnes: dt.date) -> list[dict]:
    zdroje = {z.id: z for z in config.get().zdroje if z.zapnuto and z.druh in ZE_ZDROJU}
    if not zdroje:
        return []
    kde, args = "", [list(zdroje), dnes, dnes]
    if not obvod.whole_town:
        kde = "AND (jednotky = '{}' OR jednotky && %s)"
        args.append(list(obvod.ids))
    with db.pool().connection() as conn:
        rows = conn.execute(f"""SELECT zdroj, klic, titulek, text, url, plati_od, plati_do, adresa FROM zaznamy WHERE stav = 'aktivni' AND zdroj = ANY(%s)
                                AND ((plati_od AT TIME ZONE 'Europe/Prague')::date >= %s OR (plati_do AT TIME ZONE 'Europe/Prague')::date >= %s) {kde}
                                ORDER BY plati_od, titulek""", args).fetchall()
    out = []
    for r in rows:
        z, od = zdroje[r["zdroj"]], cas.mistni(r["plati_od"])
        do = cas.mistni(r["plati_do"]).date() if r["plati_do"] else None
        url = r["url"] or z.stranka or z.stahovani.url
        out.append(polozka(f"{r['zdroj']}-{r['klic']}", ZE_ZDROJU[z.druh], od.date(), r["titulek"], do=do if do and do > od.date() else None,
                           cas=od.strftime("%-H:%M") if (od.hour, od.minute) != (0, 0) else None, text=r["text"] if r["text"] != r["titulek"] else None, kde=r["adresa"],
                           url=url, zdroje=[(domena(url), url)]))
    return out


def z_vypadku(obvod: ObvodFilter, dnes: dt.date) -> list[dict]:
    """Water, power and heating that is or will be off (petka.vypadky)."""
    from ..sections import enabled
    from ..vypadky import polozky as v
    from ..vypadky.nastaveni import SLUZBY
    if not enabled("vypadky"):
        return []
    out = []
    for r in v.polozky(obvod, obvod.ids[0] if len(obvod.ids) == 1 else TOWN_UNIT.id):
        if r["stav"] == "po":
            continue
        cas_ = lambda t: f"{t.hour}:{t.minute:02d}"                                          # noqa: E731
        ulice = ", ".join(n for n, _ in r["ulice"])
        konec = r["do"] if r["do"] and r["do"].date() > r["od"].date() else None
        casy = not r["cele_dny"]
        out.append(polozka(f"vypadek-{r['id']}", "vypadky", r["od"].date(), f"{SLUZBY[r['sluzba']][2]}: {r['nadpis']}", do=konec.date() if konec else None,
                           cas=cas_(r["od"]) if casy else None, cas_do=cas_(r["do"]) if casy and r["do"] and not konec else None,
                           text=", ".join(x for x in (f"do {cas_(r['do'])}" if casy and r["do"] and not konec else None, ulice if ulice != r["nadpis"] else None, r["poznamka"]) if x) or None, kde=ulice or None,
                           podrobne=SLUZBY[r["sluzba"]][0].lower(), url=f"/verejny-prostor/vypadky#v-{r['id']}", zdroje=r["zdroje"], pokryva=r["zdroje"]))
    return out


def volno(od: dt.date, do: dt.date) -> list[dict]:
    """Public holidays, and school holidays with the week of the town's district."""
    out = [polozka(f"svatek-{d}", "volno", d, n, text="Státem uznaný svátek, den pracovního klidu", podrobne="svátek", zdroje=[("zákon č. 245/2000 Sb.", ZAKON)])
           for rok in range(od.year, do.year + 1) for d, n in svatky(rok).items()]
    okres = nastaveni.okres()
    for r in nastaveni.prazdniny().values():
        dny = [(n, a, b, None) for n, a, b in r["vsude"]]
        if okres in r["jarni"]:
            dny.append(("Jarní prázdniny", *r["jarni"][okres], f"Školy v okrese {okres}"))
        out += [polozka(f"prazdniny-{a}", "volno", dt.date.fromisoformat(a), n, do=dt.date.fromisoformat(b) if b != a else None, text=text, podrobne="prázdniny",
                        zdroje=[("Ministerstvo školství", r["zdroj"])]) for n, a, b, text in dny]
    return out


def _v_roce(d: dt.date, rok: int) -> dt.date:
    try:
        return d.replace(year=rok)
    except ValueError:                    # 29. 2.
        return dt.date(rok, 2, 28)


def kazdorocni(od: dt.date, do: dt.date) -> list[dict]:
    out = []
    for i, k in enumerate(nastaveni.nacti().kazdorocne):
        d, m = nastaveni.den_mesic(k.den)
        out += [polozka(f"rok-{i}-{rok}", k.druh, _v_roce(dt.date(2024, m, d), rok), k.nazev, text=k.text, url=k.odkaz,
                        zdroje=[(domena(k.odkaz), k.odkaz)] if k.odkaz else []) for rok in range(od.year, do.year + 1)]
    return out


def rucni(od: dt.date, do: dt.date) -> list[dict]:
    out = []
    for r in rucne.vse():
        for rok in range(od.year - 1, do.year + 1) if r["kazdy_rok"] else [r["od"].year]:
            a = _v_roce(r["od"], rok)
            out.append(polozka(f"rucne-{r['id']}-{a}", r["druh"], a, r["nazev"], do=a + (r["do"] - r["od"]) if r["do"] else None, cas=r["cas"], text=r["text"],
                               url=r["odkaz"], zdroje=[(domena(r["odkaz"]) if r["odkaz"].startswith("http") else "podrobnosti", r["odkaz"])] if r["odkaz"] else
                               [(f"doplnil {config.get().portal.nazev}", None)]))
    return out


# --- together --------------------------------------------------------------------------------------------------

def polozky(obvod: ObvodFilter, od: dt.date, do: dt.date, dnes: dt.date | None = None) -> tuple[list[dict], bool]:
    """(items that touch the days from `od` to `do`, by their day, whether a part could not be read)."""
    dnes, out, chyba = dnes or cas.dnes(), [], False
    for cast, args in ((z_akci, (obvod, dnes)), (z_terminu, (obvod, dnes)), (z_vypadku, (obvod, dnes)), (ze_zdroju, (obvod, dnes)), (volno, (od, do)), (kazdorocni, (od, do)), (rucni, (od, do))):
        try:
            out += cast(*args)
        except Exception:
            log.exception("kalendář: %s", cast.__name__)
            chyba = True
    jinak = {u for p in out for _, u in p.get("pokryva", ())}          # a cut of the board is there once, by its hours
    out = [p for p in out if not (p["druh"] == "zmeny" and p["url"] in jinak)]
    out = [p for p in out if p["od"] <= do and (p["do"] or p["od"]) >= od]
    hodina = lambda p: tuple(map(int, p["cas"].split(":"))) if p["cas"] else (-1, 0)             # noqa: E731
    return sorted(out, key=lambda p: (p["od"], PORADI[p["druh"]], hodina(p), p["nazev"])), chyba
