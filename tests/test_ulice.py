"""The front page and the street pages (petka.ulice): which streets belong to the obvod, the
search, the streets around, the shaping of the rows and the map, and the pages over fixture data
(every query replaced). The database test skips without one."""

import datetime as dt
import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from petka import db, nav
from petka.spolecne import projekce, slova as cw
from petka.ulice import queries as q, streets as st, web
from petka.usneseni import queries as uq, search as us
from petka.uredni_deska import queries as dq
from petka.web.app import app

D = dt.date
D_ = lambda y, m, d: dt.datetime(y, m, d, 10, 0)
TODAY = D(2026, 11, 12)
NOW = dt.datetime(2026, 11, 12, 14, 0)
NB = "\u00a0"

# a square obvod around (0..1, 0..1) and lines in and around it
SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}


def line(*pts):
    return {"type": "LineString", "coordinates": [list(p) for p in pts]}


def test_streets_in_the_obvod_by_share():
    names = [[1, "Wolkerova"], [2, "Lexova"], [3, "Pražská"], [4, "Daleká"], [5, "Bez čáry"], [6, "Čs. armády"]]
    geoms = {1: line((.2, .5), (.8, .5)),            # inside
             2: line((.5, .2), (.5, .8)),            # inside, crosses Wolkerova
             3: line((.9, .9), (5, .9)),             # 0.1 / 4.1 inside, ~2 %: left out
             4: line((2, 2), (3, 3)),                # outside
             5: None,
             6: line((.5, .8), (.5, 1.2))}           # half inside: on the border, listed
    got = st.in_obvod(names, geoms, SQUARE)
    assert [s.name for s in got] == ["Čs. armády", "Lexova", "Wolkerova"]       # accent-blind order
    assert {s.slug: s.share for s in got} == {"cs-armady": .5, "lexova": 1, "wolkerova": 1}


def test_find():
    names = {"wolkerova": "Wolkerova", "lexova": "Lexova", "sokolovska": "Sokolovská", "k-barvirne": "K Barvírně"}
    assert st.find("WOLKEROVÁ", names) == ["wolkerova"]
    assert st.find("ul. Lexova", names) == ["lexova"]
    assert st.find("ova", names) == ["wolkerova", "lexova"]
    assert st.find("lex", names) == ["lexova"]
    assert st.find("so", names) == ["sokolovska"]
    assert st.find("barv", names) == ["k-barvirne"]
    assert st.find("  ", names) == [] and st.find("Nádražní", names) == []


def test_around_puts_crossing_streets_first():
    every = {s.slug: s for s in st.in_obvod(
        [[1, "Wolkerova"], [2, "Lexova"], [3, "Blízká"], [4, "Vzdálená"]],
        {1: line((.2, .5), (.8, .5)), 2: line((.5, .2), (.5, .9)), 3: line((.2, .52), (.4, .52)),
         4: line((.9, .9), (.95, .95))}, SQUARE)}
    assert [s.name for s in st.around("wolkerova", every)] == ["Lexova", "Blízká", "Vzdálená"]
    assert [s.name for s in st.around("wolkerova", every, n=1)] == ["Lexova"]
    assert st.around("neni", every) == []


# --- shaping -------------------------------------------------------------------------------

def test_short_title_and_charts():
    assert q.short_title("Investiční záměry k realizaci") == "investiční záměry k realizaci"
    assert q.short_title("MHD v ulici") == "MHD v ulici"
    assert q.short_title("Slovo " * 30, 20).endswith("…") and len(q.short_title("Slovo " * 30, 20)) <= 21
    y = q.resolution_years([{"date": D(2019, 1, 1)}, {"date": D(2026, 3, 1)}], TODAY)
    assert ([x["abbr"] for x in y["cols"][::8]], len(y["cols"])) == (["2018", "2026"], 9) and "2019 1" in y["label"]
    assert y["cols"][1]["n"] == y["cols"][1]["done"] == 1 and q.resolution_years([], TODAY) is None
    assert q.resolution_years([{"date": D(2012, 5, 1)}], TODAY)["cols"][0]["abbr"] == "2012"   # older ones: from the first


