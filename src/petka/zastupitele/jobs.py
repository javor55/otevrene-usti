"""Downloading and storing who sits in the organs and how they vote (`organy[].clenove`).

    data/zastupitele/slozeni-<organ>.json    the members' page and the committees, as read last
    data/zastupitele/ucast-<organ>.txt       text of the attendance table
    data/zastupitele/hlasovani/<id>.txt      text of each meeting's votes
    data/zastupitele/index-<organ>.json      the meetings: document, its fingerprint, video

The files are the truth, the database is rebuilt from them in one transaction. Every source on its
own: what doesn't download or looks broken keeps its last good file and is reported.
"""

import datetime as dt
import hashlib
import json
import logging
import subprocess
from urllib.parse import urljoin

import httpx

from .. import config, db
from ..usneseni import store
from ..usneseni.pipeline import _short, pdf_text
from ..usneseni.scrape import client
from ..usneseni.text import fold, strip_titles
from . import cteni

log = logging.getLogger(__name__)
DATA = store.DATA.parent / "zastupitele"
ZNOVU = 2               # the newest documents are read again every time: the town corrects them


def organy() -> list:
    return [o for o in config.get().organy if o.clenove]


def _nacti(p, jinak):
    return json.loads(p.read_text()) if p.exists() else jinak


