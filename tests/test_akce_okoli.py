"""Akce (petka.akce) and Služby u vás (petka.okoli)."""

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from petka import akce, config
from petka.okoli import hodiny, jobs, nastaveni, queries
from petka.spolecne import cas
from petka.spolecne.slova import bez_formy
from petka.zdroje import formaty
from petka.zdroje import jobs as zjobs
from petka.zdroje.model import Zdroj

ROOT = Path(__file__).resolve().parents[1]
PO = dt.date(2026, 12, 28)          # a Monday


# --- sources: today's date, templates, categories ---------------------------------------------------------

KALENDAR = Zdroj.model_validate({"id": "kal", "nazev": "Kalendář", "druh": "akce", "stahovani": {
    "url": "https://mesto.cz/events", "format": "json", "parametry": {"od": "{dnes:%d.%m.%Y}", "iso": "{dnes}", "n": "9"}},
    "mapovani": {"polozky": "events[*]", "klic": "id", "titulek": "nazev", "text": "popis", "url": "https://mesto.cz/akce?id={id}", "od": "od", "do": "do",
                 "lat": "lat", "lon": "lon", "atributy": {"typ": "typ", "druh": "druh", "misto": "kde"}},
    "kategorie": {"sport": ["sportovní"], "divadlo": ["divadlo"]}})


def test_the_calendar_is_asked_from_today(monkeypatch):
    monkeypatch.setattr(cas, "dnes", lambda: PO)
    videno = []
    with httpx.Client(transport=httpx.MockTransport(lambda r: videno.append(dict(r.url.params)) or httpx.Response(200, json={}))) as c:
        zjobs.download(KALENDAR, c)
    assert videno == [{"od": "28.12.2026", "iso": "2026-12-28", "n": "9"}]


def test_an_event_from_json():
    t = int(dt.datetime(2026, 12, 28, 18, tzinfo=dt.UTC).timestamp() * 1000)
    body = json.dumps({"events": [{"id": 7, "nazev": "ZÁPAS", "popis": "<p>volejbal; více <a href='x'>zde</a></p>", "od": t, "do": t, "typ": "sportovní",
                                   "druh": "volejbal", "lat": "50.66N", "lon": "14.06W", "kde": "Klub, z.s."}, {"id": 8, "nazev": "Bez kategorie", "od": t}]})
    a, b = formaty.records(body.encode(), KALENDAR)
    assert (a.klic, a.url, a.lat, a.lon, a.atributy["kategorie"]) == ("7", "https://mesto.cz/akce?id=7", 50.66, -14.06, "sport")
    assert "kategorie" not in b.atributy
    r = akce.radek({**a.__dict__})
    assert (r["cas"], r["text"], r["kategorie"], r["podrobne"], r["misto"], r["vicedenni"]) == ("19:00", "volejbal", "sport", "volejbal", "Klub", False)


def test_a_template_with_a_missing_field_is_nothing():
    assert formaty.get({"a": 1}, "x{a}-{b}") is None and formaty.get({"a": 1, "b": 2}, "x{a}-{b}") == "x1-2"


@pytest.mark.parametrize("s, cekam", [("Divadlo, příspěvková organizace", "Divadlo"), ("Klub Ústí, z.s.", "Klub Ústí"), ("Sál, spolek", "Sál"),
                                      ("Knihovna, příspěvková organizace – lidová část", "Knihovna – lidová část"), ("Spolek přátel", "Spolek přátel"), (None, None)])
def test_names_without_a_legal_form(s, cekam):
    assert bez_formy(s) == cekam


# --- events -----------------------------------------------------------------------------------------------------

def _a(od, do=None, h=19):
    o = dt.datetime.combine(od, dt.time(h), cas.pasmo())
    d = dt.datetime.combine(do, dt.time(h), cas.pasmo()) if do else None
    return {"id": "kal-1", "nazev": "A", "text": None, "od": o, "do": d, "cas": f"{h}:00" if h else None, "vicedenni": bool(do and do > od), "misto": "Sál", "adresa": "Náměstí 1"}


def test_weekends():
    assert akce.vikend(PO) == (dt.date(2027, 1, 1), dt.date(2027, 1, 3))
    assert akce.vikend(dt.date(2027, 1, 2)) == (dt.date(2027, 1, 2), dt.date(2027, 1, 3))          # it has begun: from today
    assert akce.vikend(dt.date(2027, 1, 3)) == (dt.date(2027, 1, 3), dt.date(2027, 1, 3))


