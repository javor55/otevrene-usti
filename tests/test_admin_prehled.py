"""The administration's overview, readers' reports, the message on the web, a card's text corrected by a
person (petka.web.prehled, ohlasy, oznameni, uredni_deska.uprava)."""

import copy
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from petka import db, ohlasy, oznameni
from petka.uredni_deska import uprava
from petka.uredni_deska.cards import CardStore
from petka.web import prehled, relace
from petka.web.app import app
from petka.web.relace import Pokusy

TOKEN = "tajne-heslo-pro-testy"
OURS = {"origin": "http://testserver"}
TED = dt.datetime(2026, 12, 25, 12, tzinfo=dt.UTC)
KLID = {"karty": 0, "hlaseni": [], "odlozene": [], "zdroje": [], "zaloha": TED, "volno": 50 * 10**9, "nepouzita": False, "ted": TED}


def uloha(**kw):
    return {"id": "deska", "popis": "Úřední deska", "druh": "", "bezi": None, "pozde": False, "beh": {"ok": True, "souhrn": ""}, **kw}


def nadpisy(rows=(), planovac=TED, model=None, **kw):
    return [(n["uroven"], n["nadpis"]) for n in prehled.nalezy(list(rows), planovac, model or {}, **{**KLID, **kw})]


def test_nothing_waits_when_all_is_well():
    assert nadpisy([uloha()]) == []


def test_what_waits_the_worst_first():
    out = nadpisy([uloha(beh={"ok": False, "souhrn": "HTTP 502"}), uloha(id="zdroj-x", beh={"ok": False}), uloha(id="rozpocet", popis="Rozpočet", pozde=True)],
                  TED - dt.timedelta(hours=1), {"vypadek": {"od": "dnes", "duvod": "došel kredit"}}, karty=2,
                  hlaseni=[{"druh": "osobni"}, {"druh": "chyba"}], odlozene=[1], zdroje=[("Aktuality", "HTTP 502")], zaloha=None, volno=10**9, nepouzita=True)
    assert out == [("chyba", "Plánovač neběží"), ("chyba", "Jazykový model neodpovídá"), ("chyba", "Čtenář hlásí osobní údaje na webu"),
                   ("chyba", "Úloha selhala: Úřední deska"), ("chyba", "Úlohy, které měly dávno proběhnout"),
                   ("chyba", "1 zdroj se nepodařilo stáhnout"), ("chyba", "Na disku dochází místo"), ("ukol", "Zatím není žádná záloha"),
                   ("ukol", "Uložená konfigurace se ještě nepoužívá"), ("ukol", "2 karty čekají na vydání"),
                   ("ukol", "1 nové hlášení od čtenářů"), ("ukol", "1 odložený dokument usnesení")]
    assert nadpisy(zaloha=TED - dt.timedelta(days=4)) == [("chyba", "Chybí čerstvá záloha")]
    # by the schedule somebody chose: weekly backups are not late after four days, none are missed when they are off
    po = [prehled._zaloha_po([{"id": "zaloha", "druh": d, "rozvrh": r}]) for d, r in (("", "30 2 * * *"), ("", "30 2 * * 0"), ("vypnuta", "30 2 * * *"))]
    assert po == [dt.timedelta(days=3), dt.timedelta(days=9), None]
    assert nadpisy(zaloha=TED - dt.timedelta(days=4), zaloha_po=po[1]) == [] == nadpisy(zaloha=None, zaloha_po=None)


# --- the message on the web ---------------------------------------------------------------------

@pytest.fixture
def soubor(tmp_path, monkeypatch):
    monkeypatch.setattr(oznameni, "SOUBOR", tmp_path / "oznameni.json")
    monkeypatch.setattr(oznameni, "_pamet", (-1, None))


def test_the_message_ends_by_itself(soubor):
    d = dt.date(2026, 12, 25)
    oznameni.uloz(" Web města\nmá výpadek. ", "https://ex.cz/x", "2026-12-27", "Jana", d)
    assert oznameni.aktualni(dt.date(2026, 12, 27))["text"] == "Web města má výpadek."
    assert oznameni.aktualni(dt.date(2026, 12, 28)) is None
    oznameni.smaz()
    assert oznameni.aktualni(d) is None


@pytest.mark.parametrize("text, odkaz, do", [("", "", "2026-12-26"), ("x" * 301, "", "2026-12-26"), ("x", "javascript:alert(1)", "2026-12-26"),
                                             ("x", "//evil.example", "2026-12-26"), ("x", "", "2026-12-24"), ("x", "", "2027-12-24"), ("x", "", "")])
def test_a_message_that_is_refused(soubor, text, odkaz, do):
    with pytest.raises(oznameni.Chyba):
        oznameni.uloz(text, odkaz, do, "Jana", dt.date(2026, 12, 25))
    assert oznameni.aktualni() is None


# --- a card's text ------------------------------------------------------------------------------

