"""Úřední deska: parsing the city's OFN JSON (fixtures cut from the real boards on
2026-11-01, private persons' names replaced), the MO V rule, kinds and the fetch."""

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest

from petka.uredni_deska import source
from petka.uredni_deska.queries import tsquery

FIX = Path(__file__).parent / "fixtures" / "uredni_deska"
MO5, MMP = source.BY_ID["mo5"], source.BY_ID["mmp"]


def load(name):
    return json.loads((FIX / f"{name}.json").read_text())


def test_parse_district_board():
    rows = source.parse(load("mo5"), MO5)
    assert [r["id"] for r in rows] == ["mo5-15531", "mo5-15512", "mo5-15416", "mo5-12520"]
    first = rows[0]
    assert first["url"] == "https://pardubice.eu/uredni-deska/obvody?id=15531"
    assert first["title"].startswith("Veřejná vyhláška - oznámení o uložení")
    assert "  " not in first["title"]              # whitespace collapsed
    assert first["published"] == dt.date(2026, 10, 22)
    assert first["valid_until"] == dt.date(2026, 12, 15)
    assert first["reference"] == "9164/2026/OE UMO5/Lu"
    assert first["attachments"] == [{"title": "VVVzorovy", "url": first["attachments"][0]["url"]}]
    assert first["attachments"][0]["url"].endswith(".pdf")
    assert "popis" not in first and "description" not in first   # dates of birth are not kept
    # everything on the district's own board concerns MO V, Magistrát decisions included
    assert all(r["vlastni"] and r["board"] == "mo5" for r in rows)
    assert [r["kind"] for r in rows] == ["doruceni", "doprava", "volby", "rozpocet"]


def test_parse_city_board_flags_only_explicit_mo5():
    rows = {r["title"]: r for r in source.parse(load("mmp"), MMP)}
    mo5 = [t for t, r in rows.items() if r["vlastni"]]
    assert mo5 == [next(t for t in rows if "MO Pardubice V - Nové Jesenčany" in t)]
    rosice = next(r for t, r in rows.items() if "Pardubice VII" in t)
    assert not rosice["vlastni"] and rosice["department"] == "Kancelář tajemníka"
    assert rosice["reference"] is None              # "xxx" in the source
    moa = next(r for t, r in rows.items() if "SO MOA" in t)
    assert len(moa["attachments"]) > 3 and all(a["url"].startswith("https://pardubice.eu/") for a in moa["attachments"])
    old = next(r for r in rows.values() if r["valid_until"] and r["valid_until"].year == 2222)
    assert old["kind"] == "informace"
    assert next(r for t, r in rows.items() if t.startswith("Pozvánka"))["kind"] == "jednani"
    assert next(r for t, r in rows.items() if "Vzorová" in t)["kind"] == "doruceni"


def test_mentions_mo5():
    yes = ["Přerušení dodávky, MO Pardubice V - Nové Jesenčany", "č. j. 9164/2026/OE UMO5/Lu",
           "Usnesení ZMO Pardubice V", "ÚMO 5", "pozemek v městském obvodu Pardubice V",
           "Schválený rozpočet MO Pardubice V na r. 2026"]
    no = ["MO Pardubice VII - Rosice", "MO Pardubice I - Bílé Předměstí", "Pardubice v roce 2026",
          "zařizovací obvod Pardubice-Chlumec", "chodník v obvodu v Pardubicích", "MmP 205861/2026"]
    assert all(source.mentions(None, t) for t in yes), [t for t in yes if not source.mentions(None, t)]
    assert not any(source.mentions(None, t) for t in no), [t for t in no if source.mentions(None, t)]