def test_long_events_are_apart():
    dlouha, dnes, zitra = _a(dt.date(2026, 11, 1), dt.date(2027, 2, 1)), _a(PO), _a(dt.date(2026, 12, 29))
    probiha, dny = akce.vyber([dlouha, dnes, zitra], *akce.rozsah("dnes", PO), PO)
    assert probiha == [dlouha] and dny == [(PO, [dnes])]
    assert akce.vyber([dlouha, dnes], *akce.rozsah("vse", PO), PO)[1] == [(PO, [dnes])]
    assert akce.den_slovy(PO, PO) == "Dnes, pondělí 28. 12." and akce.den_slovy(dt.date(2027, 1, 1), PO) == "Pátek 1. 1."


def test_the_calendar_file():
    t = akce.ics([_a(PO), _a(dt.date(2026, 11, 1), dt.date(2027, 1, 3)), _a(PO, h=0)], "Akce", "https://x.cz", dt.datetime(2026, 12, 28, tzinfo=dt.UTC))
    assert "DTSTART:20261228T180000Z\r\nDTEND:20261228T200000Z" in t                                    # two hours when the end isn't known
    assert "DTSTART;VALUE=DATE:20261101\r\nDTEND;VALUE=DATE:20270104" in t and "DTSTART;VALUE=DATE:20261228\r\nDTEND;VALUE=DATE:20261229" in t
    assert "LOCATION:Sál\\, Náměstí 1" in t and t.count("BEGIN:VEVENT") == 3


# --- opening hours ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, den, cekam", [
    ("24/7", PO, "nonstop"), ("Mo-Th 07:00-16:00; Fr 07:00-15:00", PO, "7:00–16:00"), ("Mo-Th 07:00-16:00; Fr 07:00-15:00", dt.date(2027, 1, 9), "zavřeno"),
    ("Mo-Fr 08:00-12:00,12:30-17:00", PO, "8:00–12:00, 12:30–17:00"), ("08:00-20:00", PO, "8:00–20:00"),
    ("Mo-Th 10:00-22:00, Fr-Su 10:00-23:00", dt.date(2027, 1, 9), "10:00–23:00"), ("Mo-Fr 09:00-17:00; Sa, Su 10:00-12:00", dt.date(2027, 1, 10), "10:00–12:00"),
    ("Mo-Su 09:00-17:00; We off", dt.date(2026, 12, 30), "zavřeno"), ("Su-Tu 09:00-10:00", PO, "9:00–10:00"),
    ("Mo-Fr 09:00-17:00; PH off", dt.date(2027, 1, 1), "zavřeno"), ("Mo-Su,PH 08:00-20:00", dt.date(2027, 1, 1), "8:00–20:00"),
    ("Mo-Fr 09:00-17:00", dt.date(2027, 1, 1), None),                    # a holiday it says nothing about
    ("Apr-Oct: Mo-Su 09:00-17:00", PO, None), ("sunrise-sunset", PO, None), (None, PO, None)])
def test_opening_hours(text, den, cekam):
    assert hodiny.dnes(text, den) == cekam


def test_easter():
    assert hodiny.svatek(dt.date(2027, 3, 26)) and hodiny.svatek(dt.date(2027, 3, 29)) and not hodiny.svatek(dt.date(2027, 3, 28))


# --- schools ------------------------------------------------------------------------------------------------------

SKOLY = nastaveni.Okoli.model_validate({"skoly": [
    {"nazev": "Základní škola", "vrstvy": [{"stupen": "1. stupeň", "url": "https://gis.cz/1", "skola": "S", "adresa": "A", "web": "W"},
                                           {"stupen": "2. stupeň", "url": "https://gis.cz/2", "skola": "S", "adresa": "A"}]}]})


def _f(kod, cisla, skola, **p):
    return {"properties": {"KOD_ADRES": kod, "ulice": 5, "cisla": cisla, "S": skola, "A": "Školní 1, 40001 Ústí nad Labem", **p}, "geometry": {"coordinates": [14.0, 50.6]}}


def test_pages_of_a_layer():
    def odpoved(r):
        od = int(r.url.params["resultOffset"])
        n = min(2000, 4500 - od)
        return httpx.Response(200, json={"features": [_f(str(od + i), "1", "X") for i in range(n)]})
    with httpx.Client(transport=httpx.MockTransport(odpoved)) as c:
        assert len(jobs.vrstva(c, SKOLY.skoly[0].vrstvy[0])) == 4500
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"error": {"code": 400}}))) as c, pytest.raises(ValueError, match="400"):
        jobs.vrstva(c, SKOLY.skoly[0].vrstvy[0])


def test_rows_of_addresses():
    adresy, skoly = jobs.sestav(SKOLY, {"0.0": [_f("1", "10/2", "ZŠ A", W="javascript:x"), _f("2", "11", "ZŠ A"), _f("3", None, "ZŠ A"), _f(None, "9", "ZŠ A")],
                                        "0.1": [_f("1", "10/2", "ZŠ B")]})
    assert list(adresy) == ["1", "2"] and set(adresy["1"]["skoly"]) == {"0.0", "0.1"} and len(skoly) == 2
    assert all(w is None for _, _, w in skoly.values())


