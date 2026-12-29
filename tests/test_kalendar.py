"""Kalendář (petka.kalendar): what stands in it, the page, own days in the administration."""

import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from petka import config
from petka.kalendar import nastaveni, polozky, rucne, web
from petka.obvody import WHOLE_TOWN
from petka.spolecne.svatky import svatky
from petka.zdroje import formaty
from petka.zdroje.model import Zdroj

ROOT = Path(__file__).resolve().parents[1]
D = dt.date
UT = D(2026, 12, 29)          # a Tuesday


def _p(druh, od, nazev="X", do=None, **kw):
    return polozky.polozka(f"{druh}-{od}", druh, od, nazev, do=do, **kw)


# --- days nobody has to add ----------------------------------------------------------------------------------

def test_public_holidays():
    s = svatky(2027)
    assert len(s) == 13 and s[D(2027, 3, 26)] == "Velký pátek" and s[D(2027, 3, 29)] == "Velikonoční pondělí" and s[D(2027, 11, 17)]


def test_school_holidays_are_whole():
    """Every school year has its days in order, and a week of spring holidays for every district."""
    for rok, r in nastaveni.prazdniny().items():
        a, b = map(int, rok.split("/"))
        dny = [(D.fromisoformat(x), D.fromisoformat(y)) for _, x, y in r["vsude"]]
        assert dny == sorted(dny) and all(x <= y for x, y in dny) and dny[0][0].year == a and dny[-1][1].year == b
        assert len(r["jarni"]) == 78 and r["zdroj"].startswith("https://msmt.gov.cz/")
        for x, y in r["jarni"].values():
            assert (D.fromisoformat(x).weekday(), D.fromisoformat(y) - D.fromisoformat(x)) == (0, dt.timedelta(days=6)) and x[:4] == str(b)
    assert nastaveni.prazdniny()["2026/2027"]["jarni"]["Ústí nad Labem"] == ["2027-02-08", "2027-02-14"]


def _cfg(obec="Ústí nad Labem", **sekce):
    return SimpleNamespace(uzemi=SimpleNamespace(obec=SimpleNamespace(nazev=obec)), sekce={"kalendar": SimpleNamespace(model_extra=sekce)} if sekce else {})


def test_the_district():
    assert nastaveni.okres(_cfg()) == "Ústí nad Labem" and nastaveni.okres(_cfg("Krupka")) is None
    assert nastaveni.okres(_cfg("Krupka", okres="Teplice")) == "Teplice"
    assert nastaveni.chyby(_cfg("Praha", okres="Praha"))[0][0] == "sekce.kalendar.okres" and not nastaveni.chyby(_cfg("Praha", okres="Praha 6 až 10"))
    assert {k for k, _ in nastaveni.chyby(_cfg(kazdorocne=[{"den": "31. 2.", "nazev": "X"}, {"den": "1. 3.", "nazev": "X", "druh": "nic"}]))} == {
        "sekce.kalendar.kazdorocne.0.den", "sekce.kalendar.kazdorocne.1.druh"}


def test_days_that_come_every_year(monkeypatch):
    monkeypatch.setattr(nastaveni, "nacti", lambda: nastaveni.Kalendar(kazdorocne=[{"den": "29. 2.", "nazev": "Přestupný"}, {"den": "31. 3.", "nazev": "Psi", "odkaz": "https://www.x.cz/a"}]))
    r = polozky.kazdorocni(D(2027, 1, 1), D(2028, 12, 31))
    assert [(x["od"], x["druh"]) for x in r] == [(D(2027, 2, 28), "stihnout"), (D(2028, 2, 29), "stihnout"), (D(2027, 3, 31), "stihnout"), (D(2028, 3, 31), "stihnout")]
    assert r[2]["zdroje"] == [("x.cz", "https://www.x.cz/a")]


# --- sources ---------------------------------------------------------------------------------------------------

def _z(druh, mapovani, **kw):
    return Zdroj.model_validate({"id": "z", "nazev": "Z", "druh": druh, "stahovani": {"url": "https://mesto.cz/a", "format": "html"}, "mapovani": mapovani, **kw})


def test_a_list_of_days():
    z = _z("jednani", {"polozky": "li", "od": "."}, doplnit={"titulek": "Zasedání", "text": "Veřejné"})
    r = formaty.records("<ul><li>Domů</li><li><b>1. 2. 2027</b><!-- (<span>ZRUŠENO</span>) --></li><li>1. 3.\u00a02027</li></ul>".encode(), z, "utf-8")
    assert [(x.titulek, x.text, x.plati_od.date()) for x in r] == [("Zasedání", "Veřejné", D(2027, 2, 1)), ("Zasedání", "Veřejné", D(2027, 3, 1))]