def test_ofn_variants():
    doc = {"informace": [
        {"iri": "https://example.org/deska/abc", "název": "Plain string title",
         "vyvěšení": {"datum_a_čas": "2026-10-01T08:00:00+02:00"},
         "relevantní_do": {"nespecifikovaný": True},
         "agenda": [{"název": {"cs": "Stavební řízení"}}], "spisová_značka": "SZ 1/2026",
         "zveřejnil": {"název": {"cs": "Odbor dopravy"}}, "dokument": [{"název": {"cs": "bez url"}}]},
        {"url": "https://example.org/no-title"},                 # no title: skipped
        {"url": "https://pardubice.eu/uredni-deska?id=1", "název": {"cs": "A"}},
        {"url": "https://pardubice.eu/uredni-deska?id=1", "název": {"cs": "A again"}},  # duplicate
    ]}
    rows = source.parse(doc, MMP)
    assert len(rows) == 2
    r = rows[0]
    assert r["id"].startswith("mmp-") and len(r["id"]) == 4 + 12
    assert r["title"] == "Plain string title"
    assert r["published"] == dt.date(2026, 10, 1) and r["valid_until"] is None
    assert r["agenda"] == ["Stavební řízení"] and r["file_mark"] == "SZ 1/2026"
    assert r["department"] == "Odbor dopravy" and r["attachments"] == []
    assert rows[1]["id"] == "mmp-1"


def test_kind():
    assert source.kind("Stanovení přechodné úpravy provozu v ulici Jana Palacha") == "doprava"
    assert source.kind("Dražební vyhláška - elektronická dražba") == "drazby"
    assert source.kind("Oznámení č. 28 - nebytové prostory") == "majetek"
    assert source.kind("Vyrozumění o zahájení řízení - Chodník Čechovo nábřeží") == "stavby"
    assert source.kind("Informace o konání ustavujícího zasedání ZMO") == "jednani"
    assert source.kind("Upozornění - odchyt volně žijících koček") == "prostredi"
    assert source.kind("Oznámení o přerušení dodávky elektrické energie, MO Pardubice V") == "energie"
    assert source.kind("Schválený závěrečný účet MO Pardubice V za r. 2025") == "rozpocet"
    assert source.kind("Zápis o výsledku voleb do Zastupitelstva MO Pardubice V") == "volby"
    assert source.kind("Zveřejňování pro ÚSC na úřední desce") == "ostatni"
    # how offices shorten it; MÚ and PÚ alone are also a town office and a land office
    assert source.kind("EUD - DZ- MÚ - VP - ul. Přemyslovců") == "doprava"
    assert source.kind("EÚD - MMÚL - VV - PÚ - havarijní opravy na tepelných rozvodech 2027") == "doprava"
    assert source.kind("MÚ Teplice - zpráva") == source.kind("Státní PÚ - zpráva") == "ostatni"
    assert source.kind("Oznámení záměru města Změna smlouvy") == "majetek"
    assert source.kind("Změna sml.o výpůjčce č. O2026108") == "majetek"
    assert source.kind("Oznámení záměru podle zákona o posuzování vlivů") == "ostatni"
    assert source.kind("Oznámení - peněženka") == source.kind("Oznámení o nalezní věci") == "nalezy"
    assert source.kind("EUD JES: Rodinný dům na p. p. č. 3855/1") == "stavby"
    assert source.kind("Údržba veřejné zeleně, Stříbrníky") == "prostredi"
    assert source.kind("RO 326012 - VYVĚŠENÍ") == "rozpocet"
    # a 106/1999 answer: just a subject, posted for ten years
    assert source.kind("Průměrné platy", dt.date(2019, 12, 2), dt.date(2029, 12, 2)) == "informace"


def test_permanent_order():
    from petka.uredni_deska.measures import permanent
    assert permanent("EUD - DZ - MÚ - VP - ul. Vojanova") and permanent("Stanovení místní úpravy provozu - Lexova")
    assert not permanent("EUD - PÚ - DZ - ul. Důlce") and not permanent("Stanovení přechodné úpravy provozu")


def test_tsquery():
    assert tsquery("Jesničánky") == "jesnican:*"            # accents off, ending off, prefix
    assert tsquery("rozpočet 2026", "|") == "rozpoc:* | 2026:*"
    assert tsquery("a v na") is None