def test_declension():
    assert [cw.locative(n) for n in ("Jiránkova", "Wolkerova", "Sokolovská", "Josefa Ressla")] == \
        ["v Jiránkově", "ve Wolkerově", "v Sokolovské", "v ulici Josefa Ressla"]
    assert [cw.accusative(n) for n in ("Jiránkova", "Sokolovská", "S. K. Neumanna")] == \
        ["Jiránkovu", "Sokolovskou", "ulici S. K. Neumanna"]


def test_only_resolutions_that_name_the_street():
    """The words alone say nothing: „budova“ is not the street Budov (petka.ulice.zminky)."""
    try:
        with db.pool().connection() as conn:
            conn.execute("""INSERT INTO meetings (id, body, organ, term, number, kind, date, place, source_url, source_title, status, issues, model_notes, present, excused, absent, parsed_via)
                            VALUES ('t-zm', 'zmo', 'zmo', '2026-2030', 1, 'radne', '2026-01-01', NULL, 'https://x', 'x', 'ok', '[]', '[]', '{}', '{}', '{}', 'plain')""")
            for i, text in enumerate(("oprava v ulici Budov", "Budova úřadu", "prodej budovy", "v k. ú. Budov u Svádova")):
                conn.execute("""INSERT INTO resolutions (uid, number, meeting_id, body, organ, date, seq, text, status, verbs, tsv)
                                VALUES (%s, %s, 't-zm', 'zmo', 'zmo', '2026-01-01', %s, %s, 'prijato', '{}', to_tsvector('simple', f_unaccent(lower(%s))))""", (f"t-{i}", f"{i}/t", i, text, text))
    except Exception as e:
        pytest.skip(f"no local database ({type(e).__name__})")
    try:
        rows, n = q.resolutions("Budov")
        assert n == 1 and [r["uid"] for r in rows] == ["t-0"]
    finally:
        with db.pool().connection() as conn:
            conn.execute("DELETE FROM meetings WHERE id = 't-zm'")


# --- the pages over fixtures ---------------------------------------------------------------

STREETS = st.in_obvod([[1, "Wolkerova"], [2, "Lexova"], [3, "Josefa Ressla"]],
                      {1: line((15.755, 50.026), (15.763, 50.026)), 2: line((15.759, 50.022), (15.759, 50.03)),
                       3: line((15.753, 50.024), (15.758, 50.024))},
                      {"type": "Polygon", "coordinates": [[[15.7, 49.9], [15.9, 49.9], [15.9, 50.1], [15.7, 50.1], [15.7, 49.9]]]})


OOP = "VV - OOP stanovení přechodné úpravy provozu na pozemních komunikacích v Pardubicích - "


def notice(id, title, kind="doprava", published=D(2026, 11, 4), a=None, b=None, what=None):
    return {"id": id, "title": title, "kind": kind, "published": published, "valid_from": a, "valid_to": b, "what": what}


NOTICES = [
    notice("n1", OOP + "Lexova", a=D(2026, 11, 10), b=D(2026, 11, 20), what="Uzavřená stezka kvůli stavebním pracím"),
    notice("n2", OOP + "Wolkerova", b=D(2026, 11, 11), a=D(2026, 11, 5), what="Zábrany"),           # over
    notice("n3", OOP + "Wolkerova", a=D(2026, 11, 20), b=D(2026, 12, 1), what="Zábrany"),           # starts too late
    notice("n4", "Změna rozhodnutí - povolení stavby - chodníky Wolkerova", "stavby", D(2026, 11, 10)),
    notice("n5", OOP + "Josefa Ressla", published=D(2026, 11, 3)),                                  # not read
    notice("n6", OOP + "Nádražní", a=D(2026, 11, 10), b=D(2026, 11, 20)),                            # not in the obvod
]


