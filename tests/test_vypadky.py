"""Výpadky a odstávky (petka.vypadky): the texts are from the waterworks' pages and the board of Ústí nad Labem."""

import datetime as dt
from types import SimpleNamespace

import httpx
import pytest

from petka import config
from petka.spolecne import cas
from petka.usneseni.text import slug
from petka.vypadky import nastaveni, polozky as p
from petka.zdroje import formaty, jobs
from petka.zdroje.model import Zdroj

JMENA = {n: slug(n) for n in ("Drážďanská", "Jungmannova", "Křižíkova", "Na Náspu", "U Cukrovaru", "Zolova", "Školní", "Masarykova", "Vojnovičova",
                                                  "Kapitána Jaroše", "Koperníkova", "Průchodní", "Moskevská", "Žižkova", "Za Tratí", "5. května", "Tichá")}
CASTI = {"strekov": "Střekov", "bukov": "Bukov", "svadov": "Svádov", "vseborice": "Všebořice", "severni terasa": "Severní Terasa", "usti nad labem-centrum": "Centrum"}


def t(d, h=0, m=0):
    return cas.mistni(dt.datetime(2026, 12, d, h, m))


def oznameni(nid="deska-mesto-1", title="Oznámení ČEZ č. 110061137524", where="Bukov (Kapitána Jaroše, Masarykova, Návětrná, Školní, Vojnovičova)", od="2027-01-12", do=None,
             text="12. 1. 2027 od 8:00 do 10:00", affects="Obyvatelé a firmy v dotčených domech", headline="12. 1. 2027 nepůjde proud na Bukově", cislo="110061137524"):
    return {"id": nid, "board": "deska", "title": title, "kind": "energie", "url": "https://x", "digest": {
        "cluster": "energie", "headline": headline, "summary": "Kvůli pracím nepůjde elektřina.", "where": where, "period": {"from": od, "to": do or od, "text": text},
        "affects": affects, "facts": [{"label": "Číslo odstávky", "value": cislo}]}}


@pytest.mark.parametrize("text, vsechny, ocekavano", [
    ("v ulicích Drážďanská, Jungmannova, Křižíkova, Na Náspu, U Cukrovaru, Zolova", True, ["Drážďanská", "Jungmannova", "Křižíkova", "Na Náspu", "U Cukrovaru", "Zolova"]),
    ("v ulici Sídliště č. p. 635, 636, 637", True, ["Sídliště"]), ("v ulicích Moskevská 800, 801, Žižkova 892, 802", True, ["Moskevská", "Žižkova"]),
    ("Bukov (Kapitána Jaroše, Masarykova, Školní)", False, ["Kapitána Jaroše", "Masarykova", "Školní"]), ("Koperníkova a Průchodní, Střekov", False, ["Koperníkova", "Průchodní"]),
    ("Moskevská 52, 54, Ústí nad Labem", False, ["Moskevská"]), ("5. května 12", False, ["5. května"]), ("č.p. viz příloha.", True, []), (None, True, [])])
def test_streets_of_a_list(text, vsechny, ocekavano):
    assert [n for n, _ in p.ulice_v(text, JMENA, frozenset(CASTI), vsechny)] == ocekavano


def test_a_street_ruian_does_not_know_has_no_link():
    assert p.ulice_v("ul. Alešova, Zolova", JMENA, vsechny=True) == [("Alešova", None), ("Zolova", "zolova")]


@pytest.mark.parametrize("text, ocekavano", [
    ("12. 1. 2027 od 8:00 do 10:00 hodin", (8, 0, 10, 0)), ("15. 1. 2027 (8:30–15:30)", (8, 30, 15, 30)), ("7. 1. od 12.30 hod. do 14.30 hod.", (12, 30, 14, 30)),
    ("12. 1. od 8:00 do 10:00, 13. 1. od 9:00 do 11:00", None), ("od 12. 1. do 15. 1. 2027", None), (None, None)])
def test_hours(text, ocekavano):
    h = p.hodiny(text)
    assert (h and (h[0].hour, h[0].minute, h[1].hour, h[1].minute)) == ocekavano


@pytest.mark.parametrize("text, sluzba", [("přerušení dodávky elektrické energie", "elektrina"), ("Oznámení ČEZ č. 1", "elektrina"), ("nepoteče voda v ulici", "voda"),
                                          ("přerušení dodávky plynu", "plyn"), ("odstávka tepla a teplé vody", "teplo"), ("Vodafone omezí provoz", "jine")])
def test_which_service(text, sluzba):
    assert p.sluzba_z(text) == sluzba