def test_fetch_conditional_and_304():
    seen = {}

    def handler(request: httpx.Request):
        seen.update(request.headers)
        if request.headers.get("if-none-match") == '"abc"':
            return httpx.Response(304)
        return httpx.Response(200, content=b'{"informace": []}', headers={"ETag": '"abc"'})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    f = source.fetch(MO5, client=client)
    assert f.status == 200 and f.etag == '"abc"' and f.body.startswith(b"{")
    f = source.fetch(MO5, etag='"abc"', last_modified="Sun, 01 Nov 2026 10:00:00 GMT", client=client)
    assert f.status == 304 and f.etag == '"abc"'
    assert seen["if-modified-since"] == "Sun, 01 Nov 2026 10:00:00 GMT"


def test_same_title_different_reference_are_separate_groups():
    from petka.uredni_deska import digest
    title = "VV - OOP stanovení přechodné úpravy provozu na pozemních komunikacích v Pardubicích - Jana Palacha"
    items = [{"id": "mo5-15510", "board": "mo5", "title": title, "reference": "MmP 204442/2026", "published": "2026-10-20"},
             {"id": "mo5-15626", "board": "mo5", "title": title, "reference": "MmP 211191/2026", "published": "2026-11-04"},
             {"id": "mo5-15628", "board": "mo5", "title": title, "reference": "MmP 211605/2026", "published": "2026-11-04"},
             {"id": "mo5-14303", "board": "mo5", "title": "3. změna rozpočtu MO Pardubice V na r. 2026",
              "reference": "6085/2026/OE UMO5/Kot", "published": "2026-09-01"},
             {"id": "mo5-14305", "board": "mo5", "title": "3. změna rozpočtu MO Pardubice V na r. 2026 - příloha č. 1",
              "reference": "6085/2026/OE UMO5/Kot/p1", "published": "2026-09-01"},
             {"id": "mo5-9001", "board": "mo5", "title": "Výroční zpráva", "reference": "1/2026", "published": "2026-09-01"},
             {"id": "mo5-9002", "board": "mo5", "title": "Výroční zpráva - příloha č. 1", "reference": "", "published": "2026-09-01"}]
    groups = sorted([n["id"] for n in g] for g in digest.groups(items))
    assert groups == [["mo5-14303", "mo5-14305"], ["mo5-15510"], ["mo5-15626"], ["mo5-15628"], ["mo5-9001", "mo5-9002"]]


def test_magistrat_notice_naming_an_mo5_street_concerns_mo5():
    streets = ["Čs. armády", "Jana Palacha", "Benešovo náměstí"]
    yes = ["Návrh stanovení místní úpravy provozu v ulici Čs. armády v Pardubicích",
           "Stanovení přechodné úpravy provozu v ulici JANA PALACHA v Pardubicích"]
    no = ["Návrh stanovení místní úpravy provozu v obci Choteč", "Úprava provozu v ulici Palacha",
          "Návrh stanovení místní úpravy provozu v ulici Kyjevská v Pardubicích"]
    assert all(source.names_street(t, streets) for t in yes)
    assert not any(source.names_street(t, streets) for t in no)


def test_an_mo5_street_inside_a_longer_street_of_the_town_does_not_count():
    """MO V has a street „Svobody“; „Generála Svobody“ in Rosice (MO VII) is another street."""
    streets, town = ["Svobody", "Čs. armády"], ["Svobody", "Generála Svobody", "Čs. armády", "Rybitevská"]
    rosice = ("Oznámení o návrhu místní úpravy na křižovatce ulic Rybitevská a Generála Svobody, "
              "na blízkých účelových komunikacích v Pardubicích, m.č. Rosice nad Labem.")
    assert not source.names_street(rosice, streets, town)
    assert source.names_street("Uzavírka v ulici Svobody v Pardubicích", streets, town)
    assert source.names_street("Křižovatka ulic Generála Svobody a Čs. armády", streets, town)