CLOSURE = {"id": "uz0", "street": "Wolkerova", "what": "oprava povrchu", "when": f"1.{NB}11. – 30.{NB}11.{NB}2026",
           "box": f"do 30.{NB}11.", "date": D(2026, 11, 1), "order": (False, D(2026, 11, 30)), "closed": True,
           "href": "/verejny-prostor/uzavirky#uz-7", "traffic": True, "nid": None, "kind": "doprava",
           "label": "Uzavírka: Wolkerova, oprava povrchu", "lng": 15.758, "lat": 50.026, "source": "Uzavírka"}
RECORD = {"zdroj": "zpravy", "klic": "1", "titulek": "Oprava Wolkerovy začne v pondělí", "zdroj_nazev": "Zprávy města",
          "url": "https://mesto.example/1", "zverejneno": dt.datetime(2026, 11, 11, 9), "prvni": dt.datetime(2026, 11, 11, 9)}


def test_dates_on_the_map():
    nb = "\u00a0"
    assert q.days([D(2026, 11, 19), D(2026, 11, 18)]) == f"18. a 19.{nb}11."
    assert q.days([D(2026, 11, 18), D(2026, 11, 19), D(2026, 11, 20)]) == f"18., 19. a 20.{nb}11."
    assert q.days([D(2026, 11, 30), D(2026, 12, 1)]) == f"30.{nb}11. a 1.{nb}12."
    assert q.period(D(2026, 11, 16), D(2026, 12, 16)) == f"16.{nb}11. – 16.{nb}12.{nb}2026"
    assert q.period(D(2026, 11, 15), D(2028, 8, 31)) == f"15.{nb}11.{nb}2026 – 31.{nb}8.{nb}2028"
    assert q.period(D(2026, 11, 5), D(2026, 11, 5)) == f"5.{nb}11.{nb}2026"
    assert q.short_until(D(2026, 11, 20), D(2027, 1, 7), TODAY) == f"od 20.{nb}11."
    assert q.short_until(D(2026, 11, 3), D(2026, 12, 11), TODAY) == f"do 11.{nb}12."
    assert q.short_until(D(2026, 11, 3), D(2028, 8, 31), TODAY) == f"do 31.{nb}8.{nb}2028"


def test_board_marks():
    marks = q.board_marks(NOTICES, {s.slug: s for s in STREETS}, TODAY)
    assert [(m["nid"], m["street"]) for m in marks] == [("n4", "Wolkerova"), ("n1", "Lexova"), ("n5", "Josefa Ressla")]
    wol, lex, jr = marks
    assert (lex["what"], lex["when"], lex["box"]) == ("Uzavřená stezka kvůli stavebním pracím",
                                                     "10.\u00a011. – 20.\u00a011.\u00a02026", "do 20.\u00a011.")
    assert lex["label"] == "Dopravní omezení: Lexova, Uzavřená stezka kvůli stavebním pracím, 10.\u00a011. – 20.\u00a011.\u00a02026"
    assert (wol["what"], wol["when"], wol["traffic"]) == ("Stavby a řízení: změna rozhodnutí, povolení stavby, chodníky",
                                                         "vyvěšeno 10.\u00a011.", False)
    assert (jr["what"], jr["when"]) == ("Přechodná úprava provozu", "vyvěšeno 3.\u00a011.")
    from shapely.geometry import Point, shape
    on = shape(next(s for s in STREETS if s.name == "Lexova").geometry)
    assert on.distance(Point(lex["lng"], lex["lat"])) < 1e-9                   # on the street's line
    assert Point(lex["lng"], lex["lat"]).distance(Point(wol["lng"], wol["lat"])) >= q.CLEAR   # clear of the other mark
    # two marks on one street don't sit on each other
    two = q.board_marks([NOTICES[0], notice("n7", OOP + "Lexova", a=TODAY, b=TODAY, what="Jiné")],
                        {s.slug: s for s in STREETS}, TODAY)
    assert two[0]["lat"] != two[1]["lat"]