def test_a_part_of_a_text():
    z = _z("svoz", {"polozky": "p", "titulek": r"Svoz: {strong =~ ^(?:OBLAST:)?\s*(.+?)\s*Datum}", "od": r"strong =~ Datum svozu:\s*(\d{1,2}\. ?\d{1,2}\. ?\d{4})",
                   "text": r". =~ 20\d\d \w\w\s*(.+)"}, doplnit={"text": "Na webu."})
    r = formaty.records("<p><strong>OBLAST:<br>Klíše - Bukov<br>Datum svozu: 29.&nbsp;9.&nbsp;2026 Út</strong></p><p>Nic</p>"
                        "<p><strong>Střekov<br>Datum svozu: 27. 10. 2026 Út</strong><br>Brná: 15,30</p>".encode(), z, "utf-8")
    assert [(x.titulek, x.text, x.plati_od.date()) for x in r] == [("Svoz: Klíše - Bukov", "Na webu.", D(2026, 9, 29)), ("Svoz: Střekov", "Brná: 15,30", D(2026, 10, 27))]
    with pytest.raises(ValueError, match="neplatný regulární výraz"):
        _z("svoz", {"polozky": "p", "titulek": "strong =~ (", "od": "."})


def test_the_link_to_the_organiser_is_kept():
    z = Zdroj.model_validate({"id": "k", "nazev": "K", "druh": "akce", "stahovani": {"url": "https://mesto.cz/e", "format": "json"},
                              "mapovani": {"polozky": "e[*]", "titulek": "n", "text": "p", "od": "od"}})
    body = {"e": [{"n": "A", "od": "2027-01-01", "p": '<p>hra; více <a rel="x" href="https://divadlo.cz/a?b=1&amp;c=2">zde</a></p>'}, {"n": "Bez dne", "p": "x"}, {"n": "B", "od": "2027-01-01", "p": "text"}]}
    a, b = formaty.records(json.dumps(body).encode(), z)
    assert (a.atributy["odkaz"], a.text) == ("https://divadlo.cz/a?b=1&c=2", "hra; více zde") and "odkaz" not in b.atributy


# --- together ---------------------------------------------------------------------------------------------------

def test_one_thing_on_more_boards_is_one_item():
    r = lambda n, t, z: polozky.polozka(z + t, "stihnout", D(2027, 1, 14), n, text=t, zdroje=[(z, "/" + z)])              # noqa: E731
    out = polozky.spoj([r("Podat návrh na konání místního referenda", "Zastupitelstvo rozhodlo o zrušení městských obvodů", "město"),
                        r("Podání návrhu na místní referendum", "Zastupitelstvo rozhodlo o zrušení čtyř městských obvodů", "Střekov"),
                        r("Podání nabídky na pacht pozemku", "Město nabízí k pachtu pozemek 763 ve Svádově", "Střekov"),
                        r("Podání nabídky na pacht pozemku", "Město nabízí k pachtu pozemek 272 ve Svádově", "Střekov")])
    assert [len(x["zdroje"]) for x in out] == [2, 1, 1]              # two offers of one board stay two
    assert "_k" not in out[0]


def test_a_part_that_fails_leaves_the_others(monkeypatch):
    def spadne(*a):
        raise RuntimeError
    for f in ("z_akci", "z_terminu", "ze_zdroju", "rucni"):
        monkeypatch.setattr(polozky, f, spadne if f == "z_terminu" else lambda *a: [])
        getattr(polozky, f).__name__ = f
    rows, chyba = polozky.polozky(WHOLE_TOWN, UT, D(2027, 1, 4), UT)
    assert chyba and [(r["nazev"][:8], r["od"]) for r in rows] == [("Vánoční ", D(2026, 12, 23)), ("Nový rok", D(2027, 1, 1))]


def test_views():
    v = lambda *a: {k: x for k, x in web.pohled(*a, UT).items()}                      # noqa: E731
    assert (v("", "", "")["od"], v("", "", "")["do"]) == (UT, D(2027, 1, 4)) and v("vikend", "", "")["od"] == D(2027, 1, 1)
    assert v("", "2027-02", "") == {"kdy": "mesic", "od": D(2027, 2, 1), "do": D(2027, 2, 28), "den": None, "mesic": D(2027, 2, 1)}
    assert v("mesic", "", "")["od"] == UT and v("", "", "2027-02-01")["mesic"] == D(2027, 2, 1)
    for divne in (("x", "", ""), ("", "2020-01", ""), ("", "2099-01", ""), ("", "x", ""), ("", "", "2026-01-01"), ("", "", "9999-99-99")):
        assert v(*divne)["od"] == UT
    assert web.druhy_z("akce,nic,volno") == ["akce", "volno"]


