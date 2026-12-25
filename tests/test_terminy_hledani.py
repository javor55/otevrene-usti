"""Termíny (petka.terminy) and the search over the whole portal (petka.hledani)."""

import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from petka import db, hledani, ohlasy, terminy
from petka.web.app import app

D = dt.date(2026, 12, 25)


def notice(nid, digest=None, measure=None, **kw):
    return {"id": nid, "kind": "doprava", "title": f"Úřední název {nid}", "digest": digest, "measure": measure, "removed_at": None,
            "redacted": False, **kw}


def card(headline, cluster="doprava", od=None, do=None, lhuta=None, co="Poslat připomínky"):
    return {"headline": headline, "cluster": cluster, "where": "Klíše", "period": {"from": od, "to": do, "text": None},
            "action": {"what": co, "deadline": lhuta, "how": "Písemně na podatelnu."} if lhuta else None}


def test_a_deadline_outlives_the_notice_and_a_period_does_not():
    sejmuto = dt.datetime(2026, 12, 20, tzinfo=dt.UTC)
    a, b = terminy.z_oznameni([
        notice("1", card("Návrh značení", od="2026-12-01", do="2026-12-30", lhuta="2027-01-10"), removed_at=sejmuto),
        notice("2", card("Po lhůtě", lhuta="2026-12-24")),
        notice("3", card("Dnes naposledy", lhuta="2026-12-25"))], D)
    assert [r["nazev"] for r in a] == ["Návrh značení", "Dnes naposledy"] and b == []


def test_what_starts_and_ends():
    _, b = terminy.z_oznameni([
        notice("1", card("Končí", od="2026-12-01", do="2027-01-05")), notice("2", card("Začne", od="2027-01-02", do="2027-03-01")),
        notice("3", card("Výpadek", "energie", "2026-12-28", "2026-12-28")), notice("4", card("Rozpočet", "rozpocet", "2027-01-01", "2027-12-31")),
        notice("5", card("Daleko", od="2027-06-01", do="2027-07-01")), notice("6", card("Skončilo", do="2026-12-24")),
        notice("7", None, {"valid_from": "2026-12-10", "valid_to": "2026-12-31"})], D)
    assert {(r["nazev"], r["co"], r["den"].isoformat()) for r in b} == {
        ("Končí", "končí", "2027-01-05"), ("Začne", "začíná", "2027-01-02"), ("Výpadek", "jen tento den", "2026-12-28"),
        ("Úřední název 7", "končí", "2026-12-31")}


def test_a_delivery_is_never_listed():
    assert terminy.z_oznameni([notice("1", card("Jan Novák", "doruceni", do="2026-12-30", lhuta="2026-12-30")),
                               notice("2", card("x", lhuta="2026-12-30"), kind="doruceni")], D) == ([], [])


def test_records_of_sources():
    r = {"zdroj": "z", "klic": "1", "url": "https://ex.cz/1", "adresa": None, "plati_od": None}
    pul = dt.datetime(2026, 12, 27, 23, 30, tzinfo=dt.UTC)                   # already the 28th in the town
    a, b = terminy.ze_zaznamu([{**r, "druh": "zakazka", "titulek": "Oprava", "plati_do": pul},
                               {**r, "druh": "akce", "titulek": "Trhy", "plati_do": pul}], {"z": "Zakázky města"}, D)
    assert (a[0]["co"], a[0]["den"], a[0]["zdroj"]) == ("Podat nabídku", dt.date(2026, 12, 28), "Zakázky města")
    assert b[0]["co"] == "končí"


@pytest.mark.parametrize("n, slovy", [(0, "dnes"), (1, "zítra"), (2, "za 2 dny"), (4, "za 4 dny"), (5, "za 5 dní")])
def test_days_left_in_words(n, slovy):
    assert terminy.za(D + dt.timedelta(days=n), D) == slovy


def test_the_calendar():
    a, _ = terminy.z_oznameni([notice("1", card("Pozemek; nabídky, připomínky k záměru města u hřiště v Dlouhé ulici", lhuta="2027-01-10"))], D)
    s = terminy.ics(a, "Portál: termíny", "https://ex.cz", dt.datetime(2026, 12, 25, 10, tzinfo=dt.UTC))
    assert all(len(r.encode()) <= 75 for r in s.split("\r\n")) and s.endswith("END:VCALENDAR\r\n")
    cele = s.replace("\r\n ", "")
    assert "DTSTART;VALUE=DATE:20270110\r\nDTEND;VALUE=DATE:20270111" in cele and "BEGIN:VALARM" in cele
    assert "SUMMARY:Poslední den: Poslat připomínky" in cele and "Pozemek\\; nabídky\\, připomínky" in cele
    assert "https://ex.cz/radnice/uredni-deska/1" in cele


# --- with a database ----------------------------------------------------------------------------

IDS = ["mo5-th-1", "mo5-th-2", "mo5-th-3"]