def test_lasting_signs_are_no_closure():
    """„Místní úprava“ is a lasting change of signs, the map must not call it a restriction."""
    m, = q.board_marks([notice("n9", "EUD - DZ - MÚ - VP - Lexova")], {s.slug: s for s in STREETS}, TODAY)
    assert m["what"] == "Trvalá změna dopravního značení" and m["label"].startswith("Dopravní značení: Lexova")


def test_board_marks_keep_clear():
    lex = next(s for s in STREETS if s.name == "Lexova")
    free = q.board_marks([NOTICES[0]], {lex.slug: lex}, TODAY)[0]
    moved = q.board_marks([NOTICES[0]], {lex.slug: lex}, TODAY, avoid=[{"type": "Point", "coordinates": [free["lng"], free["lat"]]}])[0]
    assert (moved["lng"], moved["lat"]) != (free["lng"], free["lat"])


def test_rows_newest_first_with_resolutions_notices_closures_and_records():
    res = q.resolution_row({"uid": "u", "number": "310/2026 R", "body": "rmo", "date": D(2026, 9, 23), "title": "Asfalt",
                            "agenda_title": None, "status": "castecne"}, TODAY)
    assert (res["sub"], res["status"]) == (f"rada, usnesení 310/2026{NB}R", ("částečně", "st st-part"))
    marks = q.board_marks(NOTICES, {s.slug: s for s in STREETS if s.name == "Lexova"}, TODAY)
    n = q.notice_row(marks[0], TODAY)
    assert (n["title"], n["sub"], n["status"], n["href"]) == ("Uzavřená stezka kvůli stavebním pracím",
        f"úřední deska, 10.{NB}11. – 20.{NB}11.{NB}2026", (f"do 20.{NB}11.", "st"), "/radnice/uredni-deska/n1")
    uz = q.closure_row(CLOSURE, TODAY)
    assert (uz["key"], uz["kind"], uz["title"], uz["status"], uz["open"]) == \
        ("duz0", "uz", "Uzavírka: oprava povrchu", (f"do 30.{NB}11.", "st st-no"), True)
    rec = q.record_row(RECORD, TODAY)
    assert (rec["key"], rec["title"], rec["sub"], rec["href"], rec["ext"]) == \
        ("szpravy:1", "Oprava Wolkerovy začne v pondělí", "Zprávy města", "https://mesto.example/1", True)
    rows = q.rows([res], [n], [uz], [rec])
    assert [r["kind"] for r in rows] == ["zdroj", "deska", "uz", "res"]
    assert q.current(rows, TODAY)[0]["kind"] == "zdroj" and uz in q.current(rows, TODAY)   # a closure going on is current


def test_board_marks_speak_with_the_card():
    card = dict(NOTICES[0], card="Stezka v Lexově bude měsíc zavřená")
    annex = dict(notice("n8", OOP + "Lexova", a=D(2026, 11, 10), b=D(2026, 11, 20), what="Zábrany"), owner="n1",
                 card="Stezka v Lexově bude měsíc zavřená")
    marks = q.board_marks([card, annex], {s.slug: s for s in STREETS}, TODAY)
    assert [(m["nid"], m["what"]) for m in marks] == [("n1", "Stezka v Lexově bude měsíc zavřená")]   # one mark, one link


