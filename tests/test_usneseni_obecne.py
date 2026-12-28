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


def _dok(*radky: str) -> str:
    return "USNESENÍ\n" + "\n".join(radky)


def _usn(cislo: str, nazev: str = "Název", *dal: str) -> str:
    return "\n".join([cislo, nazev, "Rada městského obvodu po projednání", "schvaluje", "věc " + nazev, *dal, ""])


def _cisla(text: str) -> list[str]:
    return [r["number"] for r in split_plain(text, r"\d+/\d+R/\d{2}")]


def test_a_misprint_in_a_number_is_still_a_heading():
    """Real ones from Neštěmice: the resolution used to end up inside the one before it."""
    for spatne in ("2/36R24", "2/36/24", "2/36/R/24", "2/3R6/24", "2/36 /24"):
        t = _dok(_usn("1/36R/24", "První"), _usn(spatne, "Druhá"), _usn("3/36R/24", "Třetí"))
        assert _cisla(t) == ["1/36R/24", "2/36R/24", "3/36R/24"], spatne
        assert split_plain(t, r"\d+/\d+R/\d{2}")[0]["text"].endswith("věc První")
    # a number that does not fill a gap is a part of the text
    assert _cisla(_dok(_usn("1/36R/24", "První", "8/2024"), _usn("2/36R/24"))) == ["1/36R/24", "2/36R/24"]


def test_references_and_annexes_are_no_resolutions():
    t = _dok(_usn("1/45R/25", "První", "která byla schválena Usnesením č.", "1123/70R/22", "a) náklady uhradí oprávněný"),
             _usn("2/45R/25", "Rozpočet", "starosta        místostarosta", "         Příloha č. 1 k usnesení č.", "         1/45R/24", "Příjmová část", "22 Doprava 560"))
    a, b = split_plain(t, r"\d+/\d+R/\d{2}")
    assert "1123/70R/22" in a["text"] and a["text"].endswith("oprávněný")
    assert "Příloha" not in b["text"] and "Doprava" not in b["text"]
    assert _cisla(_dok(_usn("1/1R/25"), _usn("2/1R/25"), "1/1R/25", "tabulka")) == ["1/1R/25", "2/1R/25"]


def test_numbers_introduced_by_a_word():
    t = _dok(_usn("usnesení č. 1/1R/26"), _usn("usenesení č. 2/1R/26"), _usn("Usnesení č. 3/1R/26"))
    assert _cisla(t) == ["1/1R/26", "2/1R/26", "3/1R/26"]
    # only in a document without bare numbers: elsewhere it is the end of a sentence
    assert _cisla(_dok(_usn("1/1R/26", "První", "usnesení č. 7/9R/25"), _usn("2/1R/26"))) == ["1/1R/26", "2/1R/26"]
    # the title above the number
    t = _dok("1. Schválení programu", "   usnesení č. 1/16R/23", "   Rada městského obvodu po projednání", "   schvaluje program", "",
             "2.  Přijetí daru", "    v hodnotě 12 Kč", "   usnesení č. 2/16R/23", "   Rada městského obvodu po projednání", "   přijímá dar")
    a, b = split_plain(t, r"\d+/\d+R/\d{2}")
    assert (a["title"], b["title"]) == ("Schválení programu", "Přijetí daru v hodnotě 12 Kč") and a["text"].endswith("schvaluje program")


def test_a_gap_in_the_numbers_is_said():
    from petka.usneseni.parse import nenavazuje
    assert nenavazuje(["1/1R/26", "2/1R/26"]) is None and "žádné číslo" in nenavazuje([])
    assert "před 4/1R/26" in nenavazuje(["1/1R/26", "2/1R/26", "4/1R/26"])


def test_small_slips_of_the_model_do_not_cost_the_meeting():
    from types import SimpleNamespace

    from petka.usneseni import enrich
    m = SimpleNamespace(resolutions=[{"number": "490/33R/24"}, {"number": "491/33R/24"}])
    r = lambda n, t: {"number": n, "title": t, "topics": [next(iter(enrich.vocab()["topics"]))], "kind": next(iter(enrich.vocab()["kinds"]))}   # noqa: E731
    e = enrich.uprav(m, {"resolutions": [r("490/33/R/24", "slovo " * 40), r("491/33R/24", "Krátký název")]})
    assert enrich.check(m, e) == [] and e["resolutions"][1]["title"] == "Krátký název"
    assert e["resolutions"][0]["title"].endswith("slovo…") and len(e["resolutions"][0]["title"]) <= 121
    assert "missing ['491/33R/24']" in enrich.check(m, enrich.uprav(m, {"resolutions": [r("490/33R/24", "A")]}))[0]