def test_one_document_on_both_boards_is_one_group_led_by_the_obvod():
    from petka.uredni_deska import digest
    items = [{"id": "mmp-15833", "board": "mmp", "reference": "MmP 230098/2026", "published": "2026-11-24",
              "title": "Návrh stanovení místní úpravy provozu v ulici Čs. armády v Pardubicích"},
             {"id": "mo5-15838", "board": "mo5", "reference": "MmP 230098/2026", "published": "2026-11-24",
              "title": "VV - OOP návrh stanovení místní úpravy provozu na pozemních komunikacích v Pardubicích - Čs. armády"},
             {"id": "mo5-15839", "board": "mo5", "reference": "MmP 230124/2026", "published": "2026-11-24",
              "title": "VV - OOP stanovení přechodné úpravy provozu na pozemních komunikacích v Pardubicích - Čs. armády"}]
    groups = sorted([n["id"] for n in g] for g in digest.groups(items))
    assert groups == [["mo5-15838", "mmp-15833"], ["mo5-15839"]]


def test_related_notices_by_file_number_both_ways():
    from petka.uredni_deska import queries
    temp = {"id": "mo5-15839", "reference": "MmP 230124/2026",
            "digest": {"summary": "Platí do účinnosti trvalé úpravy (č. j. MmP 230098/2026)."}}
    prop = {"id": "mo5-15838", "reference": "MmP 230098/2026", "digest": {"summary": "Návrh trvalé úpravy."}}
    posted = [{"id": "mo5-15839", "board": "mo5", "reference": "MmP 230124/2026", "title": "VV - přechodná",
               "headline": "Od 29. 11. přechodně", "text": "platí do účinnosti trvalé úpravy (č. j. mmp 230098/2026)."},
              {"id": "mmp-15833", "board": "mmp", "reference": "MmP 230098/2026", "title": "Návrh", "headline": None, "text": None},
              {"id": "mo5-15838", "board": "mo5", "reference": "MmP 230098/2026", "title": "VV - návrh",
               "headline": "Návrh: připomínky do 8. 1.", "text": "návrh trvalé úpravy."}]
    rows = queries.related([temp, prop], posted)
    assert rows[0]["related"] == [{"id": "mo5-15838", "reference": "MmP 230098/2026", "title": "Návrh: připomínky do 8. 1."}]
    assert rows[1]["related"] == [{"id": "mo5-15839", "reference": "MmP 230124/2026", "title": "Od 29. 11. přechodně"}]