CARD = {"notice_id": "mo5-u-1", "members": [], "status": "published", "cluster": "doprava", "headline": "Starý nadpis", "summary": "Staré shrnutí.",
        "where": "Klíše", "period": {"from": "2027-01-01", "to": "2027-01-05", "text": "od 1. do 5. ledna"},
        "action": {"what": "Poslat připomínky", "deadline": "2027-01-10", "how": "Písemně."}, "affects": None,
        "facts": [{"label": "Kdo", "value": "magistrát"}], "signs": [], "places": [], "parcels": [], "visual_plan": "", "reviewer_notes": "",
        "source": {"title": "OOP", "url": "https://ex.cz", "board": "mo5", "vlastni": True}, "prompt_version": "t", "created_at": "2026-12-20T00:00:00+00:00",
        "visual": {"signs": [], "map": None, "photo": None, "drawing": {"file": "vykres.png", "caption": "Výkres"}}, "problems": [], "quality": {"level": "pozor", "issues": ["Datum."], "marks": {}}}


@pytest.fixture
def store(tmp_path):
    return CardStore(tmp_path)


def test_editing_a_published_card(store):
    store.write(copy.deepcopy(CARD))
    d = uprava.najdi("mo5-u-1", store)
    v = {**uprava.hodnoty(d), "headline": "Nový nadpis", "period_to": "2027-01-15", "facts": [("", ""), ("Telefon", "475 000 000")]}
    assert uprava.uloz("mo5-u-1", v, uprava.otisk(d), "Jana Nováková", store=store) == "published"
    n = store.read("mo5-u-1", published=True)
    assert n["headline"] == "Nový nadpis" and n["facts"] == [{"label": "Telefon", "value": "475 000 000"}]
    assert n["period"] == {"from": "2027-01-01", "to": "2027-01-15", "text": None}      # the words said the old date
    assert n["visual"] == CARD["visual"] and n["approved_by"] == "Jana Nováková"
    # the model leaves it alone from now on (digest.improve rewrites only pozor and spatne)
    assert n["quality"]["level"] == "spolehlive" and n["quality"]["issues"] == [] and n["quality"]["edited_by_person"]
    with pytest.raises(uprava.Zmeneno):                                                 # a form opened before that
        uprava.uloz("mo5-u-1", v, uprava.otisk(d), "Petr", store=store)


def test_a_draft_stays_a_draft_until_issued(store):
    store.write({**copy.deepcopy(CARD), "status": "draft", "quality": None})
    d = uprava.najdi("mo5-u-1", store)
    assert uprava.uloz("mo5-u-1", {**uprava.hodnoty(d), "summary": "Nové."}, uprava.otisk(d), "Jana", store=store) == "draft"
    d = store.read("mo5-u-1")
    assert d["quality"]["level"] == "pozor"                                             # scored: the task doesn't write it anew
    assert uprava.uloz("mo5-u-1", uprava.hodnoty(d), uprava.otisk(d), "Jana", vydat=True, store=store) == "published"
    assert store.read("mo5-u-1") is None and store.read("mo5-u-1", published=True)["summary"] == "Nové."


@pytest.mark.parametrize("zmena, pole", [({"headline": ""}, "headline"), ({"summary": "x" * 1501}, "summary"), ({"period_from": "2027-02-01"}, "period_to"),
                                         ({"action_deadline": "31. 2."}, "action_deadline"), ({"action_what": ""}, "action_what"),
                                         ({"facts": [("Kdo", "")]}, "facts"), ({"facts": [("a", "b")] * 9}, "facts")])
def test_what_the_form_refuses(zmena, pole):
    with pytest.raises(uprava.Chyba) as e:
        uprava.uprav(CARD, {**uprava.hodnoty(CARD), **zmena})
    assert pole in dict(e.value.chyby)


def test_a_delivery_can_not_be_edited(store):
    store.write({**copy.deepcopy(CARD), "cluster": "doruceni"})
    assert uprava.najdi("mo5-u-1", store) is None


# --- with a database ----------------------------------------------------------------------------

@pytest.fixture
def web(monkeypatch, soubor, tmp_path):
    from petka.uredni_deska import cards, digest
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(relace, "pokusy", Pokusy())
    monkeypatch.setattr(ohlasy, "limit", Pokusy(na_adresu=3, celkem=100, okno=3600))
    monkeypatch.setattr(cards.CardStore.__init__, "__defaults__", (tmp_path, tmp_path / "work"))
    assert digest.CardStore is cards.CardStore
    try:
        with db.pool().connection(timeout=2) as c:
            c.execute("INSERT INTO notice_boards (id, name, url, page) VALUES ('mo5', 'MO V', '', '') ON CONFLICT DO NOTHING")
            c.execute("DELETE FROM hlaseni")
            c.execute("DELETE FROM notices WHERE id = 'mo5-u-1'")
            c.execute("""INSERT INTO notices (id, board, url, title, published, kind, vlastni)
                         VALUES ('mo5-u-1', 'mo5', 'https://ex.cz', 'OOP - zkouška', '2026-12-20', 'doprava', true)""")
            c.commit()
            CardStore().write(copy.deepcopy(CARD))
            uprava.nacti()
            yield TestClient(app)
            c.execute("DELETE FROM hlaseni")
            c.execute("DELETE FROM notices WHERE id = 'mo5-u-1'")
            c.commit()
    except Exception as e:
        if "no database" in str(e):
            pytest.skip("no local database")
        raise