def test_a_house_by_its_number():
    rows = [{"cisla": c} for c in ("80/3", "1466/80", "12a", "300")]
    najdi = lambda s: (queries.najdi(rows, s) or {}).get("cisla")                      # noqa: E731
    assert [najdi(x) for x in ("80", "1466", "1466/80", "12 A", "300", "81", "")] == ["1466/80", "1466/80", "1466/80", "12a", "300", None, None]


def test_mistakes_in_the_configuration_are_named():
    cfg = SimpleNamespace(zdroje=[SimpleNamespace(id="a")], sekce={"okoli": SimpleNamespace(model_extra={"nejbliz": [
        {"nazev": "X", "zdroj": "b"}, {"nazev": "Y"}, {"nazev": "Z", "zdroj": "a"}]})})
    assert [k for k, _ in nastaveni.chyby(cfg)] == ["sekce.okoli.nejbliz.0", "sekce.okoli.nejbliz.1"]
    cfg.sekce["okoli"].model_extra = {"skoly": [{"nazev": "X"}], "preklep": 1}
    assert {k for k, _ in nastaveni.chyby(cfg)} == {"sekce.okoli.skoly.0.vrstvy", "sekce.okoli.preklep"}


# --- the pages, in a town with both --------------------------------------------------------------------------------

STRANKY = """
import datetime as dt, json, sys
from fastapi.testclient import TestClient
from petka import config, db, nav
from petka.beh import scheduler, ulohy
from petka.okoli import jobs, nastaveni
from petka.spolecne import cas
from petka.ulice import streets
from petka.web.app import app
from petka.zdroje import formaty, jobs as zj
db.migrate()
n = nastaveni.nacti()
f = lambda kod, cisla, skola: {"properties": {"KOD_ADRES": kod, "ulice": 5, "cisla": cisla, "S": skola, "A": "Školní 1, 40001 Ústí nad Labem"}, "geometry": {"coordinates": [14.031, 50.661]}}
adresy, skoly = jobs.sestav(n, {"0.0": [f("1", "10/2", "ZŠ První, příspěvková organizace"), f("2", "11/4", "ZŠ Druhá")], "0.1": [f("1", "10/2", "ZŠ První, příspěvková organizace"), f("2", "11/4", "ZŠ Třetí")]})
z = next(x for x in config.get().zdroje if x.id == "kal")
zitra = cas.ted().replace(hour=19, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
ms = lambda t: int(t.timestamp() * 1000)
body = json.dumps({"events": [{"id": 1, "nazev": "Zítřejší koncert", "od": ms(zitra), "druh": "koncert", "kde": "Sál, z.s."},
                              {"id": 2, "nazev": "Dlouhá výstava", "od": ms(zitra - dt.timedelta(days=30)), "do": ms(zitra + dt.timedelta(days=30)), "druh": "výstava"},
                              {"id": 3, "nazev": "Loňský ples", "od": ms(zitra - dt.timedelta(days=300)), "druh": "ples"}]})
with db.connect() as c, c.transaction():
    for s, r in skoly.items(): c.execute("INSERT INTO okoli_skoly VALUES (%s, %s, %s, %s)", (s, *r))
    for k, a in adresy.items(): c.execute("INSERT INTO okoli_adresy (kod, ulice, cisla, lat, lon, skoly) VALUES (%s, %s, %s, %s, %s, %s)", (k, a["ulice"], a["cisla"], a["lat"], a["lon"], json.dumps(a["skoly"])))
    zj._upsert(c, formaty.records(body.encode(), z), cas.ted())
    c.execute("INSERT INTO zaznamy (zdroj, klic, druh, titulek, lat, lon, jednotky, atributy, stav, prvni, zmeneno, videno) VALUES ('zast', '1', 'misto', 'Divadlo', 50.6615, 14.031, '{}', '{\\"linky\\": \\"1 ,2\\", \\"stav\\": \\"2020-05-01\\"}', 'aktivni', now(), now(), now())")
u = {"skolni": streets.Street("skolni", "Školní", 5, {"type": "LineString", "coordinates": [[14.03, 50.66], [14.032, 50.662]]}, 1.0)}
streets.streets = lambda obvod: u
t = TestClient(app, raise_server_exceptions=False)
try:
    out = {p: (r.status_code, r.text) for p in sys.argv[1:] for r in [t.get(p, follow_redirects=False)]}
    nove = scheduler.prvni_behy(scheduler.plan())
    znovu = scheduler.prvni_behy(scheduler.plan())
finally:
    with db.connect() as c:
        for x in ("okoli_adresy", "okoli_skoly", "zaznamy", "beh_pozadavky"): c.execute(f"DELETE FROM {x}")
        c.commit()
    db.pool().close()
print(json.dumps({"stranky": out, "nove": nove, "znovu": znovu, "akce": bool(nav.TEMPLATE_GLOBALS["NAV_AKCE"])}))
"""