def test_documents_split_by_older_rules_are_split_again(tmp_path, monkeypatch):
    from petka.usneseni import parse, pipeline, store
    monkeypatch.setattr(store, "DATA", tmp_path)
    src = {"body": "rmo", "organ": "rmo", "number": 36, "kind": "radne", "date": "2024-09-18", "url": "https://x", "title": "36."}
    monkeypatch.setattr(pipeline, "meeting_ids", lambda: ["preklep", "dobry"])
    monkeypatch.setattr(pipeline, "source", lambda mid: {**src, "id": mid})
    monkeypatch.setattr(pipeline, "cislo", lambda key: r"\d+/\d+R/\d{2}")
    for mid, druhe in (("preklep", "2/36R24"), ("dobry", "2/36R/24")):
        store._write(store.text_path(mid), _dok(_usn("1/36R/24"), _usn(druhe), _usn("3/36R/24")))
        p = parse.plain(store.text(mid), src, r"\d+/\d+R/\d{2}")
        if mid == "preklep":
            del p["resolutions"][1]                         # as the first version left it
        store.save_extracted(mid, "parse", "plain-v1", p, "plain")
        store.save_extracted(mid, "enrich", "enrich-v2", {"resolutions": [{"number": r["number"]} for r in p["resolutions"]], "agenda": []}, "api")
    assert pipeline.prerozdel() == ["preklep"] and pipeline.prerozdel() == []
    assert len(store.extracted("preklep", "parse")["result"]["resolutions"]) == 3
    assert store.extracted("preklep", "enrich") is None and store.extracted("dobry", "enrich")      # only one is asked for again


def test_configured_towns_have_their_document_pages():
    """Both example configurations say where their organs publish (no pardubice.eu in the code)."""
    from pathlib import Path
    root = Path(__file__).parents[1] / "config" / "priklady"
    for name, host in (("usti.yaml", "www.usti.cz"), ("pardubice-mo5.yaml", "pardubice.eu")):
        cfg = config.parse((root / name).read_text())
        own = [o for o in cfg.organy if o.jednotka == cfg.uzemi.obec.id or name.startswith("pardubice")]
        assert {o.body for o in own if o.zapisy} == {"zmo", "rmo"}
        assert all(host in u for o in own for u in o.zapisy.stranky)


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



# --- several organs of one type: the city's and the districts' (organy[].jednotka) ----------

def test_one_assembly_and_council_per_unit():
    """The city's ZM and a district's ZMO side by side; two assemblies of one unit are a mistake."""
    from pathlib import Path
    cfg = config.parse((Path(__file__).parents[1] / "config" / "priklady" / "usti.yaml").read_text())
    assert {o.jednotka for o in cfg.organy if o.body == "zmo"} == {"usti", "mesto", "nestemice", "terasa", "strekov"}
    raw = cfg.model_dump(mode="json", exclude_none=True)
    raw["organy"].append({**raw["organy"][0], "id": "zm2"})
    with pytest.raises(ValueError, match="nejvýš jedno zastupitelstvo"):
        config.Config.model_validate(raw)


def test_titles_with_month_names_and_without_a_number():
    mesto = (r"Usnesení z (?P<num>\d+)\.\s+(?:(?P<kind>ustavujícího)\s+)?zasedání\b.*?konaného dne "
             r"(?P<d>\d{1,2})\.\s*(?P<m>\w+)\s+(?P<y>\d{4})")
    t = scrape.parse_title("Usnesení z 21. zasedání Zastupitelstva MO Ústí nad Labem - město konaného dne 16. září 2026", mesto)
    assert (t["number"], t["date"].isoformat(), t["kind"]) == (21, "2026-09-16", "radne")
    t = scrape.parse_title("Usnesení z 1. ustavujícího zasedání Zastupitelstva MO Ústí nad Labem - město "
                           "konaného dne 24. listopadu 2026", mesto)
    assert (t["date"].month, t["kind"]) == (11, "ustavujici")
    # a typo on the page („květnana“) is still May; a word that is no month skips the document
    assert scrape.parse_title("Usnesení z 3. zasedání X konaného dne 5. květnana 2025", mesto)["date"].month == 5
    assert scrape.parse_title("Usnesení z 3. zasedání X konaného dne 5. jara 2025", mesto) is None
    terasa = (r"Usnesení z (?:(?P<num>\d+)\.\s+)?(?:(?P<kind>ustavujícího|mimořádného)\s+)?zasedání ZMO ze dne "
              r"(?P<d>\d{1,2})\.\s*(?P<m>\d{1,2})\.\s*(?P<y>\d{4})")
    assert scrape.parse_title("Usnesení z ustavujícího zasedání ZMO ze dne 10. 11. 2014", terasa)["number"] == 1
    assert scrape.parse_title("Usnesení z mimořádného zasedání ZMO ze dne 18. 12. 2014", terasa) is None