def _uloz(p, data) -> None:
    store._write(p, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _strom(http, url: str):
    import lxml.html
    r = http.get(url)
    r.raise_for_status()
    return lxml.html.document_fromstring(r.content, parser=lxml.html.HTMLParser(encoding=r.charset_encoding))


def _pdf(http, url: str) -> bytes:
    r = http.get(url)
    r.raise_for_status()
    if not r.content.startswith(b"%PDF"):
        raise ValueError(f"{url} není PDF")
    return r.content


# --- download ------------------------------------------------------------------------------------

def _slozeni(http, o) -> str | None:
    """The members and committees; returns what a person should look at."""
    c, stare = o.clenove, _nacti(DATA / f"slozeni-{o.id}.json", {})
    lide = cteni.slozeni(_strom(http, c.stranka), c.skupina, c.jmeno)
    if len(lide) * 2 < o.mandatu:
        raise ValueError(f"na stránce je jen {len(lide)} jmen z {o.mandatu}; nejspíš se změnila")
    vybory = stare.get("vybory", [])
    if c.vybory:
        strom, vybory = _strom(http, c.vybory.stranka), []
        for a in strom.cssselect(c.vybory.odkazy):
            url = urljoin(c.vybory.stranka, a.get("href") or "")
            vybory.append({"nazev": " ".join(a.text_content().split()), "url": url,
                           "lide": cteni.vybor(_strom(http, url), c.vybory.radky)})
    _uloz(DATA / f"slozeni-{o.id}.json", {"lide": lide, "vybory": vybory})
    if len(lide) != o.mandatu and len(lide) != len(stare.get("lide", [])):
        return f"{o.nazev}: na stránce je {len(lide)} členů, v konfiguraci {o.mandatu}"
    return None


def _odkazy(http, d) -> dict[str, dict]:
    """{"2026-06-15": {cislo, url}} of a configured list of links (documents or videos)."""
    from ..usneseni.scrape import parse_title
    out = {}
    for url in d.stranky:
        for a in _strom(http, url).cssselect(d.odkazy):
            i = parse_title(" ".join(a.text_content().split()), d.vzor)
            if i and a.get("href"):
                out.setdefault(i["date"].isoformat(), {"cislo": i["number"], "url": urljoin(url, a.get("href"))})
    if not out:
        raise ValueError(f"na {', '.join(d.stranky)} není žádný odkaz podle vzoru; změnila se stránka?")
    return out


def _hlasovani(http, o, chyby: list[str]) -> tuple[list[str], list[str]]:
    """New and changed documents; (ids, what a person should look at)."""
    p, nove, pozor = DATA / f"index-{o.id}.json", [], []
    index = _nacti(p, {})
    odkazy = _odkazy(http, o.clenove.hlasovani)
    posledni = sorted(odkazy)[-ZNOVU:]
    for den, v in sorted(odkazy.items()):
        zid = f"{o.id}-{den}-{v['cislo']}"
        zname, f = index.get(den, {}), DATA / "hlasovani" / f"{zid}.txt"
        if f.exists() and zname.get("url") == v["url"] and den not in posledni:
            continue
        try:
            pdf = _pdf(http, v["url"])
            otisk = hashlib.sha256(pdf).hexdigest()
            if otisk == zname.get("sha256") and f.exists():
                continue
            text = pdf_text(pdf)
            dok = cteni.hlasovani(text)          # an unknown shape is not stored
        except (httpx.HTTPError, subprocess.CalledProcessError, ValueError) as e:
            chyby.append(f"{o.nazev}, jednání {den}: hlasování nejde načíst ({_short(e)})")
            continue
        if n := sum(not h.sedi for h in dok.hlasovani):
            pozor.append(f"{o.nazev}, jednání {den}: u {n} hlasování nesedí jména se součty, web je neukáže")
        store._write(f, text)
        index[den] = {**zname, "id": zid, "cislo": v["cislo"], "url": v["url"], "sha256": otisk}
        nove.append(zid)
        _uloz(p, index)
    return nove, pozor


def stahnout() -> dict:
    """Everything new into the data directory: {nove, pozor, chyby}."""
    nove, pozor, chyby = [], [], []

    def zkus(co, fn, *a):
        try:
            return fn(*a)
        except (httpx.HTTPError, subprocess.CalledProcessError, ValueError) as e:
            log.warning("%s: %s", co, e)
            chyby.append(f"{co}: {_short(e)}")
            return None

    with client() as http:
        for o in organy():
            c = o.clenove
            if p := zkus(f"{o.nazev}, složení", _slozeni, http, o):
                pozor.append(p)
            if c.ucast and (pdf := zkus(f"{o.nazev}, účast", _pdf, http, c.ucast)):
                text = pdf_text(pdf)
                if cteni.ucast(text):
                    store._write(DATA / f"ucast-{o.id}.txt", text)
                else:
                    chyby.append(f"{o.nazev}, účast: v tabulce nejsou žádná jména")
            if c.hlasovani and (r := zkus(f"{o.nazev}, hlasování", _hlasovani, http, o, chyby)):
                nove += r[0]
                pozor += r[1]
            if c.videa and (v := zkus(f"{o.nazev}, videa", _odkazy, http, c.videa)):
                _uloz(DATA / f"videa-{o.id}.json", {d: x["url"] for d, x in v.items()})
    return {"nove": nove, "pozor": pozor, "chyby": chyby}


# --- the database ---------------------------------------------------------------------------------

class _Lide:
    """People by the words of their names, whatever order and titles a document uses."""

    def __init__(self):
        self.podle: dict[frozenset, str] = {}
        self.jmeno: dict[str, str] = {}
        self.stejne: dict[frozenset, frozenset] = {}

    def prejmenovani(self, jmena: dict[str, str]) -> None:
        self.stejne.update({cteni.klic(a): cteni.klic(b) for a, b in jmena.items()})

    def osoba(self, jmeno: str, prijmeni_prvni: bool = False) -> str:
        k = cteni.klic(jmeno)
        nynejsi = self.stejne.get(k, k)
        if nynejsi not in self.podle:
            cele = cteni.prevrat(jmeno) if prijmeni_prvni else jmeno
            oid = cteni.osoba_id(cele)
            if oid in self.jmeno:                 # the same words in another shape would be the same key
                oid = f"{oid}-{len(self.jmeno)}"
            self.podle[nynejsi] = oid
            self.jmeno[oid] = " ".join(cele.split())
        return self.podle[nynejsi]


def _razeni(jmeno: str) -> str:
    casti = [p for p in strip_titles(jmeno) if fold(p) != "et"]
    return fold(" ".join([*casti[1:], casti[0]])) if casti else fold(jmeno)


def _ted(znama: set[str], dnes: dt.date) -> str:
    """The term of the members' page. After an election it shows the outgoing members until the new
    organ meets: the new term starts with its first document, at the latest after two months."""
    t = cteni.obdobi(dnes)
    if znama and t not in znama and cteni.obdobi(dnes - dt.timedelta(days=60)) != t:
        return max(znama)
    return t


def sestavit() -> dict:
    """The rows of every table from the files (no database)."""
    lide = _Lide()
    mandaty: dict[tuple, dict] = {}
    vybory, zasedani, hlasovani, hlasy = [], [], [], []
    orgs = organy()
    for o in orgs:
        lide.prejmenovani(o.clenove.jmena)
    # the official names first: the voting system writes „Novák Jan“
    slozeni = {o.id: _nacti(DATA / f"slozeni-{o.id}.json", {}) for o in orgs}
    for s in slozeni.values():
        for x in s.get("lide", []):
            lide.osoba(x["jmeno"])
    ucasti = {o.id: cteni.ucast(p.read_text()) if (p := DATA / f"ucast-{o.id}.txt").exists() else {} for o in orgs}

    dokumenty = {o.id: [(den, v, cteni.obdobi(dt.date.fromisoformat(den), v["cislo"]),
                         cteni.hlasovani((DATA / "hlasovani" / f"{v['id']}.txt").read_text()))
                        for den, v in sorted(_nacti(DATA / f"index-{o.id}.json", {}).items())] for o in orgs}
    ted = _ted({t for ds in dokumenty.values() for _, _, t, _ in ds} | {t for u in ucasti.values() for t in u}, dt.date.today())
    # terms with votes and the present one; an attendance table alone (Ústí has them since 2006) is no term here
    obdobi = {ted} | {t for ds in dokumenty.values() for _, _, t, _ in ds}

    for o in orgs:
        nazev = lambda s: o.clenove.nazvy.get(s, s)          # noqa: E731, B023
        videa = _nacti(DATA / f"videa-{o.id}.json", {})
        for t in sorted(set(ucasti[o.id]) & obdobi, reverse=True):
            for i, (j, (jednani, byl)) in enumerate(ucasti[o.id][t].items()):
                mandaty[(lide.osoba(j), o.id, t)] = {"skupina": None, "poradi": 100 + i, "soucasny": False, "jednani": jednani, "ucast": byl}
        for den, v, t, dok in dokumenty[o.id]:
            zasedani.append({"id": v["id"], "organ": o.id, "obdobi": t, "cislo": v["cislo"], "datum": den, "url": v["url"],
                             "video": videa.get(den), "poznamka": dok.poznamka, "vynechano": sum(not h.sedi for h in dok.hlasovani)})
            for h in dok.hlasovani:
                if not h.sedi:
                    continue
                hid = f"{v['id']}-{h.poradi}"
                hlasovani.append({"id": hid, "zasedani": v["id"], "poradi": h.poradi, "bod": h.bod, "nazev": h.nazev[:1].upper() + h.nazev[1:],
                                  "navrh": h.navrh, "prijato": h.prijato, "procedurni": h.procedurni, "pro": h.soucty[0],
                                  "proti": h.soucty[1], "zdrzel": h.soucty[2], "hledani": fold(f"{h.nazev} {h.navrh or ''}")})
                for j, klub, hlas in h.hlasy:
                    oid = lide.osoba(j, dok.prijmeni_prvni)
                    m = mandaty.setdefault((oid, o.id, t), {"skupina": None, "poradi": 500, "soucasny": False, "jednani": None, "ucast": None})
                    m["skupina"] = nazev(klub)                 # the last one: people change clubs
                    hlasy.append((hid, oid, nazev(klub), hlas))
        for i, x in enumerate(slozeni[o.id].get("lide", [])):
            m = mandaty.setdefault((lide.osoba(x["jmeno"]), o.id, ted), {"jednani": None, "ucast": None})
            m.update(skupina=nazev(x["skupina"]), nadpis=x["skupina"], poradi=i, soucasny=True)
        clen = {oid for (oid, org, t), m in mandaty.items() if m["soucasny"]}
        for v in slozeni[o.id].get("vybory", []):              # committees also have members from outside the council
            vybory += [(oid, o.id, v["nazev"], x["funkce"], v["url"]) for x in v["lide"] if (oid := lide.podle.get(cteni.klic(x["jmeno"]))) in clen]
    return {"osoby": [(i, j, _razeni(j)) for i, j in lide.jmeno.items()], "mandaty": mandaty, "vybory": vybory,
            "zasedani": zasedani, "hlasovani": hlasovani, "hlasy": hlasy}


def nahrat() -> dict:
    """The database from the files, all at once: readers see the old state until it is done."""
    d = sestavit()
    with db.connect() as conn, conn.transaction():
        for t in ("zast_hlasy", "zast_hlasovani", "zast_zasedani", "zast_vybory", "zast_mandaty", "zast_osoby"):
            conn.execute(f"DELETE FROM {t}")
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO zast_osoby (id, jmeno, razeni) VALUES (%s, %s, %s)", d["osoby"])
            cur.executemany("""INSERT INTO zast_mandaty (osoba, organ, obdobi, skupina, nadpis, poradi, soucasny, jednani, ucast)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            [(*k, m["skupina"], m.get("nadpis"), m["poradi"], m["soucasny"], m["jednani"], m["ucast"]) for k, m in d["mandaty"].items()])
            cur.executemany("INSERT INTO zast_vybory (osoba, organ, vybor, funkce, url) VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING", d["vybory"])
            cur.executemany("""INSERT INTO zast_zasedani (id, organ, obdobi, cislo, datum, url, video, poznamka, vynechano)
                               VALUES (%(id)s, %(organ)s, %(obdobi)s, %(cislo)s, %(datum)s, %(url)s, %(video)s, %(poznamka)s, %(vynechano)s)""", d["zasedani"])
            cur.executemany("""INSERT INTO zast_hlasovani (id, zasedani, poradi, bod, nazev, navrh, prijato, procedurni, pro, proti, zdrzel, hledani)
                               VALUES (%(id)s, %(zasedani)s, %(poradi)s, %(bod)s, %(nazev)s, %(navrh)s, %(prijato)s, %(procedurni)s, %(pro)s,
                                       %(proti)s, %(zdrzel)s, %(hledani)s)""", d["hlasovani"])
            with cur.copy("COPY zast_hlasy (hlasovani, osoba, klub, hlas) FROM STDIN") as c:
                for r in d["hlasy"]:
                    c.write_row(r)
    return {"osob": len(d["osoby"]), "jednani": len(d["zasedani"]), "hlasovani": len(d["hlasovani"])}


def update() -> dict:
    from ..beh import current
    db.migrate()
    r = stahnout()
    n = nahrat()
    b = current()
    b.souhrn(f"{n['osob']} osob, {n['jednani']} jednání, {n['hlasovani']} hlasování" + (f"; nová jednání: {len(r['nove'])}" if r["nove"] else ""))
    for x in r["pozor"]:
        b.pozornost(x)
    for x in r["chyby"]:
        b.chyba(x)
    return {**n, **r}


def bootstrap() -> None:
    """Nothing is downloaded at start (docs/ZLEPSENI.md, 39): an empty page asks the scheduler for the task."""
    from ..beh import pozadavky
    with db.connect() as conn:
        prazdno = conn.execute("SELECT NOT EXISTS (SELECT 1 FROM zast_osoby) AS p").fetchone()["p"]
    if prazdno:
        pozadavky.pridat("zastupitele", "první spuštění")