@pytest.fixture
def conn():
    try:
        with db.pool().connection(timeout=2) as c:
            c.execute("INSERT INTO notice_boards (id, name, url, page) VALUES ('mo5', 'MO V', '', '') ON CONFLICT DO NOTHING")
            c.execute("DELETE FROM notices WHERE id = ANY(%s)", (IDS,))
            dnes = dt.date.today()
            for nid, kind, sejmuto in ((IDS[0], "doprava", None), (IDS[1], "doprava", dt.datetime.now(dt.UTC)), (IDS[2], "doruceni", None)):
                c.execute("""INSERT INTO notices (id, board, url, title, published, kind, vlastni, removed_at)
                             VALUES (%s, 'mo5', 'https://ex.cz', 'OOP - MÚ - DZ zkušební', %s, %s, true, %s)""", (nid, dnes, kind, sejmuto))
                d = {**card(f"Kvakoridicí stání {nid[-1]}", "doruceni" if kind == "doruceni" else "doprava",
                            lhuta=(dnes + dt.timedelta(days=int(nid[-1]) + 3)).isoformat()), "summary": "Shrnutí.", "status": "published",
                     "notice_id": nid, "facts": [], "affects": None, "signs": [], "visual": {"signs": [], "map": None, "photo": None}}
                c.execute("INSERT INTO notice_digests (notice_id, members, status, cluster, data) VALUES (%s, '{}', 'published', %s, %s)",
                          (nid, d["cluster"], json.dumps(d)))
            c.commit()
            yield c
            c.execute("DELETE FROM notices WHERE id = ANY(%s)", (IDS,))
            c.execute("DELETE FROM nenalezeno")
            c.commit()
    except Exception as e:
        if "no database" in str(e):
            pytest.skip("no local database")
        raise


def test_the_page_and_the_calendar_of_one(conn):
    c = TestClient(app)
    page = c.get("/radnice/terminy").text
    assert "Kvakoridicí stání 1" in page and "Kvakoridicí stání 2" in page and "Kvakoridicí stání 3" not in page
    tid = terminy._id(IDS[0], "lhuta")
    assert f"/radnice/terminy/{tid}.ics" in page
    r = c.get(f"/radnice/terminy/{tid}.ics")
    assert r.headers["content-type"].startswith("text/calendar") and r.text.count("BEGIN:VEVENT") == 1
    assert c.get("/radnice/terminy.ics").text.count("Kvakoridicí") == 2
    assert c.get("/radnice/terminy/neni.ics").status_code == 404
    assert "Kvakoridicí stání 1" in c.get("/").text


def test_the_search_reads_cards_but_not_deliveries(conn):
    c = TestClient(app)
    page = c.get("/hledat", params={"q": "kvakoridici"}).text
    assert "Kvakoridicí stání 1" in page and "sejmutých" in page and "stání 3" not in page
    page = c.get("/hledat", params={"q": "zkušební značka"}).text          # one of the words only
    assert "Všechna slova najednou nikde nejsou" in page or "nenašli" in page
    assert c.get("/hledat").status_code == 200 and c.get("/hledat", params={"q": "<b>x</b>"}).text.count("<b>x</b>") == 0


def test_words_not_found_are_counted_without_people(conn):
    c = TestClient(app)
    for _ in range(2):
        assert "jsme nenašli" in c.get("/hledat", params={"q": " Zzyxkvak "}).text
    c.get("/hledat", params={"q": "zzyxjednou"})
    assert [(r["slovo"], r["pocet"]) for r in ohlasy.nenalezena()] == [("zzyxkvak", 2)]     # once = nobody's business
    conn.execute("UPDATE nenalezeno SET den = den - 91")
    conn.commit()
    ohlasy.uklid(conn)
    conn.commit()
    assert ohlasy.nenalezena() == []


@pytest.mark.parametrize("q, ulozit", [("Bazén", "bazén"), ("jan@ex.cz", None), ("777 123 456", None), ("novák 8501011234", None),
                                       ("x", None), ("celá dlouhá věta o tom co mě trápí", None), ("linka 27", "linka 27")])
def test_what_may_be_kept(q, ulozit):
    assert ohlasy.slovo(q) == ulozit


def test_a_group_that_fails_does_not_take_the_others(monkeypatch):
    monkeypatch.setattr(hledani, "_deska", lambda *a: 1 / 0)
    monkeypatch.setattr(hledani, "_usneseni", lambda q, v: {"id": "usneseni", "nazev": "Usnesení", "pocet": 1, "radky": [{"nazev": "Nalezené", "url": "/x"}], "vse": "/"})
    monkeypatch.setattr(hledani, "_zpravy", lambda *a: None)
    page = TestClient(app).get("/hledat", params={"q": "kvakoridici"}).text
    assert "Nalezené" in page and "Úřední deska: tady se teď hledat nepodařilo" in page