def test_a_notice_of_the_board():
    v = p.z_oznameni(oznameni(), JMENA, CASTI)
    assert (v["sluzba"], v["cast"], v["cele_dny"], v["od"].hour, v["do"].hour, v["domy"]) == ("elektrina", "Bukov", False, 8, 10, None)
    assert [n for n, _ in v["ulice"]] == ["Kapitána Jaroše", "Masarykova", "Školní", "Vojnovičova"]
    v = p.z_oznameni(oznameni(where="Moskevská 52, 54, Ústí nad Labem", affects="Obyvatelé v domech č. o. 52 a 54"), JMENA, CASTI)
    assert v["cast"] is None and v["domy"] == "Obyvatelé v domech č. o. 52 a 54"
    assert p.z_oznameni(oznameni(headline="Odstávka 12. 1. se ruší, zrušeno"), JMENA, CASTI) is None


def test_a_notice_not_rewritten_yet_has_its_day_from_the_title():
    n = {"id": "x", "board": "deska", "title": "EÚD - Oznámení o přerušení dodávky elektrické energie dne 14. 1. 2027 v části obce Střekov", "digest": None}
    v = p.z_oznameni(n, JMENA, CASTI)
    assert v["od"].date() == dt.date(2027, 1, 14) and v["cele_dny"] and v["cast"] == "Střekov" and v["poznamka"] == "Ulice a čas jsou v oznámení."
    assert p.z_oznameni({**n, "title": "Oznámení ČEZ č. 1"}, JMENA, CASTI) is None


def test_the_same_cut_on_two_boards_is_once():
    a = p.z_oznameni(oznameni("a", "Oznámení", where="Žižkova 31", cislo="110061133875"), JMENA, CASTI)
    b = p.z_oznameni(oznameni("b", "Oznámení", where="Žižkova 31, Ústí nad Labem-centrum", cislo="110061133875"), JMENA, CASTI)
    c = p.z_oznameni(oznameni("c", "Oznámení", where="Tichá, Všebořice", cislo="110061132422"), JMENA, CASTI)
    rows = p.spoj([a, b, c])
    assert len(rows) == 2 and len(rows[0]["zdroje"]) == 2 and rows[0]["cast"] == "Centrum"


ZAZNAM = {"zdroj": "voda", "klic": "7531", "titulek": "Havárie vody: Krásné Březno", "text": None, "url": "https://voda.cz/7531", "zverejneno": t(29, 9, 18), "plati_od": t(29, 9),
          "plati_do": t(29, 13), "adresa": "v ulicích Drážďanská, Zolova - č.p. viz příloha.", "atributy": {"sluzba": "voda", "typ": "havárie", "cast": "Krásné Březno"}}
ZDROJ = SimpleNamespace(id="voda", nazev="Voda", citace="Vodárny", stranka=None, stahovani=SimpleNamespace(url="https://voda.cz"))


def test_states_of_a_fault():
    """After its estimated end nobody said the water runs again: the company lists it for hours."""
    v = p.ze_zaznamu(ZAZNAM, ZDROJ, JMENA)
    assert v["domy"] == "Čísla domů jsou v příloze hlášení." and [n for n, _ in v["ulice"]] == ["Drážďanská", "Zolova"]
    assert [p.stav(v, x) for x in (t(29, 8), t(29, 9), t(29, 12, 59), t(29, 13), t(29, 22), t(30, 14))] == ["chysta", "ted", "ted", "po", "po", "konec"]
    planovana = {**v, "sledovane": False}
    assert p.stav(planovana, t(29, 14)) == "konec"
    assert p.stav({**v, "do": None}, t(30, 9)) == "ted" and p.stav({**v, "do": None}, t(31, 9) + dt.timedelta(days=3)) == "konec"


def test_whole_days():
    v = p.ze_zaznamu({**ZAZNAM, "plati_od": t(29), "plati_do": t(30), "atributy": {"sluzba": "teplo", "typ": "letní odstávka"}}, ZDROJ, JMENA)
    assert v["cele_dny"] and p.stav(v, t(30, 23)) == "ted" and p.stav(v, t(31)) == "konec" and p.kdy(v, dt.date(2026, 12, 29)) == "dnes – 30. 12."