@pytest.fixture
def fixture(monkeypatch):
    res = [{"uid": "310-2026-r", "number": "310/2026 R", "body": "rmo", "date": D(2026, 9, 23),
            "title": "Přímé zadání opravy asfaltu", "agenda_title": None,
            "mainvote": {"pro": 5, "proti": 0, "zdrzel": 0, "nehl": 0, "quorum": 3, "parts": 0, "whole": True}}]

    class Hit:
        def __init__(self, row):
            self.row = row
    monkeypatch.setattr(st, "streets", lambda obvod: {s.slug: s for s in STREETS})
    monkeypatch.setattr(q, "resolutions", lambda name, names=(): (res, 19) if name == "Wolkerova" else ([], 0))
    monkeypatch.setattr(q, "notices_posted", lambda name, names=(): 0)
    monkeypatch.setattr(q, "place_notices", lambda: NOTICES)
    monkeypatch.setattr(us, "search", lambda *a, **kw: ([Hit(res[0])], {"total": 1}))
    monkeypatch.setattr(uq, "stats", lambda: {"resolutions": 1026, "meetings": 184, "first_date": D(2018, 1, 10)})
    monkeypatch.setattr(dq, "stats", lambda: {"posted_vlastni": 75, "posted": 303})
    monkeypatch.setattr(web, "_now", lambda: NOW)
    monkeypatch.setattr(web, "_closures", lambda obvod, today: [])      # NDIC's: tests/test_uzavirky.py
    monkeypatch.setattr(web, "_street_closures", lambda obvod, name, today: [])
    monkeypatch.setattr(web, "_records", lambda name, today, names=(): [])
    monkeypatch.setattr(web, "_news", lambda request: [])


def get(path, **kw):
    return TestClient(app).get(path, headers={"host": "otevrenapetka.cz"}, follow_redirects=False, **kw)


def test_front_page(fixture):
    r = get("/")
    assert r.status_code == 200
    h = r.text
    for s in ("Co se děje v Pardubicích V?", "Podívejte se na svou ulici",
              'action="/verejny-prostor/ulice"', '<option value="Wolkerova">', '<h2 id="dash-h" class="dash-h">Aktuálně</h2>',
              "Na úřední desce", '<span>Wolkerova</span><span class="ak-d">vyvěšeno 10.\u00a011.</span>',
              "Dopravní omezení", "z NDIC a z úřední desky", '<span>Lexova</span><span class="ak-d">do 20.\u00a011.</span>',
              "<i class=\"ak-lg-mk ak-mk-t\"></i>dopravní omezení</span>", "další oznámení z úřední desky, ikona podle druhu",
              "<b>1\u00a0026</b> usnesení", "<b>75</b> oznámení visí", "Kde získáváme informace?", '<li><a href="/zdroje#uredni-desky">Úřední deska</a></li>',
              "Kdo za tím stojí a proč", "Připraveno pro agenty", "aktualne.js"):
        assert s in h, s
    for s in ("Celý obvod", "Co se děje</h3>", "Nádražní", "Blokové čištění", "Dukla", "Wolkerovy", "hero-dukla",
              "Nově zveřejněno"):
        assert s not in h, s
    d = json.loads(h.split('id="ak-json">')[1].split("</script>")[0])
    assert set(d) == {"marks"}
    assert [(m["street"], m["traffic"]) for m in d["marks"]] == [("Wolkerova", False), ("Lexova", True), ("Josefa Ressla", True)]
    assert "aria-current" not in h.split('class="l1"')[1].split("</nav>")[0]      # no area is current
    assert 'Smlouvy</a><span class="ak-n">připravujeme</span>' in h
    assert h.count("připravujeme</span>") == sum(i.soon for g in nav.SHOWN for i in g.items)   # areas of the header


def test_front_page_shows_the_newest_records(fixture, monkeypatch):
    monkeypatch.setattr(web, "_news", lambda request: [dict(RECORD, sekce_url=None)])
    h = get("/").text
    assert "Nově zveřejněno" in h and 'href="https://mesto.example/1" rel="noopener">Oprava Wolkerovy začne v pondělí</a>' in h
    assert "Zprávy města, 11. 11." in h and 'href="/novinky">Všechny novinky' in h