def _with_district_organ(monkeypatch):
    from petka.usneseni import organy
    cfg = config.get()
    extra = config.Organ(id="zmo-jinde", nazev="Zastupitelstvo městského obvodu Jinde", zkratka="ZMO Jinde",
                         jednotka="jinde", mandatu=15,
                         zapisy=config.Zapisy(stranky=["https://jinde.example/usneseni"], cislo=r"\d+/\d+Z/\d{2}"))
    monkeypatch.setattr(config, "get", lambda: cfg.model_copy(update={"organy": [*cfg.organy, extra]}))
    return organy


def test_resolutions_of_another_units_organ_carry_its_id(monkeypatch):
    """Numbers repeat between organs: the district's 156/10Z/23 is not the city's."""
    from petka.usneseni import build, parse
    organy = _with_district_organ(monkeypatch)
    assert organy.organ("zmo").id == "zmo" and organy.zkratka("zmo-jinde") == "ZMO Jinde"
    assert organy.resolution_uid("zmo", "156-10z-23") == "156-10z-23"
    assert organy.resolution_uid("zmo-jinde", "156-10z-23") == "zmo-jinde-156-10z-23"
    doc = {"body": "zmo", "organ": "zmo-jinde", "number": 10, "kind": "radne", "date": "2023-12-18",
           "url": "https://x/10.pdf", "title": "10. ZMO"}
    m = build.build(doc, DOC, parse.plain(DOC, doc, r"\d+/\d+Z/\d{2}"))
    assert (m.id, m.organ, m.body) == ("zmo-jinde-2023-12-18-10", "zmo-jinde", "zmo")
    assert m.resolutions[0]["uid"] == "zmo-jinde-156-10z-23"


def test_own_organs_keep_their_addresses():
    """The web's own organs (Pardubice V: zmo, rmo) keep meeting ids and resolution addresses."""
    import datetime as dt
    d = scrape.Document(body="zmo", year=2025, url="https://x", title="t", number=20, date=dt.date(2025, 12, 17), organ="zmo")
    assert d.meeting_id == "zmo-2025-12-17-20"
    assert scrape.Document(body="zmo", year=2025, url="https://x", title="t", number=20,
                           date=dt.date(2025, 12, 17)).meeting_id == "zmo-2025-12-17-20"


def test_pages_name_another_units_organ(monkeypatch):
    from petka.web import render
    _with_district_organ(monkeypatch)
    assert render.kdo({"organ": "zmo", "body": "zmo"}) == "Zastupitelstvo"
    assert render.kdo({"organ": "rmo", "body": "rmo"}, 2) == "rady"
    assert render.kdo({"organ": "zmo-jinde", "body": "zmo"}) == "Zastupitelstvo městského obvodu Jinde"
    assert render.kdo({"organ": "zmo-jinde", "body": "zmo"}, 2) == "Zastupitelstva městského obvodu Jinde"
    assert render.kdo({"organ": None, "body": "rmo"}) == "Rada"


def test_revocations_with_the_meeting_in_the_number():
    """Ústí and its districts: „258/16R/23“, the organ's name or a page break before the number."""
    from petka.usneseni.relations import links
    t = ("Rada městského obvodu po projednání A) revokuje usnesení č. 258/16R/23 ze 16. schůze Rady "
         "městského obvodu Ústí n. L.- město konané dne 11. října 2023, B) schvaluje …")
    assert links(t, "rmo") == [{"type": "rusi", "target": "258/16R/23", "scope": "cele", "detail": None}]
    t = "A) ruší usnesení Rady městského obvodu Ústí nad Labem - město č. 928/55R/26 ze dne 24. 6. 2026;"
    assert links(t, "rmo")[0]["target"] == "928/55R/26"
    t = "A) revokuje Stránka 3 z 11 Městský obvod Ústí nad Labem - město usn. č. 855/52R/26 z 52. schůze"
    assert links(t, "rmo")[0]["target"] == "855/52R/26"
    t = ("A) revokuje body B) a C) usnesení Zastupitelstva městského obvodu Ústí nad Labem - Neštěmice "
         "č. 180/18Z/26 ze dne 25. 3. 2026")
    assert links(t, "zmo") == [{"type": "rusi", "target": "180/18Z/26", "scope": "cast", "detail": "body B) a C)"}]
    # another resolution's number in between: not a link across two resolutions
    assert links("mění a 687/48R/24 Revokace usnesení č. 657/46R/24", "rmo") == []
    assert links("mění obecně závazná vyhláška č. 3/2022 o místním poplatku", "rmo") == []


def test_history_starts_at_the_configured_date(monkeypatch):
    """`sekce.usneseni.od`: older meetings are neither indexed nor downloaded."""
    import datetime as dt

    from petka.usneseni import pipeline
    cfg = config.get()
    assert pipeline.since() is None
    sekce = dict(cfg.sekce)
    sekce["usneseni"] = config.Sekce(od="2022-10-01")
    monkeypatch.setattr(config, "get", lambda: cfg.model_copy(update={"sekce": sekce}))
    assert pipeline.since() == dt.date(2022, 10, 1)
