"""Resolutions of any town from the configuration: the organs' document pages
(`organy[].zapisy`, petka.usneseni.scrape) and documents without votes split by their numbers
(petka.usneseni.parse.split_plain). Samples shortened from the real pages and PDFs of
Ústí nad Labem and MO Pardubice V."""

import lxml.html
import pytest

from petka import config
from petka.usneseni import scrape
from petka.usneseni.parse import split_plain

USTI = r"^(?P<num>\d+)\.\s*ZM\s+Usnesení\b.*\((?P<d>\d{1,2})\.\s*(?P<m>\d{1,2})\.\s*(?P<y>\d{4})\)"


def test_links_by_pattern_skip_invitations():
    page = lxml.html.document_fromstring("""<div id="data">
      <a href="https://rmzm.mag-ul.cz/sflf/get.php?id=e14">Pozvánka na 2. zasedání ZM (14.12.2026)</a>
      <a href="https://rmzm.mag-ul.cz/sflf/get.php?id=5c0">25. ZM Usnesení 473/25Z/26-488/25Z/26 (31.8.2026)</a>
      <a href="/cz/archiv.html">Archiv &gt;&gt;&gt;</a></div>""")
    z = config.Zapisy(stranky=["https://www.usti.cz/zm.html"], odkazy="#data a[href]", vzor=USTI)
    (d,) = scrape.documents(page, "https://www.usti.cz/zm.html", z, "zmo", None)
    assert (d.meeting_id, d.year, d.kind) == ("zmo-2026-08-31-25", 2026, "radne")
    assert d.url == "https://rmzm.mag-ul.cz/sflf/get.php?id=5c0"


def test_cards_without_pattern_read_as_before():
    """MO Pardubice V: document cards, the title inside, no `vzor` (parse_title's own rule)."""
    page = lxml.html.document_fromstring("""<a href="/file/1.pdf" class="document-Card">
      <span class="document-Card-title">Usnesení z 20. řádného jednání ZMO Pardubice V ze dne 17.12.2025</span></a>
      <a href="/file/2.pdf" class="document-Card"><span class="document-Card-title">Příloha č. 1</span></a>""")
    z = config.Zapisy(stranky=["https://pardubice.eu/x"], odkazy="a.document-Card", nazev=".document-Card-title")
    a, b = scrape.documents(page, "https://pardubice.eu/zmo5-2025", z, "zmo", 2025)
    assert a.meeting_id == "zmo-2025-12-17-20" and a.url == "https://pardubice.eu/file/1.pdf"
    assert b.is_attachment and b.meeting_id is None and b.year == 2025


def test_pattern_needs_the_meeting_groups():
    with pytest.raises(ValueError, match="chybí"):
        config.Zapisy(stranky=["https://x"], vzor=r"(?P<num>\d+)\. ZM")


def test_organs_kind_and_code():
    o = config.Organ(id="zm", nazev="Zastupitelstvo města", jednotka="x", mandatu=37)
    assert (o.typ, o.body) == ("zastupitelstvo", "zmo")
    assert config.Organ(id="rm", nazev="Rada", jednotka="x", mandatu=9).body == "rmo"
    assert config.Organ(id="x", nazev="Rada", jednotka="x", mandatu=9, druh="rada").body == "rmo"


DOC = """Statutární město Ústí nad Labem

                                        Usnesení
                      z 10. zasedání zastupitelstva města Ústí nad Labem,
                                        dne 18. 12. 2023
                               Usnesení č. 156/10Z/23 - 157/10Z/23

156/10Z/23
Rozpočtové opatření ke zreálnění investiční části výdajového rozpočtu
v roce 2023
Zastupitelstvo města Ústí nad Labem po projednání
   A) bere na vědomí
       1. důvodovou zprávu
                                                                                     Stránka 1 z 2
Statutární město Ústí nad Labem

    B) schvaluje
        1. rozpočtové opatření ve výši 583 500 tis. Kč
157/10Z/23
Návrh na pořízení změny Územního plánu
Zastupitelstvo města Ústí nad Labem po projednání
   A) souhlasí
       s návrhem společnosti ŘSD
                                                                                    T: 30. 4. 2024




         Mgr. et Mgr. Tomáš Vlach                          PhDr. Ing. Petr Nedvědický
           náměstek primátora                                   primátor města

                                                                                    Stránka 2 z 2
Příloha usnesení č. 1 k usnesení č. 156/10Z/23
158/10Z/23 v příloze není usnesení
"""