def test_words():
    v = {**p.ze_zaznamu(ZAZNAM, ZDROJ, JMENA), "stav": "ted", "nadpis": "Krásné Březno"}
    dnes = dt.date(2026, 12, 29)
    assert p.kdy(v, dnes) == "dnes 9:00 – 13:00" and p.kdy(v, dt.date(2026, 12, 30)) == "29. 12. 9:00 – 13:00" and p.kdy(v, dnes, True) == "dnes v 13:00"
    assert p.kdy({**v, "od": t(28, 22)}, dnes) == "od 28. 12. 22:00 do dnes 13:00" and p.kdy({**v, "do": None}, dnes) == "od 9:00"
    assert p.pruh([v], dnes) == {"sluzba": "voda", "tucne": "neteče voda: Krásné Březno", "text": ", asi do 13:00. Drážďanská, Zolova."}
    assert p.pruh([v, {**v, "sluzba": "elektrina", "nadpis": "Bukov"}], dnes)["tucne"] == "neteče voda (Krásné Březno), nejde proud (Bukov)"
    assert p.pruh([{**v, "stav": "po"}], dnes) is None and p.pruh([], dnes) is None


# --- the source: a list, the page of an item --------------------------------------------------------------------

SEZNAM = """<html><h1>Havárie 2026</h1>
<a class="item" href="/udalosti/okres-usti-7531"><h3>Okres Ústí nad Labem, obec Ústí nad Labem, část obce Krásné Březno</h3>Zveřejněno: 29.12.2026 09:18 29.12.2026 09:00 - 29.12.2026 13:00</a>
<a class="item" href="/udalosti/okres-teplice-7532"><h3>Okres Teplice, obec Duchcov, část obce Duchcov</h3>Zveřejněno: 29.12.2026 10:05 29.12.2026 09:30 - 29.12.2026 13:30</a>
<div id="Pager"></div></html>"""
DETAIL = "<html><div class='t'><p>Oprava vodovodu.</p><p>Náhradní zásobování nebude zajištěno.</p><p>Upřesnění místa: v ulicích Drážďanská, Zolova</p></div></html>"


def zdroj(**kw):
    return Zdroj.model_validate({"id": "voda-zk", "nazev": "Voda", "druh": "vypadek", "stahovani": {"url": "https://voda.cz/havarie/", "format": "html"},
                                 "mapovani": {"polozky": "a.item, #Pager", "klic": r"@href =~ (\d+)$", "titulek": "Havárie vody: {h3 =~ část obce (.+)}", "url": "@href",
                                              "od": r". =~ (\d+\.\d+\.\d\d\d\d \d+:\d+) - ", "do": r". =~ - (\d+\.\d+\.\d\d\d\d \d+:\d+)",
                                              "atributy": {"obec": "h3 =~ obec ([^,]+)", "rok": r"^ h1 =~ (\d\d\d\d)"}},
                                 "jen": {"obec": "^Ústí nad Labem$"}, "doplnit": {"atributy.sluzba": "voda", "atributy.typ": "havárie"},
                                 "podrobnosti": {"text": ".t p", "adresa": r".t =~ Upřesnění místa:\s*(.+)", "atributy": {"poznamka": "Náhradní zásobování {.t =~ zásobování (nebude|bude)}."}}, **kw})


def klient(cteno, detail=200):
    def odpoved(r):
        cteno.append(str(r.url))
        telo = DETAIL if "/udalosti/" in str(r.url) else SEZNAM
        return httpx.Response(detail if "/udalosti/" in str(r.url) else 200, text=telo, headers={"content-type": "text/html; charset=utf-8"})
    return httpx.Client(transport=httpx.MockTransport(odpoved))


def test_only_the_town_and_what_its_page_adds():
    cteno = []
    (z,) = jobs.zkusit(zdroj(), klient(cteno))["zaznamy"]
    assert cteno == ["https://voda.cz/havarie/", "https://voda.cz/udalosti/okres-usti-7531"]
    assert (z["klic"], z["titulek"], z["text"], z["adresa"]) == ("7531", "Havárie vody: Krásné Březno", "Oprava vodovodu.", "v ulicích Drážďanská, Zolova")
    assert z["atributy"] == {"obec": "Ústí nad Labem", "rok": "2026", "sluzba": "voda", "typ": "havárie", "poznamka": "Náhradní zásobování nebude."}
    assert z["plati_od"].startswith("2026-12-29T09:00")


def test_no_fault_is_no_error():
    assert formaty.records(b"<html><div id='Pager'></div></html>", zdroj()) == []