def test_the_month():
    rows = [_p("volno", D(2027, 2, 8), do=D(2027, 2, 14)), _p("zasedani", D(2027, 2, 8)), _p("akce", D(2027, 1, 5), do=D(2027, 3, 1)), _p("akce", D(2027, 2, 20))]
    dny = {b["d"].day: b for t in web.mrizka(D(2027, 2, 1), rows, UT) for b in t if b}
    assert len(dny) == 28 and dny[8]["druhy"] == ["volno", "zasedani"] and dny[14]["n"] == 1 and dny[15]["n"] == 0 and dny[20]["druhy"] == ["akce"]
    assert dny[8]["popis"] == "8. února: prázdniny a svátky 1, zasedání 1" and dny[1]["popis"] == "1. února: nic"


def test_the_list():
    rows = [_p("akce", D(2026, 11, 1), "Výstava", do=D(2027, 2, 1)), _p("volno", D(2026, 12, 23), "Prázdniny", do=D(2027, 1, 3)), _p("akce", UT, "Hra"), _p("stihnout", D(2026, 12, 31))]
    probiha, dny = web.seznam(rows, UT, D(2027, 1, 4), UT)
    assert [r["nazev"] for r in probiha] == ["Výstava"] and [(d, [r["nazev"] for r in rr]) for d, rr in dny] == [
        ("Dnes, úterý 29. 12.", ["Prázdniny", "Hra"]), ("Čtvrtek 31. 12.", ["X"])]


def test_items_in_a_calendar_file():
    t = "\r\n".join(web.vevent(_p("stihnout", UT, "Podat návrh", url="/radnice/x", zdroje=[("deska", "https://m.cz/1")]), "https://x.cz", "R"))
    assert "SUMMARY:Poslední den: Podat návrh" in t and "BEGIN:VALARM" in t and "https://x.cz/radnice/x\\nhttps://m.cz/1" in t
    t = "\r\n".join(web.vevent(_p("zasedani", D(2027, 2, 1), cas="15:00"), "https://x.cz", "R"))
    assert "DTSTART:20270201T140000Z" in t and "VALARM" not in t


# --- own days -----------------------------------------------------------------------------------------------------

FORM = {"nazev": " Farmářský  trh ", "druh": "akce", "od": "2027-01-02", "do": "", "cas": "08:00", "text": "", "odkaz": "https://trh.cz", "kazdy_rok": ""}


def test_the_form():
    r = rucne.over(FORM)
    assert (r["nazev"], r["od"], r["do"], r["cas"], r["kazdy_rok"]) == ("Farmářský trh", D(2027, 1, 2), None, "8:00", False)
    assert rucne.over({**FORM, "cas": "00:30"})["cas"] == "00:30"
    for k, v, co in (("nazev", " ", "název"), ("od", "x", "Od"), ("do", "2026-01-01", "Konec"), ("cas", "25:00", "Čas"), ("odkaz", "javascript:alert(1)", "Odkaz"),
                     ("odkaz", "//cizi.cz", "Odkaz"), ("druh", "nic", "druh"), ("nazev", "x" * 161, "160")):
        with pytest.raises(rucne.Chyba, match=co):
            rucne.over({**FORM, k: v})