def test_document_without_votes_is_split_by_numbers():
    a, b = split_plain(DOC, r"\d+/\d+Z/\d{2}")
    assert a["number"] == "156/10Z/23"
    assert a["title"] == "Rozpočtové opatření ke zreálnění investiční části výdajového rozpočtu v roce 2023"
    assert a["text"].startswith("Zastupitelstvo města Ústí nad Labem po projednání")
    assert "583 500 tis. Kč" in a["text"] and "Stránka" not in a["text"] and "Statutární" not in a["text"]
    assert b["title"] == "Návrh na pořízení změny Územního plánu"
    assert b["text"].endswith("T: 30. 4. 2024") and "primátor" not in b["text"]
    lines = DOC.splitlines()
    assert lines[a["first_line"] - 1] == "156/10Z/23" and "T: 30. 4. 2024" in lines[b["last_line"] - 1]


def test_configured_towns_have_their_document_pages():
    """Both example configurations say where their organs publish (no pardubice.eu in the code)."""
    from pathlib import Path
    root = Path(__file__).parents[1] / "config" / "priklady"
    for name, host in (("usti.yaml", "www.usti.cz"), ("pardubice-mo5.yaml", "pardubice.eu")):
        cfg = config.parse((root / name).read_text())
        assert {o.body for o in cfg.organy if o.zapisy} == {"zmo", "rmo"}
        assert all(host in u for o in cfg.organy for u in o.zapisy.stranky)


def test_document_without_votes_builds_a_meeting():
    """parse.plain + build: every resolution `prijato` as published, no votes and no review."""
    from petka.usneseni import build, parse
    doc = {"body": "zmo", "number": 10, "kind": "radne", "date": "2023-12-18", "url": "https://x/10.pdf", "title": "10. ZM"}
    parsed = parse.plain(DOC, doc, r"\d+/\d+Z/\d{2}")
    assert parsed["bez_hlasovani"] and not parsed["votes"]
    m = build.build(doc, DOC, parsed)
    assert m.status == "ok" and not [i for i in m.issues if i.severity == "error"]
    assert [r["number"] for r in m.resolutions] == ["156/10Z/23", "157/10Z/23"]
    assert {r["status"] for r in m.resolutions} == {"prijato"}
    a = m.resolutions[0]
    assert a["agenda_title"].startswith("Rozpočtové opatření") and a["text"].startswith("Zastupitelstvo města")
    assert "\nA) bere na vědomí" in a["text"]          # A), B) start their own lines


def test_terms_without_a_registry_come_from_the_elections(monkeypatch):
    """A town without members.yaml (`sekce.usneseni.clenove`): the terms of the national elections."""
    import datetime as dt

    from petka.usneseni import members
    monkeypatch.setattr(members, "own", lambda: None)
    members.registry.cache_clear()
    try:
        assert members.term_for(dt.date(2023, 12, 18)).id == "2022-2026"
        assert members.term_for(dt.date(2026, 11, 23)).id == "2026-2030"
    finally:
        members.registry.cache_clear()


def test_organs_and_unit_are_named_from_the_configuration():
    """Prompts and pages name the organs and the unit as the configuration does (no fixed town)."""
    import dataclasses

    from petka import obvody
    from petka.usneseni import enrich, organy, parse
    assert organy.zkratka("zmo") == "ZMO" and organy.genitiv("rmo") == "Rady městského obvodu Pardubice V"
    assert organy.vsechny_genitiv() in parse.SYSTEM
    assert "bez „ZMO schvaluje“" in enrich.system()
    town = dataclasses.replace(obvody.DEFAULT, momc=None, label="město Ústí nad Labem")
    assert obvody.DEFAULT.koho == "městského obvodu Pardubice V" and town.koho == "města Ústí nad Labem"


def test_attendance_of_a_new_town_without_meetings(monkeypatch):
    """Right after a new town's deployment there is no meeting yet: the page says so, no error."""
    from fastapi.testclient import TestClient

    from petka.usneseni import web as usn_web
    from petka.web.app import app
    monkeypatch.setattr(usn_web.queries, "terms", lambda: [])
    r = TestClient(app).get("/radnice/zastupitele/ucast")
    assert r.status_code == 200 and "Zatím není zpracované žádné jednání" in r.text


def test_a_web_about_the_whole_town_has_every_street():
    """Teplice or Ústí without an obvod web: no polygon to cut with, so all streets with a line."""
    from petka.ulice.streets import in_town
    line = {"type": "LineString", "coordinates": [[13.8, 50.6], [13.81, 50.61]]}
    short = {"type": "LineString", "coordinates": [[13.8, 50.6], [13.8001, 50.6001]]}
    got = in_town([[1, "Školní"], [2, "Dubská"], [3, "Bez čáry"], [4, "Školní"]], {1: short, 2: line, 4: line})
    assert [(s.name, s.kod) for s in got] == [("Dubská", 2), ("Školní", 4)]