@pytest.fixture
def board_rows():
    """Four posted MO V notices: new, posted long ago, a long-ago traffic order still in force,
    and a magistrát answer from 2017 (they stay on its board for ten years)."""
    from petka import db
    try:
        db.migrate()
    except Exception:
        pytest.skip("no local database")
    today = dt.date.today()
    rows = [("test-new", "mo5", "Pozvánka na zasedání", today - dt.timedelta(days=5)),
            ("test-budget", "mo5", "Schválená 2. změna rozpočtu MO Pardubice V", today - dt.timedelta(days=170)),
            ("test-order", "mo5", "Stanovení přechodné úpravy provozu", today - dt.timedelta(days=100)),
            ("test-2017", "mmp", "Dotaz k rekonstrukci garáží na Dukle", dt.date(2017, 3, 2))]
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM notices")
        for b in source.BOARDS:
            conn.execute("INSERT INTO notice_boards (id, name, url, page) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                         (b.id, b.name, b.url, b.page))
        for nid, board, title, published in rows:
            conn.execute("""INSERT INTO notices (id, board, url, title, published, kind, vlastni)
                            VALUES (%s, %s, '', %s, %s, 'ostatni', true)""", (nid, board, title, published))
        conn.execute("""INSERT INTO notice_measures (notice_id, attachments, valid_to)
                        VALUES ('test-order', '[]', %s)""", (today + dt.timedelta(days=30),))
    yield
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM notices WHERE id LIKE 'test-%'")


def test_long_posted_notices_are_listed_apart(board_rows):
    """Filip 3. 12. 2026: „na desce nám visí věci z 2017“ – they do hang there, but not as news."""
    from fastapi.testclient import TestClient
    from petka.uredni_deska import queries
    from petka.web.app import app
    def ids(**kw):
        return sorted(r["id"] for r in queries.search(limit=50, **kw)[0])
    assert ids() == ["test-2017", "test-budget", "test-new", "test-order"]      # API, MCP, RSS: all posted
    assert ids(long_term=False) == ["test-new", "test-order"]
    assert ids(long_term=True) == ["test-2017", "test-budget"]
    c = TestClient(app)
    page = c.get("/radnice/uredni-deska").text
    assert "Pozvánka na zasedání" in page and "garáží na Dukle" not in page
    assert "Další 2 oznámení visí na desce dlouhodobě" in page
    page = c.get("/radnice/uredni-deska?dlouhodobe=1").text
    assert "garáží na Dukle" in page and "Pozvánka na zasedání" not in page
    assert "2 dlouhodobě vyvěšená oznámení" in page


# --- boards from the configuration (any format) ------------------------------------------------

def test_boards_come_from_the_configuration():
    """`sekce.uredni-deska.zdroje` names the boards; the obvod's own board (its source's only unit)
    concerns the web's obvod as a whole."""
    assert [b.id for b in source.BOARDS] == ["mo5", "mmp"]
    assert MO5.vlastni and MO5.ofn and MO5.short == "MO Pardubice V" and source.own("mo5")
    assert not MMP.vlastni and MMP.short == "magistrát" and not source.own("mmp")
    assert source.hosts() == "pardubice.eu"


def test_board_on_a_web_page_gives_notices():
    """A board read by CSS selectors (Ústí): title, link, dates, the file number from the title;
    the obvod named by its name, not just any „obvod“."""
    from petka.zdroje.model import Zdroj
    z = Zdroj(id="deska-mesta", nazev="Úřední deska magistrátu", druh="oznameni",
              stahovani={"url": "https://www.example.org/deska/", "format": "html"},
              mapovani={"polozky": ".row", "titulek": "div:nth-child(3) > a", "url": "div:nth-child(3) > a@href",
                        "text": "div:nth-child(3) em", "zverejneno": "div:nth-child(1)", "do": "div:nth-child(2)"})
    b = source.board(z)
    page = """<meta charset="utf-8"><div class="row"><div>16.12.2026</div><div>2.1.2027</div>
      <div><a href="/p.php?did=1">Veřejná vyhláška č.j.: MMUL/ODM/SÚ/501794/2026/GuKa</a><em>uzavírka ulice</em></div></div>
      <div class="row"><div>18.12.2026</div><div>8.1.2027</div>
      <div><a href="/p.php?did=2">Oznámení o nalezení věci</a><em>pro MO Pardubice V</em></div></div>""".encode()
    a, c = source.rows(source.Fetched(200, page, encoding="utf-8"), b)
    assert a["id"].startswith("deska-mesta-") and a["url"] == "https://www.example.org/p.php?did=1"
    assert (a["published"], a["valid_until"]) == (dt.date(2026, 12, 16), dt.date(2027, 1, 2))
    assert a["reference"] == "MMUL/ODM/SÚ/501794/2026/GuKa" and a["attachments"] == []
    assert not a["vlastni"] and c["vlastni"] and c["kind"] == "nalezy"


def test_default_pattern_names_the_obvod_whole():
    from petka import obvody
    o = obvody.BY_ID["mo5"]
    plain = type(o)(**{**o.__dict__, "params": {}})
    assert source.mentions(plain, "Rozpočet MO Pardubice V") and not source.mentions(plain, "MO Pardubice VII")
    assert source.mentions(obvody.TOWN_UNIT, "cokoli")          # the whole town takes every notice


def test_board_sources_are_fetched_by_the_board_task():
    """A board's source has no `zdroj-<id>` task of its own: `deska` fetches it."""
    from petka import config
    from petka.beh import ulohy
    text = (Path(__file__).parents[1] / "config" / "priklady" / "usti.yaml").read_text()
    cfg = config.parse(text.replace("  - id: deska-mesto\n", '  - id: deska-mesto\n    rozvrh: "17 * * * *"\n'))
    assert next(z for z in cfg.zdroje if z.id == "deska-mesto").rozvrh
    names = {u.name for u in ulohy.sestavit(cfg, {"zdroj", "deska-update"})}
    assert "deska" in names and "zdroj-zpravy-mesto" in names
    assert not any(n.startswith("zdroj-deska-") for n in names)


def test_links_and_days_of_a_board():
    """Only http(s) links go on the page; the notice stays (its id comes from the address as it was).
    A time in UTC counts as the local day."""
    doc = {"informace": [{"url": "javascript:alert(1)", "název": {"cs": "Podvržené"}, "vyvěšení": {"datum_a_čas": "2026-10-22T22:30:00Z"},
                          "dokument": [{"url": "JAVASCRIPT:x"}, {"url": "/p.pdf"}]}]}
    [r] = source.parse(doc, MO5)
    assert r["url"] == "" and r["id"] == source.notice_id("mo5", "javascript:alert(1)")
    assert [a["url"].rsplit("/", 1)[-1] for a in r["attachments"]] == ["p.pdf"] and r["attachments"][0]["url"].startswith("https://")
    assert r["published"] == dt.date(2026, 10, 23)
    from petka.web.render import tpl
    m = tpl.env.get_template("uredni_deska/_macros.html").module
    n = {**r, "redacted": False, "kind_label": "Ostatní", "removed_at": None, "board_obvod": True}
    assert "<h3>Podvržené</h3>" in str(m.official(n, files=False))


def test_a_changed_board_is_downloaded_whole(monkeypatch):
    """The saved ETag is used only while the board's configuration is what it was (ID-005)."""
    from petka.uredni_deska import jobs
    asked = []
    monkeypatch.setattr(source, "fetch", lambda b, etag, lm, client: asked.append((etag, lm)) or source.Fetched(304))
    conn = type("C", (), {"execute": lambda self, *a: None})()
    for ot in (source.otisk(MO5), "jiný", None):
        jobs._unit(MO5, {"etag": '"v1"', "last_modified": "x", "otisk": ot}).run(conn, None)
    assert asked == [('"v1"', "x"), (None, None), (None, None)]


def test_cards_read_the_database_not_the_public_address(board_rows, monkeypatch):
    """The same notices as the API gives, without a request to PUBLIC_URL (ID-003): it may ask for a
    password (a closed pilot) or not answer yet."""
    from fastapi.testclient import TestClient
    from petka.uredni_deska import digest
    from petka.web.app import app
    c = TestClient(app)
    api = c.get("/api/v1/uredni-deska/notices?limit=100").json()["results"]
    one = c.get("/api/v1/uredni-deska/notices/test-new").json()

    def no_web(*a, **k):
        raise AssertionError("no request to the public address")
    monkeypatch.setattr(digest.httpx, "Client", no_web)
    monkeypatch.setattr(digest, "PUBLIC_URL", "http://127.0.0.1:1")
    got = digest.notices()
    new = lambda n: {k: v for k, v in n.items() if k != "is_mo5"}          # the API adds the old name
    assert len(got) == 4 and got == [new(n) for n in api]
    assert digest._group_of({"notice_id": "test-new", "members": ["neznámé"]}) == [new(one)]
    old = c.get("/api/v1/uredni-deska/notices?limit=100&mo5=false").json()                  # deprecated, still works
    assert old == c.get("/api/v1/uredni-deska/notices?limit=100&jen_jednotka=false").json() and old["total"] >= 4
    assert all(n["is_mo5"] == n["vlastni"] for n in old["results"])
    s = c.get("/api/v1/uredni-deska/boards").json()
    assert s["posted_mo5"] == s["posted_vlastni"]
    with pytest.raises(LookupError):
        digest._group_of({"notice_id": "neznámé"})
    done = []
    monkeypatch.setattr(digest, "_settle", lambda g, **k: done.append(g[0]["id"]) or {"id": g[0]["id"], "state": "vydano"})
    store = type("S", (), {"ids": lambda self: set(), "cards": lambda self, published: []})()
    digest.auto(store=store, writer=object(), reviewer=object())
    assert sorted(done) == ["test-2017", "test-budget", "test-new", "test-order"]


def test_cards_written_elsewhere_read_the_public_api(monkeypatch):
    """Without a database, or with --z-webu, the notices come over HTTP, page by page."""
    import argparse
    import httpx
    from petka.uredni_deska import cli, digest
    asked = []

    def handler(request):
        asked.append(str(request.url))
        if request.url.path.endswith("/notices"):
            off = int(request.url.params["offset"])
            return httpx.Response(200, json={"total": 150, "results": [{"id": f"n{i}"} for i in range(off, min(off + 100, 150))]})
        return httpx.Response(200, json={"id": "n1"})
    real = httpx.Client
    monkeypatch.setattr(digest.httpx, "Client", lambda **k: real(transport=httpx.MockTransport(handler), **k))
    monkeypatch.setattr(digest, "Z_WEBU", False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert len(digest.notices()) == 150 and len(asked) == 2 and asked[0].startswith(digest.PUBLIC_URL)
    monkeypatch.setenv("DATABASE_URL", "postgresql://nikde")
    monkeypatch.setattr(digest, "drafts", lambda ids=None: digest._group_of({"notice_id": "n1"}))
    p = argparse.ArgumentParser()
    cmd = next(x for x in cli.COMMANDS if x.name == "deska-drafts")
    cmd.args(p)
    assert cmd.run(p.parse_args(["--z-webu"])) == 0 and len(asked) == 3


def test_stored_notices_get_todays_kinds():
    """A board that has not changed sends nothing again: the stored kinds follow the rules anyway.
    A taken-down delivery without its title keeps its kind."""
    from petka import db
    from petka.uredni_deska import jobs, queries
    try:
        with db.pool().connection(timeout=2) as conn:
            conn.execute("SELECT 1")
    except Exception:
        pytest.skip("no local database")
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM notices")
        conn.execute("INSERT INTO notice_boards (id, name, url, page) VALUES ('mo5', 'x', 'x', 'x') ON CONFLICT DO NOTHING")
        for i, title, kind, redacted in (("test-1", "EUD - PÚ - DZ - ul. Důlce", "ostatni", False),
                                         ("test-2", "Doručení písemnosti", "doruceni", True),
                                         ("test-3", "Zrušení obvodů", "ostatni", False),
                                         ("test-4", "Zrušení obvodů II", "ostatni", False)):
            conn.execute("""INSERT INTO notices (id, board, url, title, published, kind, vlastni, redacted)
                            VALUES (%s, 'mo5', '', %s, current_date, %s, true, %s)""", (i, title, kind, redacted))
        conn.execute("UPDATE notices SET title = 'Oznámení' WHERE id = 'test-2'")
        assert jobs.reclassify(conn) == 1 and jobs.reclassify(conn) == 0
        kinds = {r["id"]: r["kind"] for r in conn.execute("SELECT id, kind FROM notices")}
    try:
        assert kinds == {"test-1": "doprava", "test-2": "doruceni", "test-3": "ostatni", "test-4": "ostatni"}
        assert [k["kind"] for k in queries.kinds()][-1] == "ostatni"      # last, though the most common
    finally:
        with db.pool().connection() as conn:
            conn.execute("DELETE FROM notices WHERE id LIKE 'test-%'")