def test_the_pages(tmp_path):
    import psycopg
    import yaml

    from petka import db
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError:
        pytest.skip("no local database")
    cfg = yaml.safe_load((ROOT / "config" / "priklady" / "usti.yaml").read_text())
    kal = KALENDAR.model_dump(mode="json", exclude_defaults=True)
    cfg["zdroje"] = [{**kal, "rozvrh": "5 5 * * *", "stahovani": {**kal["stahovani"], "format": "json"}},
                     {"id": "zast", "nazev": "Zastávky", "druh": "misto", "rozvrh": "5 5 1 * *", "stahovani": {"url": "https://x.cz", "format": "json"}, "mapovani": {"titulek": "n"}}]
    cfg["sekce"] = {"okoli": {**SKOLY.model_dump(include={"skoly"}, exclude_none=True), "nejbliz": [{"nazev": "Zastávka", "zdroj": "zast", "text": "linky", "pred_text": "linky ", "stav": "stav"}],
                              "odpad": {"dvory": [{"nazev": "Dvůr daleko", "lat": 50.7, "lon": 14.1}, {"nazev": "Dvůr blízko", "hodiny": "po 8–18", "lat": 50.662, "lon": 14.031}]}}}
    (tmp_path / "portal.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True))
    ul = "/verejny-prostor/ulice/skolni"
    cesty = [ul, ul + "?cp=2", ul + "?cp=11", ul + "?cp=99", "/akce", "/akce?kdy=vse&druh=koncert", "/akce?kdy=dnes", "/akce/kal-1", "/akce/kal-1.ics", "/akce.ics", "/", "/novinky",
             "/radnice/terminy", "/zdroje", "/akce/kal-9", "/akce/nic-1"]
    r = subprocess.run([sys.executable, "-c", STRANKY, *cesty], cwd=ROOT, capture_output=True, text=True, timeout=120, env={
        **os.environ, "PETKA_CONFIG": str(tmp_path / "portal.yaml"), "DATA_DIR": str(tmp_path), "PYTHONUTF8": "1"})
    assert r.returncode == 0, r.stderr[-2500:]
    d = json.loads(r.stdout.strip().splitlines()[-1])
    assert [p for p, (k, _) in d["stranky"].items() if k != 200] == cesty[-2:] and d["akce"]
    s = {p: t for p, (_, t) in d["stranky"].items()}
    assert "Liší se podle čísla domu, v ulici jich je 2" in s[ul]
    # one house: one school when both stages agree, else each stage its own
    assert "ZŠ První<br>Školní 1" in s[ul + "?cp=2"] and "1. stupeň" not in s[ul + "?cp=2"] and "Počítáme od domu Školní 10/2" in s[ul + "?cp=2"]
    assert "Základní škola, 1. stupeň" in s[ul + "?cp=11"] and "ZŠ Třetí" in s[ul + "?cp=11"] and "Číslo 99 v ulici Školní neznáme" in s[ul + "?cp=99"]
    assert "Divadlo · linky 1, 2 (stav 5/2020)" in s[ul] and s[ul].index("Dvůr blízko") < s[ul].index("Dvůr daleko")
    assert "Zítřejší koncert" in s["/akce"] and "Právě probíhá: 1 výstava" in s["/akce"] and "Loňský ples" not in s["/akce?kdy=vse&druh=koncert"] + s["/akce"]
    assert "Zítřejší koncert" not in s["/akce?kdy=dnes"] and "Dlouhá výstava" not in s["/akce?kdy=vse&druh=koncert"] and "Přidat do kalendáře" in s["/akce/kal-1"]
    assert "SUMMARY:Zítřejší koncert" in s["/akce/kal-1.ics"] and "Loňský" not in s["/akce.ics"]
    assert "Kam ve městě" in s["/"] and "Dlouhá výstava" not in s["/"]
    assert "Zítřejší koncert" not in s["/novinky"] + s["/radnice/terminy"] and "nepodařilo stáhnout" not in s["/novinky"]
    assert "https://gis.cz/2" in s["/zdroje"] and '<a href="/akce">Akce</a>' in s["/zdroje"].split("Kalendář", 1)[1][:900]
    assert set(d["nove"]) == {"zdroj-kal", "zdroj-zast", "okoli", "zastupitele"} and d["znovu"] == []          # asked for once


def test_no_calendar_no_page():
    from petka import nav
    assert not [z for z in config.get().zdroje if z.druh == "akce"] and nav.TEMPLATE_GLOBALS["NAV_AKCE"] is None