STRANKY = """
import datetime as dt, json, re, sys
from fastapi.testclient import TestClient
from petka import config, db, nav
from petka.spolecne import cas
from petka.web import admin
from petka.web.app import app
from petka.zdroje import formaty, jobs as zj
db.migrate()
admin.prihlaseny = lambda r, *a, **k: "Test"; admin._own_origin = lambda r: None
dnes = cas.dnes(); za = lambda n: dnes + dt.timedelta(days=n)
z = {x.id: x for x in config.get().zdroje}
with db.connect() as c, c.transaction():
    zj._upsert(c, formaty.records(f"<li>{za(2):%d. %m. %Y}</li>".encode(), z["zm"], "utf-8"), cas.ted())
t = TestClient(app, raise_server_exceptions=False); g = lambda u: t.get(u, follow_redirects=False)
F = dict(nazev="Trh & jarmark", druh="akce", od=str(za(1)), cas="8:00", text="<b>x</b>", odkaz="https://trh.cz/1")
try:
    out = {}
    out["uloz"] = t.post("/admin/kalendar", data=F, follow_redirects=False).status_code
    out["rocne"] = t.post("/admin/kalendar", data={**F, "nazev": "Pouť", "od": str(za(3).replace(year=2020)), "druh": "volno", "odkaz": "", "kazdy_rok": "1"}, follow_redirects=False).status_code
    out["spatne"] = [t.post("/admin/kalendar", data={**F, "nazev": ""}).status_code, "Napište název" in t.post("/admin/kalendar", data={**F, "nazev": ""}).text]
    out["admin"] = g("/admin/kalendar").text
    out["stranka"] = g("/kalendar").text
    out["jen"] = g("/kalendar?druh=zasedani").text
    out["mesic"] = [g(f"/kalendar?mesic={za(40):%Y-%m}").status_code, g("/kalendar?mesic=x&den=y&druh=z&typ=q").status_code]
    out["ics"] = g("/kalendar.ics?druh=zasedani").text; out["ics_vse"] = g("/kalendar.ics").text
    out["stare"] = [g("/akce?kdy=vse&druh=film").headers["location"], g("/akce?kdy=dnes").headers["location"]]
    out["menu"] = 'href="/kalendar" aria-current="true">Kalendář' in out["stranka"]
    uid = re.search(r"upravit=(\\d+)", out["admin"])[1]
    out["uprava"] = "Uložit změny" in g(f"/admin/kalendar?upravit={uid}").text
    out["smaz"] = t.post("/admin/kalendar", data={"id": uid, "co": "smazat"}, follow_redirects=False).headers["location"]
    out["zbylo"] = g("/admin/kalendar").text.count("?upravit=")
finally:
    with db.connect() as c:
        for x in ("kalendar_rucne", "zaznamy"): c.execute(f"DELETE FROM {x}")
        c.commit()
    db.pool().close()
print(json.dumps(out))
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
    cfg["zdroje"] = [{"id": "zm", "nazev": "Termíny ZM", "druh": "jednani", "rozvrh": "5 5 * * 1", "stranka": "https://www.mesto.cz/zm", "stahovani": {"url": "https://www.mesto.cz/zm", "format": "html"},
                      "mapovani": {"polozky": "li", "od": "."}, "doplnit": {"titulek": "Zasedání Zastupitelstva města"}}]
    cfg["sekce"] = {"kalendar": {"kazdorocne": [{"den": "30. 4.", "nazev": "Zaplatit odpad", "odkaz": "https://www.mesto.cz/o"}]}}
    (tmp_path / "portal.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True))
    r = subprocess.run([sys.executable, "-c", STRANKY], cwd=ROOT, capture_output=True, text=True, timeout=120, env={
        **os.environ, "PETKA_CONFIG": str(tmp_path / "portal.yaml"), "DATA_DIR": str(tmp_path), "PYTHONUTF8": "1", "ADMIN_TOKEN": "x" * 20})
    assert r.returncode == 0, r.stderr[-2500:]
    o = json.loads(r.stdout.strip().splitlines()[-1])
    s = o["stranka"]
    assert (o["uloz"], o["rocne"], o["spatne"], o["menu"], o["uprava"]) == (303, 303, [422, True], True, True)
    assert "Zasedání Zastupitelstva města" in s and 'zdroj: <a href="https://www.mesto.cz/zm" rel="noopener">mesto.cz</a>' in s
    assert "Trh &amp; jarmark" in s and "<b>x</b>" not in s and "Pouť" in s and "doplnil Otevřené Ústí" in s and 'role="alert"' not in s
    assert "Zasedání Zastupitelstva města" in o["jen"] and "jarmark" not in o["jen"] and 'href="/kalendar.ics?druh=zasedani"' in o["jen"]
    assert o["mesic"] == [200, 200] and o["ics"].count("BEGIN:VEVENT") == 1 and "Zaplatit odpad" in o["ics_vse"] and "Trh & jarmark" in o["ics_vse"]
    assert o["stare"] == ["/kalendar?druh=akce&kdy=mesic&typ=film", "/kalendar?druh=akce&kdy=dnes"]
    assert "Jarní podle okresu Ústí nad Labem" in o["admin"] and "30. 4. Zaplatit odpad" in o["admin"] and re.search(r"každý rok \d+\. \d+\.", o["admin"])
    assert o["smaz"].endswith("stav=smazano") and o["zbylo"] == 1


def test_the_original_portal_has_no_calendar_in_its_header():
    """Holidays alone are no reason for a page in the menu."""
    from petka import nav
    assert not [z for z in config.get().zdroje if z.druh in ("akce", "jednani", "svoz")] and nav.TEMPLATE_GLOBALS["NAV_KALENDAR"] is None