def test_search_redirects_or_lists(fixture):
    r = get("/verejny-prostor/ulice", params={"q": "WOLKEROVÁ"})
    assert r.status_code == 303 and r.headers["location"] == "/verejny-prostor/ulice/wolkerova"
    r = get("/verejny-prostor/ulice", params={"q": "ova"})
    assert r.status_code == 200 and "je víc" in r.text and 'href="/verejny-prostor/ulice/lexova"' in r.text
    r = get("/verejny-prostor/ulice", params={"q": "Nádražní", "z": "uvod"})      # from the front page: back there
    assert r.status_code == 303 and r.headers["location"] == "/?ulice=N%C3%A1dra%C5%BEn%C3%AD#hledat"
    r = get("/verejny-prostor/ulice", params={"q": "Nádražní"})                    # from the Ulice page: the hint there
    assert r.status_code == 200 and "Tahle ulice v Pardubicích V není." in r.text
    h = get("/verejny-prostor/ulice").text
    assert "Co se děje v mé ulici?" in h and "Všechny ulice obvodu" in h and 'href="/verejny-prostor/ulice/wolkerova"' in h
    h = get("/", params={"ulice": "Nádražní"}).text
    assert "Tahle ulice v Pardubicích V není." in h and 'value="Nádražní"' in h


def test_street_page(fixture, monkeypatch):
    from petka.ulice import web as ulice_web
    monkeypatch.setattr(ulice_web, "_closures_known", lambda: False)      # never downloaded: we don't know, and say so
    h = get("/verejny-prostor/ulice/wolkerova").text
    assert "<b>zatím bez dat</b>" in h and "se ještě nestáhla" in h and "bez uzavírek" not in h
    monkeypatch.setattr(ulice_web, "_closures_known", lambda: True)
    r = get("/verejny-prostor/ulice/wolkerova")
    assert r.status_code == 200
    h = r.text
    m = h.split('<main id="obsah"', 1)[1].split("</main>", 1)[0]
    for s in ("<h1>Wolkerova</h1>", "Co se o ulici rozhodlo, co o ní visí na úřední desce a co se v ní děje.",
              'data-pd-tile="usneseni" aria-controls="ul-panel" aria-expanded="true"',
              'data-pd-tile="deska" aria-controls="ul-panel" aria-expanded="false"',
              'data-pd-tile="uzavirky" aria-controls="ul-panel" aria-expanded="false"', "<b>bez uzavírek</b>",
              "<b>19 usnesení</b><span>rady a zastupitelstva, která ulici zmiňují</span>", '<h3 class="side-h">Naposledy</h3>',
              'href="/verejny-prostor/ulice/wolkerova?radky=vse#aktualne">Všech 19 usnesení', "kpi.js",
              '<h2 id="ul-akt-h">Na mapě</h2>', "Odkud to víme", "Stavby a řízení: změna rozhodnutí",
              "Všechno k ulici Wolkerova", '<li><a href="/radnice/uredni-deska?q=Wolkerova">Úřední deska</a><span class="ak-n">',
              'href="/verejny-prostor/uzavirky"', "Okolní ulice", '<li><a href="/verejny-prostor/ulice/lexova">Lexova</a></li>',
              'href="/muj-prehled?ulice=wolkerova">Sledovat ulici', 'data-icons="/static/deska-ikony.svg', "petkamap.js", "ulice.js"):
        assert s in h, s
    for s in ("Městský obvod Pardubice V", "Blokové čištění", "Dej Tip", "podnět", "Odpady", "cisteni", "crumbs"):
        assert s not in m, s
    keys = re.findall(r'<li data-row="([^"]+)"', m)
    assert keys == ["dm0"]                       # the last 30 days and what is to come
    allkeys = re.findall(r'<li data-row="([^"]+)"', get("/verejny-prostor/ulice/wolkerova?radky=vse").text)
    assert allkeys == ["dm0", "z310-2026-r"]     # ?radky=vse: everything, newest first
    d = json.loads(h.split('id="ul-map-json">')[1].split("</script>")[0])     # the map shows what the rows show
    assert set(d) == {"street", "marks"}
    assert [(x["row"], x["traffic"]) for x in d["marks"]] == [("dm0", False)] and d["street"]["type"] == "LineString"
    assert get("/verejny-prostor/ulice/neni").status_code == 404