def test_a_page_is_read_again_only_when_the_item_changed():
    now, cteno = t(29, 10), []
    recs = lambda: formaty.records(SEZNAM.encode(), zdroj(), "utf-8")                       # noqa: E731
    jednou = jobs.dopln_podrobnosti(zdroj(), recs(), {}, now, klient(cteno))
    r = recs()
    assert jobs.dopln_podrobnosti(zdroj(), r, jednou, now + dt.timedelta(minutes=15), klient(cteno)) == jednou and r[0].adresa and len(cteno) == 1
    jobs.dopln_podrobnosti(zdroj(), recs(), jednou, now + dt.timedelta(hours=7), klient(cteno))
    zmenene = recs()
    zmenene[0].plati_do = t(29, 18)
    jobs.dopln_podrobnosti(zdroj(), zmenene, jednou, now + dt.timedelta(minutes=30), klient(cteno))
    assert len(cteno) == 3


def test_a_page_that_fails_keeps_what_is_known():
    now, r = t(29, 10), formaty.records(SEZNAM.encode(), zdroj(), "utf-8")
    jednou = jobs.dopln_podrobnosti(zdroj(), r, {}, now, klient([]))
    r = formaty.records(SEZNAM.encode(), zdroj(), "utf-8")
    r[0].plati_do = t(29, 18)
    out = jobs.dopln_podrobnosti(zdroj(), r, jednou, now, klient([], detail=500))
    assert r[0].adresa == "v ulicích Drážďanská, Zolova" and out["7531"]["otisk"] == ""


def test_pages_only_on_the_sources_own_server():
    r = formaty.records(SEZNAM.replace('href="/udalosti/okres-usti-7531"', 'href="http://169.254.169.254/7531"').encode(), zdroj(), "utf-8")
    cteno = []
    assert jobs.dopln_podrobnosti(zdroj(), r, {}, t(29), klient(cteno)) == {} and cteno == []


@pytest.mark.parametrize("zmena, hlaska", [({"jen": {"obec": "("}}, "jen.obec"), ({"mapovani": {"polozky": "a", "titulek": "h3"}}, "mapovani.url"),
                                           ({"doplnit": {"cokoli": "x"}}, "cokoli"), ({"podrobnosti": {"adresa": "div["}}, "adresa")])
def test_mistakes_of_a_source_are_told(zmena, hlaska):
    d = zdroj().model_dump(exclude_defaults=True)
    with pytest.raises(ValueError, match=hlaska):
        Zdroj.model_validate({**d, **zmena})


# --- the configuration and what the page says when it does not know -----------------------------------------------

def test_the_section_needs_a_source_or_its_name():
    usti = config.load("config/priklady/usti.yaml")
    assert nastaveni.zapnuto(usti) and len(nastaveni.zdroje(usti)) == 3 and not nastaveni.chyby(usti) and nastaveni.nacti(usti).kontakty[0].telefon == "840 111 111"
    bez = usti.model_copy(update={"zdroje": [], "sekce": {k: v for k, v in usti.sekce.items() if k != "vypadky"}})
    assert not nastaveni.zapnuto(bez)
    vadne = usti.model_copy(update={"sekce": {"vypadky": config.Sekce(kontakty=[{"sluzba": "internet"}])}})
    assert nastaveni.chyby(vadne)[0][0] == "sekce.vypadky.kontakty.0.sluzba"


def test_silence_of_a_source_is_not_all_runs(monkeypatch):
    monkeypatch.setattr(p, "zdroje", lambda: [zdroj(rozvrh="*/15 * * * *")])
    ted = t(29, 12)
    assert p.nevime(ted, {"voda-zk": t(29, 11, 30)}) == []
    assert p.nevime(ted, {"voda-zk": t(29, 10)})[0]["od"] == t(29, 10) and p.nevime(ted, {})[0]["od"] is None


def test_checked_is_about_faults(monkeypatch):
    """The list of summer cuts is asked once a day; the faults every quarter of an hour."""
    leto = zdroj(id="teplo-zk", doplnit={"atributy.sluzba": "teplo", "atributy.typ": "letní odstávka"})
    monkeypatch.setattr(p, "zdroje", lambda: [zdroj(), leto])
    assert p.overeno({"voda-zk": t(29, 11, 45), "teplo-zk": t(29, 5)}) == t(29, 11, 45) and p.overeno({"voda-zk": None, "teplo-zk": t(29, 5)}) is None
    monkeypatch.setattr(p, "zdroje", lambda: [leto])
    assert p.overeno({"teplo-zk": t(29, 5)}) == t(29, 5)