def signed() -> TestClient:
    c = TestClient(app)
    c.post("/admin/prihlaseni", data={"heslo": TOKEN, "jmeno": "Jana Nováková"})
    return c


def test_a_report_from_the_page_to_the_administrator(web):
    adresa = "/radnice/uredni-deska/mo5-u-1"
    assert f'href="/nahlasit?stranka={adresa}"' in web.get(adresa).text
    assert "Starý nadpis" in web.get("/nahlasit", params={"stranka": adresa}).text
    data = {"stranka": adresa, "druh": "termin", "text": "Platí <b>do</b> 15. 1."}
    assert web.post("/nahlasit", data=data, headers={"origin": "https://evil.example"}).status_code == 403
    assert "Děkujeme" in web.post("/nahlasit", data=data, headers=OURS).text
    assert "Děkujeme" in web.post("/nahlasit", data={**data, "web": "spam"}, headers=OURS).text      # a robot learns nothing
    assert len(ohlasy.cekaji()) == 1
    c = signed()
    assert "1 nové hlášení od čtenářů" in c.get("/admin").text
    page = c.get("/admin/ohlasy").text
    assert "Platí &lt;b&gt;do&lt;/b&gt; 15. 1." in page and "/admin/deska/mo5-u-1/upravit" in page
    c.post("/admin/ohlasy/vyridit", data={"hlaseni": ohlasy.cekaji()[0]["id"]}, headers=OURS)
    assert ohlasy.cekaji() == [] and "nové hlášení" not in c.get("/admin").text
    assert ohlasy.vyrizene()[0]["vyridil"] == "Jana Nováková"


def test_a_flood_of_reports_is_stopped(web):
    kody = [web.post("/nahlasit", data={"stranka": "/", "druh": "jine"}, headers=OURS).status_code for _ in range(4)]
    assert kody == [200, 200, 200, 429]
    assert web.post("/nahlasit", data={"stranka": "/", "druh": "neznamy"}, headers=OURS).status_code == 422
    assert 'value="/"' in web.get("/nahlasit", params={"stranka": "//evil.example"}).text


def test_the_administrator_corrects_and_takes_down_a_card(web):
    url, verejna = "/admin/deska/mo5-u-1", "/radnice/uredni-deska/mo5-u-1"
    assert web.get(url + "/upravit", follow_redirects=False).headers["location"] == f"/admin/prihlaseni?kam={url}/upravit"
    assert web.post(url + "/stahnout", headers=OURS, follow_redirects=False).headers["location"].startswith("/admin/prihlaseni")
    c = signed()
    assert f'href="{url}/upravit"' in c.get("/admin/deska", params={"q": "nadpis"}).text
    assert "Tomu žádná vydaná karta neodpovídá" in c.get("/admin/deska", params={"q": "ponorka"}).text
    assert "Uložit na web" in c.get(url + "/upravit").text
    v = uprava.hodnoty(CARD)
    data = {**{k: x for k, x in v.items() if k != "facts"}, "otisk": uprava.otisk(uprava.najdi("mo5-u-1")), "headline": "Opravený nadpis",
            "fakt_nazev": ["Kdo", ""], "fakt_hodnota": ["obvod", ""]}
    assert c.post(url + "/upravit", data=data, headers={"origin": "https://evil.example"}).status_code == 403
    r = c.post(url + "/upravit", data={**data, "headline": ""}, headers=OURS)
    assert r.status_code == 422 and "nesmí být prázdné" in r.text and "Staré shrnutí." in r.text
    r = c.post(url + "/upravit", data=data, headers=OURS)
    assert r.status_code == 200 and "upravená a na webu" in r.text
    page = web.get(verejna).text
    assert "Opravený nadpis" in page and "obvod" in page and "Člověk ho zkontroloval a upravil" in page and "Jana" not in page
    assert "Jana" not in web.get("/api/v1/uredni-deska/mo5-u-1").text
    assert c.post(url + "/upravit", data=data, headers=OURS).status_code == 409                       # an old form
    c.post(url + "/stahnout", headers=OURS)
    assert "Opravený nadpis" not in web.get(verejna).text and web.get(verejna).status_code == 200


def test_the_message_is_on_every_page(web):
    c, do = signed(), (dt.date.today() + dt.timedelta(days=2)).isoformat()
    assert c.post("/admin/oznameni", data={"text": "Web <města> má výpadek.", "do": do}).status_code == 200
    for url in ("/", "/hledat", "/soukromi"):
        assert "Web &lt;města&gt; má výpadek." in web.get(url).text, url
    r = c.post("/admin/oznameni", data={"text": "x", "do": "2020-01-01"})
    assert r.status_code == 422 and "Poslední den" in r.text
    c.post("/admin/oznameni", data={"akce": "smazat"})
    assert "výpadek" not in web.get("/").text
    assert web.post("/admin/oznameni", data={"text": "x", "do": do}, follow_redirects=False).status_code == 303
    assert oznameni.aktualni() is None