def test_street_page_with_closures_and_records(fixture, monkeypatch):
    monkeypatch.setattr(web, "_street_closures", lambda obvod, name, today: [dict(CLOSURE)] if name == "Wolkerova" else [])
    monkeypatch.setattr(web, "_records", lambda name, today, names=(): [RECORD] if name == "Wolkerova" else [])
    h = get("/verejny-prostor/ulice/wolkerova").text
    m = h.split('<main id="obsah"', 1)[1].split("</main>", 1)[0]
    assert re.findall(r'<li data-row="([^"]+)"', m) == ["szpravy:1", "dm0", "duuz0"]
    assert '<b class="ul-red">1 uzavírka</b>' in m and "Uzavírka: oprava povrchu" in m
    assert 'href="https://mesto.example/1" target="_blank" rel="noopener"' in m and "Zveřejněné záznamy" in m
    d = json.loads(h.split('id="ul-map-json">')[1].split("</script>")[0])
    assert [(x["row"], x["traffic"], x["source"]) for x in d["marks"]] == [("dm0", False, None), ("duuz0", True, "Uzavírka")]


def test_street_page_shows_places_and_events(fixture, monkeypatch):
    """Stops and playgrounds are points of the map and no news; an event stands on its day and on the map."""
    from petka.zdroje import queries as zq
    lng, lat = q.point_on(next(s for s in STREETS if s.name == "Wolkerova").geometry)
    a = {"id": "kal-7", "nazev": "Slavnost ve dvoře", "od": dt.datetime(2026, 11, 14, 17, tzinfo=dt.UTC), "cas": "18:00", "misto": "Dvůr", "lat": lat, "lon": lng}
    monkeypatch.setattr(web.akce, "v_ulici", lambda name, obvod: [a] if name == "Wolkerova" else [])
    monkeypatch.setattr(zq, "mista_u", lambda g: [{"titulek": "Hřiště u školy", "zdroj_nazev": "Hřiště", "lat": lat, "lon": lng}] * 2)
    monkeypatch.setattr(web, "_mista", lambda g: zq.mista_u(g))
    h = get("/verejny-prostor/ulice/wolkerova").text
    d = json.loads(h.split('id="ul-map-json">')[1].split("</script>")[0])
    assert [(m["row"], m["kind"], m["what"]) for m in d["marks"]][-3:] == [
        ("akal-7", "akce", "Slavnost ve dvoře"), ("m0", "misto", "Hřiště u školy"), ("m1", "misto", "Hřiště u školy")]
    assert re.search(r'<li data-row="akal-7" class=" ul-mapped"><a href="/akce/kal-7"', h) and "18:00, Dvůr" in h
    assert 'data-row="m0"' not in h and h.count("Hřiště u školy</span>") == 1                      # the legend names it once


def test_a_resolution_says_whose_it_is(monkeypatch):
    from petka.usneseni import organy
    o = {"rm": SimpleNamespace(nazev="Rada města", zkratka=None), "rmo-x": SimpleNamespace(nazev="Rada obvodu X", zkratka="RMO X")}
    monkeypatch.setattr(organy, "get", o.get)
    monkeypatch.setattr(organy, "nazev", lambda b: o[b].nazev if b in o else "Rada")
    assert [q._body_word(r) for r in ({"body": "rmo", "organ": "rm"}, {"body": "rmo", "organ": "rmo-x"}, {"body": "rmo"})] == ["rada", "RMO X", "rada"]


def test_street_page_rows_beyond_the_first(fixture, monkeypatch):
    many = [{"uid": f"u{i}", "number": f"{i}/2026 R", "body": "rmo", "date": TODAY - dt.timedelta(days=i % 20),
             "title": f"Věc {i}", "agenda_title": None} for i in range(25)]
    monkeypatch.setattr(q, "resolutions", lambda name, names=(): (many, 25) if name == "Wolkerova" else ([], 0))
    m = get("/verejny-prostor/ulice/wolkerova").text
    assert m.count("<li data-row=") == q.ROWS                                    # only what is current, capped
    assert f'aria-current="true">Aktuální <b>{q.ROWS}</b></a>' in m and "Celá historie <b>26</b>" in m
    m = get("/verejny-prostor/ulice/wolkerova?radky=vse").text
    assert m.count("<li data-row=") > q.ROWS and 'aria-current="true">Celá historie <b>' in m
    m = get("/verejny-prostor/ulice/lexova").text                               # nothing decided
    assert "Žádné usnesení ulici nezmiňuje." in m and "<b>žádné usnesení</b>" in m