@pytest.fixture
def stranka(monkeypatch):
    """The page over given items."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from petka import obvody
    from petka.vypadky import web
    app = FastAPI()

    @app.middleware("http")
    async def _obvod(request, call_next):
        request.state.obvod = obvody.TOWN_UNIT
        return await call_next(request)
    app.include_router(web.pages)
    monkeypatch.setattr(web.st, "streets", lambda o: {s: SimpleNamespace(slug=s, name=n) for n, s in JMENA.items()})
    monkeypatch.setattr(web.cas, "ted", lambda: t(29, 12))

    def ukaz(rows, adresa="", nevime=()):
        def polozky(*a):
            if isinstance(rows, Exception):
                raise rows
            return [{"nadpis": r["cast"] or "Moskevská", "stav": p.stav(r, t(29, 12)), **r} for r in rows]
        monkeypatch.setattr(web.p, "polozky", polozky)
        monkeypatch.setattr(web.p, "overeni", lambda: {"voda": t(29, 11, 45)})
        monkeypatch.setattr(web.p, "nevime", lambda *a: list(nevime))
        r = TestClient(app).get(web.CESTA + adresa)
        assert r.status_code == 200
        return " ".join(r.text.split())
    return ukaz


def test_page(stranka):
    voda = p.ze_zaznamu(ZAZNAM, ZDROJ, JMENA, t(29, 11, 45))
    proud = p.z_oznameni(oznameni(), JMENA, CASTI)
    s = stranka([voda, proud])
    assert "Neteče voda · havárie" in s and "dnes 9:00 – 13:00" in s and "ověřeno v 11:45" in s and "Úterý 12. 1." in s and 'href="/verejny-prostor/ulice/drazdanska"' in s
    s = stranka([{**voda, "do": t(29, 11)}])
    assert "mělo být hotovo dnes v 11:00" in s and "Neteče voda ·" not in s and "nevíme" in s
    s = stranka([])
    assert "Žádný hlášený výpadek" in s and "O žádné další odstávce nevíme" in s and "Co tu není" in s


def test_page_of_one_street_and_an_unknown_one(stranka):
    rows = [p.ze_zaznamu(ZAZNAM, ZDROJ, JMENA), p.z_oznameni(oznameni(), JMENA, CASTI)]
    s = stranka(rows, "?ulice=zolova")
    assert "Ulice <b>Zolova</b>: 1 výpadek nebo odstávka" in s and "Úterý 12. 1." not in s
    assert "Ulici „&lt;b&gt;“ neznáme" in stranka(rows, "?ulice=%3Cb%3E")
    assert "nevíme" in stranka(rows, "?ulice=tichá")


def test_page_says_when_it_does_not_know(stranka):
    s = stranka([], nevime=[{"sluzba": "voda", "nazev": "Havárie na vodovodu", "od": t(29, 8, 47), "odkaz": "https://voda.cz"}])
    assert "Havárie na vodovodu: teď nevíme" in s and "8:47" in s and "Žádný hlášený výpadek" not in s
    s = stranka(RuntimeError("databáze"))
    assert "Teď nevíme" in s and "Žádný hlášený výpadek" not in s


def test_from_the_source_to_the_page(monkeypatch):
    """Downloaded with its page, shown, gone when the company takes it off."""
    from petka import db
    from petka.obvody import WHOLE_TOWN
    z = zdroj()
    monkeypatch.setattr(p, "zdroje", lambda: [z])
    monkeypatch.setattr(p, "_jmena", lambda o: JMENA)
    monkeypatch.setattr(p, "_oznameni", lambda conn, o: [])
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1 FROM zaznamy LIMIT 1")
    except Exception as e:
        pytest.skip(f"no local database ({type(e).__name__})")
    with db.connect() as conn:
        try:
            cteno = []
            for _ in range(2):
                jobs.stahnout(z, conn, klient(cteno), now=t(29, 10))
            assert len([u for u in cteno if "/udalosti/" in u]) == 1             # the second run knew the page
            (v,) = p.polozky(WHOLE_TOWN, "mesto", t(29, 12))
            assert v["stav"] == "ted" and [n for n, _ in v["ulice"]] == ["Drážďanská", "Zolova"] and v["overeno"] and v["poznamka"] == "Náhradní zásobování nebude."
            assert p.polozky(WHOLE_TOWN, "mesto", t(29, 14))[0]["stav"] == "po" and p.polozky(WHOLE_TOWN, "mesto", t(31)) == []
            prazdny = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html><div id='Pager'></div></html>")))
            jobs.stahnout(z.model_copy(update={"min_podil": 0}), conn, prazdny, now=t(29, 13))
            assert p.polozky(WHOLE_TOWN, "mesto", t(29, 12)) == []
        finally:
            conn.rollback()
            conn.execute("DELETE FROM zaznamy WHERE zdroj = %s", (z.id,))
            conn.execute("DELETE FROM zdroje_behy WHERE zdroj = %s", (z.id,))
            conn.commit()