def test_db_queries():
    try:
        with db.pool().connection() as conn:
            conn.execute("SELECT 1 FROM ruian_cache LIMIT 1")
    except Exception:
        pytest.skip("no local database")
    mo5 = st.streets("mo5")
    if not mo5:
        pytest.skip("RÚIAN not fetched (petka ulice-update)")
    assert "wolkerova" in mo5 and mo5["wolkerova"].share > .9
    assert all(s.share >= projekce.MIN_SHARE for s in mo5.values())
    res, n = q.resolutions("Wolkerova")
    assert n >= len(res) and all(r["date"] for r in res)
    assert isinstance(q.notices_posted("Wolkerova"), int)


def test_current_rows():
    today = dt.date(2026, 11, 13)
    r = lambda kind, d: {"kind": kind, "date": d, "status": ("", "st")}
    rows = [r("deska", dt.date(2026, 11, 26)), r("res", dt.date(2026, 9, 17)), r("zdroj", dt.date(2026, 6, 1))]
    assert [x["date"] for x in q.current(rows, today)] == [dt.date(2026, 11, 26)]     # the last 30 days and what is to come
    going = {**r("uz", dt.date(2025, 4, 10)), "open": True}
    assert q.current(rows + [going], today)[-1] is going           # a closure going on is current, however long ago it began


def test_street_tiles_open_by_detail(fixture):
    m = get("/verejny-prostor/ulice/wolkerova", params={"detail": "deska"}).text
    assert 'data-pd-tile="deska" aria-controls="ul-panel" aria-expanded="true"' in m
    assert '<section data-pd-detail="deska" aria-label="Úřední deska">' in m
    assert '<section data-pd-detail="usneseni" aria-label="Usnesení po letech" hidden>' in m
    assert 'href="?detail=zadny#prehled" data-pd-tile="deska"' in m          # the open tile closes itself
    m = get("/verejny-prostor/ulice/wolkerova", params={"detail": "nesmysl"}).text
    assert 'data-pd-tile="usneseni" aria-controls="ul-panel" aria-expanded="true"' in m
    # a phone starts closed (style.css, kpi.js), unless the address asks for a tile
    assert 'class="kpi-wrap kpi-vychozi"' in m
    assert "kpi-vychozi" not in get("/verejny-prostor/ulice/wolkerova", params={"detail": "usneseni"}).text


def test_common_helpers():
    """petka.spolecne: what several sections share, kept when the Pardubice-only ones left."""
    assert cw.plural(1, "a", "b", "c") + cw.plural(3, "a", "b", "c") + cw.plural(0, "a", "b", "c") == "abc"
    assert cw.until(TODAY, TODAY) == "dnes" and cw.until(TODAY + dt.timedelta(days=5), TODAY) == "za 5 dní"
    assert cw.genitive("Wolkerova") == "Wolkerovy" and cw.genitive("K Barvírně") == "ulice K Barvírně"
    assert cw.dmy(TODAY) == "12. listopadu 2026" and cw.fold("Ústí") == "usti"
    g = projekce.to_m({"type": "Point", "coordinates": [projekce.LON0 + 0.01, projekce.LAT0]})
    assert 600 < g.x < 800 and abs(g.y) < 1e-6                              # ~0.01° of longitude at 50° N
    back = projekce.to_wgs(g)["coordinates"]
    assert abs(back[0] - projekce.LON0 - 0.01) < 1e-6
    assert projekce.centre([line((0, 0), (2, 2))]) == (1, 1) and projekce.centre([]) is None
