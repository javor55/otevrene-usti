"""Configured sources (ADR 0004): every format reads its items, the mapping makes records, a
try runs without a database, and a download stores, updates and takes down records."""

import datetime as dt
import json
import types

import httpx
import psycopg
import pytest

from petka import config, db
from petka.zdroje import formaty, jobs
from petka.spolecne import cas
from petka.zdroje.model import Zdroj


def praha(*a) -> dt.datetime:
    return dt.datetime(*a, tzinfo=cas.pasmo())


def zdroj(fmt: str, **kw) -> Zdroj:
    mapovani = kw.pop("mapovani", {"titulek": "title"})
    return Zdroj.model_validate({"id": "test", "nazev": "Test", "druh": "akce",
                                 "stahovani": {"url": "https://example.org/data", "format": fmt, **kw.pop("stahovani", {})},
                                 "mapovani": mapovani, **kw})


OFN = {"@context": "https://ofn.gov.cz/úřední-desky/2021-07-20/kontexty/úřední-deska.jsonld", "typ": "Úřední deska",
       "informace": [
           {"typ": "Digitální objekt", "iri": "https://ex.org/deska/1", "url": "https://ex.org/deska/1",
            "název": {"cs": "Oznámení o uzavírce"}, "vyvěšení": {"datum": "2026-12-01"},
            "relevantní_do": {"datum": "2026-12-31"}, "číslo_jednací": "MMUL/1/2026",
            "dokument": [{"název": {"cs": "Příloha"}, "url": "https://ex.org/p.pdf"}]},
           {"typ": "Digitální objekt", "url": "https://ex.org/deska/2"},           # no title: skipped
       ]}


def test_ofn_board_needs_no_mapping():
    recs = formaty.records(json.dumps(OFN).encode(), zdroj("ofn-uredni-deska", mapovani={}))
    assert len(recs) == 1
    r = recs[0]
    assert (r.klic, r.titulek, r.druh) == ("https://ex.org/deska/1", "Oznámení o uzavírce", "akce")
    assert r.plati_od == praha(2026, 12, 1) and r.plati_do == praha(2026, 12, 31)
    assert r.atributy["cislo_jednaci"] == "MMUL/1/2026" and r.atributy["typ"] != "doruceni"
    assert r.atributy["dokumenty"] == [{"nazev": "Příloha", "url": "https://ex.org/p.pdf"}]


def test_json_paths_and_attributes():
    doc = {"data": {"items": [{"id": 7, "name": {"cs": "Koncert"}, "place": {"gps": [50.66, 14.03]},
                               "price": 100, "secret": "x"}]}}
    z = zdroj("json", mapovani={"polozky": "data.items[*]", "klic": "id", "titulek": "name",
                                "lat": "place.gps[0]", "lon": "place.gps[1]",
                                "atributy": {"cena": "price", "tajne": "secret"}}, neukladat=["tajne"])
    [r] = formaty.records(json.dumps(doc).encode(), z)
    assert (r.klic, r.titulek, r.lat, r.lon) == ("7", "Koncert", 50.66, 14.03)
    assert r.atributy == {"cena": 100}                      # `neukladat` never stored


def test_csv_with_czech_dates_and_semicolons():
    body = "Název;Datum;Místo\nTrhy;1. 3. 2026 9:30;Mírové náměstí\n;2. 3. 2026;\n".encode("cp1250")
    z = zdroj("csv", stahovani={"kodovani": "cp1250", "oddelovac": ";"},
              mapovani={"titulek": "Název", "od": "Datum", "adresa": "Místo"})
    [r] = formaty.records(body, z)                           # the row without a name is skipped
    assert (r.titulek, r.plati_od, r.adresa) == ("Trhy", praha(2026, 3, 1, 9, 30), "Mírové náměstí")
    assert len(r.klic) == 20                                 # no key in the source: from the content


def test_rss_and_atom():
    rss = b"""<rss version="2.0"><channel><item><title>Novinka</title><link>https://ex.org/a</link>
              <guid>a1</guid><pubDate>Tue, 01 Dec 2026 10:00:00 +0100</pubDate></item></channel></rss>"""
    z = zdroj("rss", mapovani={"klic": "guid", "titulek": "title", "url": "link", "zverejneno": "pubDate"})
    [r] = formaty.records(rss, z)
    assert (r.klic, r.url, r.zverejneno.isoformat()) == ("a1", "https://ex.org/a", "2026-12-01T10:00:00+01:00")
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>e1</id><title>Zpr\xc3\xa1va</title>
               <link href="https://ex.org/e"/><updated>2026-12-02T08:00:00Z</updated></entry></feed>"""
    z = zdroj("rss", mapovani={"klic": "id", "titulek": "title", "url": "link/@href", "zverejneno": "updated"})
    [r] = formaty.records(atom, z)
    assert (r.klic, r.titulek, r.url) == ("e1", "Zpráva", "https://ex.org/e")


def test_geojson_points_and_shapes():
    doc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [14.03, 50.66]}, "properties": {"n": "Bod"}},
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[14, 50], [14.1, 50.1]]},
         "properties": {"n": "Úsek"}}]}
    a, b = formaty.records(json.dumps(doc).encode(), zdroj("geojson", mapovani={"titulek": "properties.n"}))
    assert (a.lat, a.lon) == (50.66, 14.03)
    assert b.lat is None and b.atributy["geometrie"]["type"] == "LineString"


def test_bad_documents_say_so():
    with pytest.raises(formaty.FormatError, match="není platný json"):
        formaty.records(b"<html>", zdroj("json"))


def test_a_source_needs_a_title_or_text():
    with pytest.raises(ValueError, match="aspoň titulek nebo text"):
        zdroj("json", mapovani={"url": "u"})


def test_config_checks_sources():
    base = ("portal: {nazev: X, zkratka: X, url: https://x}\nuzemi:\n  obec: {id: x, nazev: X, ruian: 1}\n"
            "  mapa: {pmtiles: m, obec: [1, 1, 2, 2], uvod: [1, 1, 2, 2], max: [0, 0, 3, 3]}\n")
    src = "  - {id: a, nazev: A, druh: akce, jednotky: [%s], stahovani: {url: 'https://e', format: rss}, mapovani: {titulek: title}}\n"
    assert config.parse(base + "zdroje:\n" + src % "x").zdroje[0].id == "a"
    with pytest.raises(config.ConfigError, match="neznámá jednotka y"):
        config.parse(base + "zdroje:\n" + src % "y")
    with pytest.raises(config.ConfigError, match="opakují"):
        config.parse(base + "zdroje:\n" + src % "x" + src % "x")


def fake(body: bytes, status: int = 200, headers: dict | None = None, seen: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body, headers=headers or {})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_try_runs_without_a_database():
    out = jobs.zkusit(zdroj("ofn-uredni-deska", mapovani={}), client=fake(json.dumps(OFN).encode()))
    assert out["chyba"] is None and out["pocet"] == 1 and out["zaznamy"][0]["titulek"] == "Oznámení o uzavírce"
    out = jobs.zkusit(zdroj("json"), client=fake(b"", status=500))
    assert out["pocet"] == 0 and "500" in out["chyba"]


def _db():
    try:
        psycopg.connect(db.URL, connect_timeout=2).close()
    except psycopg.OperationalError:
        pytest.skip("no local database")
    return db.connect()


def test_download_stores_updates_and_takes_down():
    with _db() as conn:
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()
        z = zdroj("json", mapovani={"klic": "id", "titulek": "t"})
        t0 = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
        doc = [{"id": i, "t": f"Akce {i}"} for i in range(12)]
        r = jobs.stahnout(z, conn, client=fake(json.dumps(doc).encode(), headers={"etag": '"v1"'}), now=t0)
        assert (r.pocet, r.nove, r.zmenene, r.sejmute) == (12, 12, 0, 0)

        doc[0]["t"] = "Akce 0 – změna"
        seen = []
        r = jobs.stahnout(z, conn, client=fake(json.dumps(doc[:11]).encode(), seen=seen), now=t0 + dt.timedelta(hours=1))
        assert (r.nove, r.zmenene, r.sejmute) == (0, 1, 1)
        assert seen[0].headers["if-none-match"] == '"v1"'          # asks only for a change
        stav = {x["klic"]: x["stav"] for x in conn.execute("SELECT klic, stav FROM zaznamy WHERE zdroj = 'test'")}
        assert stav["11"] == "sejmuto" and stav["0"] == "aktivni"

        with pytest.raises(jobs.Vypadek):                            # 2 of 11: an outage, nothing stored
            jobs.stahnout(z, conn, client=fake(json.dumps(doc[:2]).encode()), now=t0 + dt.timedelta(hours=2))
        assert conn.execute("SELECT count(*) AS n FROM zaznamy WHERE zdroj = 'test' AND stav = 'aktivni'").fetchone()["n"] == 11


def test_a_delivery_taken_down_loses_its_addressee():
    with _db() as conn:
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()
        z = zdroj("ofn-uredni-deska", mapovani={})
        doc = {"informace": [{"iri": "https://ex.org/d/1", "url": "https://ex.org/d/1",
                              "název": {"cs": "Oznámení o možnosti převzetí písemnosti - Jan Novák"},
                              "vyvěšení": {"datum": "2026-12-01"}, "číslo_jednací": "X/1",
                              "dokument": [{"url": "https://ex.org/d.pdf"}]}]}
        t0 = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
        jobs.stahnout(z, conn, client=fake(json.dumps(doc).encode()), now=t0)
        row = conn.execute("SELECT titulek, atributy FROM zaznamy WHERE zdroj = 'test'").fetchone()
        assert "Novák" in row["titulek"] and row["atributy"]["typ"] == "doruceni"     # while it is posted
        jobs.stahnout(z, conn, client=fake(b'{"informace": []}'), now=t0 + dt.timedelta(days=1), force=True)
        row = conn.execute("SELECT titulek, url, stav, atributy FROM zaznamy WHERE zdroj = 'test'").fetchone()
        assert row["titulek"] == jobs.REDACTED_TITLE and row["url"] is None and row["stav"] == "sejmuto"
        assert "dokumenty" not in row["atributy"] and "cislo_jednaci" not in row["atributy"]


def test_download_command_tells_the_run_what_happened(monkeypatch):
    """Under `petka beh zdroj-<id>` the run records the counts, or the source's error itself
    (not just „exit code 1“)."""
    import argparse
    import contextlib

    from petka import beh, db
    from petka.zdroje import cli, jobs

    monkeypatch.setattr(db, "migrate", lambda: None)
    monkeypatch.setattr(db, "connect", lambda: contextlib.nullcontext(object()))
    z = type("Z", (), {"id": "deska", "zapnuto": True})()
    monkeypatch.setattr(jobs, "podle_id", lambda i: z)
    a = argparse.Namespace(akce="stahnout", id=["deska"], force=False)

    def run_with(result):
        monkeypatch.setattr(jobs, "stahnout", result)
        b = beh.Beh("zdroj-deska")
        token = beh._current.set(b)
        try:
            return cli.run(a), b
        finally:
            beh._current.reset(token)

    code, b = run_with(lambda *x, **k: jobs.Vysledek("deska", 12, nove=2))
    assert code == 0 and b._souhrn == "deska: 12 záznamů, nové 2, změněné 0, sejmuté 0" and not b.chyby

    def boom(*x, **k):
        raise jobs.Vypadek("deska: 3 záznamů proti 40 minule")
    code, b = run_with(boom)
    assert code == 1 and b.chyby == ["deska: deska: 3 záznamů proti 40 minule"]


HTML_BOARD = """<html><head><meta charset="windows-1250"></head><body><table class="deska">
<tr><th>Název</th><th>Vyvěšeno</th></tr>
<tr data-id="17"><td><a href="/deska/17.pdf">Oznámení o konání zastupitelstva</a></td>
  <td class="od">3. 12. 2026</td><td class="do">20. 12. 2026</td></tr>
<tr data-id="18"><td><a href="detail?id=18">Veřejná vyhláška –
  uzavírka Střekovského nábřeží</a></td><td class="od">5. 12. 2026</td><td class="do"></td></tr>
</table></body></html>""".encode("cp1250")


def _html_source(**mapping):
    from petka.zdroje.model import Zdroj
    return Zdroj(id="deska", nazev="Deska", druh="oznameni",
                 stahovani={"url": "https://www.example.org/uredni-deska/", "format": "html"},
                 mapovani={"polozky": "table.deska tr[data-id]", "klic": "@data-id", "titulek": "td a",
                           "url": "td a@href", "zverejneno": ".od", "do": ".do", **mapping})


def test_html_page_by_css_selectors():
    """A list on a web page (docs/ZDROJE.md: html): items by a CSS selector, fields by selectors
    inside them, links made absolute, the page's own encoding, Czech dates."""

    from petka.zdroje.formaty import records
    a, b = records(HTML_BOARD, _html_source())
    assert (a.klic, a.titulek, a.url) == ("17", "Oznámení o konání zastupitelstva", "https://www.example.org/deska/17.pdf")
    assert a.zverejneno == praha(2026, 12, 3) and a.plati_do == praha(2026, 12, 20)
    assert b.titulek == "Veřejná vyhláška – uzavírka Střekovského nábřeží"      # whitespace folded
    assert b.url == "https://www.example.org/uredni-deska/detail?id=18" and b.plati_do is None


def test_html_selectors_look_only_inside_the_item():
    """Board rows as <div>s (the CMS of Ústí): `div:nth-child(2)` is the row's second column,
    never the row itself, even when the row is the second <div> of the list. An empty board still
    has its header row, which has no title, so the page is valid and gives no records."""

    from petka.zdroje.formaty import records
    page = """<meta charset="utf-8"><div class="news-ud"><div class="row news-item-header"><div>Vyvěšeno</div><div>Sejmuto</div>
    <div>Dokument</div></div><div class="row news-item"><div>18.12.2026</div><div>8.1.2027</div>
    <div><a href="/a.pdf">Oznámení ČEZ</a><br><em>Přerušení dodávky</em></div></div>
    <div class="row news-item"><div>16.12.2026</div><div>2.1.2027</div><div><a href="/b.pdf">Vyhláška</a></div></div>
    </div>""".encode()
    m = {"polozky": ".news-ud > .row", "klic": None, "titulek": "div:nth-child(3) > a",
         "url": "div:nth-child(3) > a@href", "text": "div:nth-child(3) em",
         "zverejneno": "div:nth-child(1)", "do": "div:nth-child(2)"}
    a, b = records(page, _html_source(**m))
    assert (a.titulek, a.text, a.zverejneno, a.plati_do) == (
        "Oznámení ČEZ", "Přerušení dodávky", praha(2026, 12, 18), praha(2027, 1, 8))
    assert (b.titulek, b.text, b.plati_do) == ("Vyhláška", None, praha(2027, 1, 2))
    empty = page.split(b'<div class="row news-item">')[0] + b"</div>"
    assert records(empty, _html_source(**m)) == []


def test_feed_with_a_bare_ampersand_is_read():
    """A feed with an unescaped `&` in a link (ÚMO Střekov) is read; other broken XML stays an error."""
    from petka.zdroje.formaty import FormatError, records
    from petka.zdroje.model import Zdroj
    z = Zdroj(id="zpravy", nazev="Zprávy", druh="zprava", stahovani={"url": "https://x.org/rss", "format": "rss"},
              mapovani={"titulek": "title", "url": "link"})
    feed = (b'<?xml version="1.0"?><rss><channel><item><title>Fotogalerie &amp; video</title>'
            b'<link>https://fb.com/set/?set=a.1&type=3</link></item></channel></rss>')
    (r,) = records(feed, z)
    assert (r.titulek, r.url) == ("Fotogalerie & video", "https://fb.com/set/?set=a.1&type=3")
    with pytest.raises(FormatError):
        records(b"<rss><item><title>x</item></rss>", z)


def test_html_page_that_changed_is_an_error_not_an_empty_board():
    from petka.zdroje.formaty import FormatError, records
    with pytest.raises(FormatError, match="nic nenašel"):
        records(HTML_BOARD, _html_source(polozky="ul.akce li"))


def test_html_source_needs_valid_selectors():
    from pydantic import ValidationError

    from petka.zdroje.model import Zdroj
    base = {"id": "x", "nazev": "x", "druh": "x", "stahovani": {"url": "https://x", "format": "html"}}
    with pytest.raises(ValidationError, match="polozky"):
        Zdroj(**base, mapovani={"titulek": "a"})
    with pytest.raises(ValidationError, match="neplatný CSS selektor"):
        Zdroj(**base, mapovani={"polozky": "tr", "titulek": "a[", "url": "a@href"})


def test_xlsx_sheet_under_its_header_row():
    """A workbook (docs/ZDROJE.md: xlsx): the chosen sheet, columns named by the header row (a
    title above it is skipped), dates and numbers as they are, empty rows skipped."""
    import datetime as dt
    import io

    import openpyxl

    from petka.zdroje.formaty import FormatError, records
    from petka.zdroje.model import Zdroj
    wb = openpyxl.Workbook()
    wb.active.title = "Úvod"
    ws = wb.create_sheet("Smlouvy")
    ws.append(["Smlouvy města 2026"])
    ws.append(["Číslo", "Předmět", "Dodavatel", "Částka", "Uzavřeno"])
    ws.append(["S-1", "Oprava chodníku Masarykova", "Stavby s.r.o.", 1250000.5, dt.date(2026, 3, 2)])
    ws.append([None, None, None, None, None])
    ws.append(["S-2", "Zimní údržba", "Služby a.s.", 480000, dt.date(2026, 11, 20)])
    buf = io.BytesIO()
    wb.save(buf)
    z = Zdroj(id="smlouvy", nazev="Smlouvy", druh="smlouva",
              stahovani={"url": "https://example.org/smlouvy.xlsx", "format": "xlsx", "list": "Smlouvy", "radek_hlavicky": 2},
              mapovani={"klic": "Číslo", "titulek": "Předmět", "zverejneno": "Uzavřeno",
                        "atributy": {"dodavatel": "Dodavatel", "castka": "Částka"}})
    a, b = records(buf.getvalue(), z)
    assert (a.klic, a.titulek, a.zverejneno) == ("S-1", "Oprava chodníku Masarykova", praha(2026, 3, 2))
    assert a.atributy == {"dodavatel": "Stavby s.r.o.", "castka": 1250000.5} and b.klic == "S-2"
    with pytest.raises(FormatError, match="není list"):
        records(buf.getvalue(), z.model_copy(update={"stahovani": z.stahovani.model_copy(update={"list": "Jiný"})}))
    with pytest.raises(FormatError, match="xlsx"):
        records(b"<html>chyba</html>", z)


# --- times without a zone (ID-004) --------------------------------------------------------------

def test_a_time_without_a_zone_is_local():
    utc = lambda v: formaty.when(v).astimezone(dt.UTC).isoformat()          # noqa: E731
    assert utc("22. 12. 2026 18:00") == "2026-12-22T17:00:00+00:00"         # winter
    assert utc("22. 7. 2026 18:00") == "2026-07-22T16:00:00+00:00"          # summer
    assert utc("2026-12-22T18:00:00") == "2026-12-22T17:00:00+00:00"
    assert utc({"datum": "2026-12-22"}) == "2026-12-21T23:00:00+00:00"
    # a time with its zone stays exactly as it is
    assert formaty.when("2026-12-22T18:00:00+02:00").isoformat() == "2026-12-22T18:00:00+02:00"
    assert formaty.when("2026-12-22T18:00:00Z").isoformat() == "2026-12-22T18:00:00+00:00"
    assert formaty.when("Tue, 01 Dec 2026 10:00:00 +0100").isoformat() == "2026-12-01T10:00:00+01:00"
    assert formaty.when("Tue, 01 Dec 2026 10:00:00 GMT").isoformat() == "2026-12-01T10:00:00+00:00"
    assert formaty.when("Tue, 01 Dec 2026 10:00:00 -0000").isoformat() == "2026-12-01T10:00:00+00:00"
    assert formaty.when("31. 2. 2026") is None and formaty.when("brzy") is None


@pytest.mark.parametrize("server", ["UTC", "Europe/Prague", "America/New_York"])
def test_a_day_stays_the_same_day_whatever_zone_the_database_runs_in(server, monkeypatch):
    _db()
    monkeypatch.setattr(db, "URL", db.URL + "%20-ctimezone%3D" + server.replace("/", "%2F"))
    with psycopg.connect(db.URL) as raw:
        assert raw.execute("SHOW timezone").fetchone()[0] == server
    with db.connect() as conn:
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()
        z = zdroj("json", mapovani={"klic": "id", "titulek": "t", "zverejneno": "kdy", "od": "od"})
        jobs.stahnout(z, conn, client=fake(json.dumps([{"id": 1, "t": "Akce", "kdy": "1. 12. 2026", "od": "22. 7. 2026 18:00"}]).encode()))
        r = conn.execute("SELECT zverejneno, plati_od, plati_od = '2026-07-22 16:00+00' AS ok FROM zaznamy WHERE zdroj = 'test'").fetchone()
        assert r["zverejneno"].date() == dt.date(2026, 12, 1) and r["ok"] and r["plati_od"].hour == 18
        conn.rollback()
        assert conn.execute("SHOW timezone").fetchone()["TimeZone"] == "Europe/Prague"
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.commit()


# --- a changed source is downloaded whole (ID-005) ----------------------------------------------

def test_a_changed_configuration_is_not_answered_by_304():
    """The mapping changes, the data don't: the server would answer 304 to the old ETag and the new
    mapping would never take effect."""
    doc = [{"id": i, "a": f"A{i}", "b": f"B{i}"} for i in range(12)]
    seen = []

    def server(request):
        seen.append(request)
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=json.dumps(doc).encode(), headers={"etag": '"v1"'})
    client = httpx.Client(transport=httpx.MockTransport(server))
    m = {"klic": "id", "titulek": "a"}
    with _db() as conn:
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()
        t0 = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
        run = lambda z, h: jobs.stahnout(z, conn, client=client, now=t0 + dt.timedelta(hours=h))      # noqa: E731
        row = lambda: conn.execute("SELECT titulek, jednotky, atributy FROM zaznamy WHERE zdroj = 'test' AND klic = '3'").fetchone()   # noqa: E731
        run(zdroj("json", mapovani=m), 0)
        assert run(zdroj("json", mapovani=m), 1).nezmeneno                    # nothing changed: 304
        assert run(zdroj("json", mapovani=m, nazev="Jiný název", rozvrh="17 * * * *"), 2).nezmeneno   # only for people

        r = run(zdroj("json", mapovani={**m, "titulek": "b"}), 3)
        assert not r.nezmeneno and r.zmenene == 12 and row()["titulek"] == "B3"
        assert run(zdroj("json", mapovani={**m, "titulek": "b"}), 4).nezmeneno
        assert not run(zdroj("json", mapovani=m, jednotky=["mo5"]), 5).nezmeneno and row()["jednotky"] == ["mo5"]
        attr = {**m, "atributy": {"b": "b"}}
        run(zdroj("json", mapovani=attr), 6)
        assert not run(zdroj("json", mapovani=attr, neukladat=["b"]), 7).nezmeneno and row()["atributy"] == {}
        assert not run(zdroj("json", mapovani=m, stahovani={"parametry": {"rok": "2026"}}), 8).nezmeneno

        # a run from before the fingerprints: downloaded whole once, the outage check stays
        conn.execute("UPDATE zdroje_behy SET otisk = NULL WHERE zdroj = 'test'"); conn.commit()
        doc[:] = doc[:3]
        with pytest.raises(jobs.Vypadek):
            run(zdroj("json", mapovani=m), 9)
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()


def test_fewer_records_are_fine_after_a_change_but_not_none():
    body = lambda n: json.dumps([{"id": i, "a": f"A{i}"} for i in range(n)]).encode()           # noqa: E731
    z = lambda rok: zdroj("json", mapovani={"klic": "id", "titulek": "a"}, stahovani={"parametry": {"rok": rok}})   # noqa: E731
    with _db() as conn:
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()
        t0 = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
        jobs.stahnout(z("2025"), conn, client=fake(body(20)), now=t0)
        with pytest.raises(jobs.Vypadek):
            jobs.stahnout(z("2025"), conn, client=fake(body(12)), now=t0 + dt.timedelta(hours=1))
        with pytest.raises(jobs.Vypadek):
            jobs.stahnout(z("2026"), conn, client=fake(b"[]"), now=t0 + dt.timedelta(hours=2))
        r = jobs.stahnout(z("2026"), conn, client=fake(body(12)), now=t0 + dt.timedelta(hours=3))
        assert (r.pocet, r.sejmute) == (12, 8)
        conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test'"); conn.execute("DELETE FROM zdroje_behy WHERE zdroj = 'test'")
        conn.commit()


def test_fingerprint_holds_no_secret(monkeypatch):
    text = ("portal: {nazev: X, zkratka: X, url: https://x}\nuzemi:\n  obec: {id: x, nazev: X, ruian: 1}\n"
            "  mapa: {pmtiles: m, obec: [1, 1, 2, 2], uvod: [1, 1, 2, 2], max: [0, 0, 3, 3]}\n"
            "zdroje:\n  - {id: a, nazev: A, druh: akce, mapovani: {titulek: t}, stahovani: {url: 'https://e/?k=${KLIC_TEST}', "
            "format: json, hlavicky: {Authorization: 'Bearer ${KLIC_TEST}'}}}\n")
    out = []
    for v in ("tajne-1", 'jine"2'):
        monkeypatch.setenv("KLIC_TEST", v)
        z = config.parse(text).zdroje[0]
        assert v in z.stahovani.url
        out.append(jobs.otisk(z))
    assert out[0] == out[1]                                    # the value isn't in it
    assert jobs.otisk(config.parse(text.replace("/?k=", "/x?k=")).zdroje[0]) != out[0]


# --- links from a source (ID-006) ---------------------------------------------------------------

@pytest.mark.parametrize("bad", ["javascript:alert(1)", " JavaScript:alert(1)", "java\tscript:alert(1)", "\x01javascript:alert(1)",
                                 "java\nscript:alert(1)", "data:text/html,<script>", "VBScript:x", "file:///etc/passwd",
                                 "http://[", "http:", "", None])
def test_only_web_links_are_kept(bad):
    assert formaty.bezpecna_url(bad, "https://ex.org/data") is None


def test_relative_links_are_completed_in_every_format():
    z = zdroj("json", mapovani={"titulek": "t", "url": "u"}, stahovani={"url": "https://ex.org/api/list.json"})
    links = lambda *u: [r.url for r in formaty.records(json.dumps([{"t": f"T{i}", "u": x} for i, x in enumerate(u)]).encode(), z)]   # noqa: E731
    assert links("/a/1", "b?id=2", "//cdn.ex.org/c", "HTTP://ex.org/D", "javascript:x") == [
        "https://ex.org/a/1", "https://ex.org/api/b?id=2", "https://cdn.ex.org/c", "HTTP://ex.org/D", None]
    rss = b"<rss><channel><item><title>N</title><link>/zpravy/1</link></item></channel></rss>"
    [r] = formaty.records(rss, zdroj("rss", mapovani={"titulek": "title", "url": "link"}))
    assert r.url == "https://example.org/zpravy/1"


def test_documents_of_a_board_keep_only_web_links():
    doc = json.loads(json.dumps(OFN))
    doc["informace"][0]["url"] = "javascript:alert(1)"
    doc["informace"][0]["dokument"] += [{"název": {"cs": "X"}, "url": "javascript:x"}, {"url": "/q.pdf"}]
    [r] = formaty.records(json.dumps(doc).encode(), zdroj("ofn-uredni-deska", mapovani={}))
    assert r.klic == "https://ex.org/deska/1" and r.url is None
    assert [d["url"] for d in r.atributy["dokumenty"]] == ["https://ex.org/p.pdf", "https://example.org/q.pdf"]


def test_a_record_without_a_link_has_none_on_the_page(monkeypatch):
    from fastapi.testclient import TestClient

    from petka.web.app import app
    from petka.zdroje import queries, web
    now = dt.datetime.now(dt.UTC)
    row = {"zdroj": "test", "klic": "1", "druh": "akce", "titulek": "Bez odkazu", "text": None, "url": None, "zverejneno": now,
           "plati_od": None, "plati_do": None, "lat": None, "lon": None, "adresa": None, "jednotky": [], "atributy": {},
           "odvozeno": {}, "stav": "aktivni", "prvni": now, "zmeneno": now}
    monkeypatch.setattr(queries, "hledat", lambda *a, **k: [row])
    monkeypatch.setattr(web, "z_desky", lambda *a: [])
    monkeypatch.setattr(web, "vypadky", lambda *a: [])
    assert "<h3>Bez odkazu</h3>" in TestClient(app).get("/novinky").text


def test_records_of_a_removed_or_switched_off_source_are_only_an_archive(monkeypatch):
    from fastapi.testclient import TestClient

    from petka import config
    from petka.web.app import app
    from petka.zdroje import queries, web
    now = dt.datetime.now(dt.UTC)
    with _db() as conn:
        conn.execute("DELETE FROM zaznamy WHERE zdroj IN ('test', 'jiny')")
        for z in ("test", "jiny"):
            conn.execute("""INSERT INTO zaznamy (zdroj, klic, druh, titulek, zverejneno, stav, prvni, zmeneno, videno)
                            VALUES (%s, '1', 'zprava', %s, %s, 'aktivni', %s, %s, %s)""",
                         (z, f"Oprava Palachovy z {z}", now, now, now, now))
        conn.commit()
    try:
        c = TestClient(app)
        titles = lambda url: {r["titulek"] for r in c.get(url).json()}

        def configured(*sources):
            cfg = config.get().model_copy(update={"zdroje": list(sources)})
            for m in (queries, web):
                monkeypatch.setattr(m, "config", types.SimpleNamespace(get=lambda: cfg))
        on = zdroj("json", mapovani={"klic": "id", "titulek": "t"})
        configured(on)
        assert titles("/api/v1/zaznamy?q=palachova") == {"Oprava Palachovy z test"}
        assert "z jiny" not in c.get("/novinky").text and "z test" in c.get("/novinky").text
        assert "z jiny" not in c.get("/novinky.rss").text
        assert [r["zdroj"] for r in queries.o_ulici("Palachova", now.date() - dt.timedelta(days=1))] == ["test"]
        # a place and an event of a calendar are no news of a street; the place is on its map
        with _db() as conn:
            for k, druh, lon in (("m1", "misto", 14.0501), ("m2", "misto", 14.06), ("a1", "akce", 14.05)):
                conn.execute("""INSERT INTO zaznamy (zdroj, klic, druh, titulek, lat, lon, stav, prvni, zmeneno, videno)
                                VALUES ('test', %s, %s, %s, 50.66, %s, 'aktivni', %s, %s, %s)""", (k, druh, f"Palachova {k}", lon, now, now, now))
            conn.commit()
        assert [r["klic"] for r in queries.o_ulici("Palachova", now.date() - dt.timedelta(days=1))] == ["1"]          # „Oprava Palachovy“
        assert [r["titulek"] for r in queries.mista_u({"type": "LineString", "coordinates": [[14.05, 50.659], [14.05, 50.661]]})] == ["Palachova m1"]
        with _db() as conn:
            conn.execute("DELETE FROM zaznamy WHERE zdroj = 'test' AND klic <> '1'")
            conn.commit()
        assert c.get("/api/v1/zaznamy?zdroj=jiny").status_code == 422
        assert titles("/api/v1/zaznamy?zdroj=jiny&vse=true") == {"Oprava Palachovy z jiny"}
        assert c.get("/api/v1/zaznamy?zdroj=nikdy&vse=true").status_code == 422
        configured(on.model_copy(update={"zapnuto": False}))
        assert titles("/api/v1/zaznamy?q=palachova") == set() and "z test" not in c.get("/novinky").text
        configured(on)
        assert titles("/api/v1/zaznamy?zdroj=test") == {"Oprava Palachovy z test"}
    finally:
        with _db() as conn:
            conn.execute("DELETE FROM zaznamy WHERE zdroj IN ('test', 'jiny')")


@pytest.mark.parametrize("status, says", [(404, "tuhle adresu nezná (HTTP 404)"), (502, "má teď výpadek"), (403, "odmítl přístup")])
def test_a_failed_download_is_explained_in_czech(status, says):
    out = jobs.zkusit(zdroj("json"), client=fake(b"", status=status))
    assert says in out["chyba"] and "error" not in out["chyba"]


MUNIPOLIS = """<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
<item><title>Svoz odpadu</title><link>https://ex.org/nastenka/1</link><guid>1</guid><pubDate>Wed, 23 Dec 2026 07:11:43 +0100</pubDate>
<description><![CDATA[<p>Neblokujte&nbsp;stání!<br />Zejména <b>22.</b> prosince.</p><ul><li>Papír</li><li>Plast</li></ul><script>x()</script><img src="https://ex.org/a.png">]]></description></item>
<item><title>Jen obrázek</title><link>https://ex.org/nastenka/2</link><guid>2</guid><description><![CDATA[<img src="https://ex.org/b.webp">]]></description></item>
<item><title>VYŘEŠILI jsme pro vás</title><link>https://ex.org/nastenka/3</link><guid>3</guid><description>Pan Novák: bude ořezáno</description></item>
</channel></rss>"""


def test_html_texts_are_plain_and_unwanted_items_left_out():
    z = zdroj("rss", mapovani={"klic": "guid", "titulek": "title", "text": "description", "url": "link"}, vynechat=["^vyřešili jsme"])
    a, b = formaty.records(MUNIPOLIS.encode(), z)
    assert a.text == "Neblokujte stání!\nZejména 22. prosince.\nPapír\nPlast"
    assert (b.titulek, b.text) == ("Jen obrázek", None)
    assert formaty.bez_html("výška < 3 m a > 1 m") == "výška < 3 m a > 1 m"


def test_a_wrong_pattern_of_left_out_items_is_said_at_once():
    with pytest.raises(ValueError, match="vynechat"):
        zdroj("rss", mapovani={"titulek": "title"}, vynechat=["(neuzavřená"])


def test_news_dated_ahead_is_news_of_the_day_it_came():
    """The town dates „Vánoční stromek můžete vyhodit“ by the collection two weeks ahead; it must not sit on top till then."""
    import datetime as dt

    from petka.zdroje import web
    prisla, svoz = dt.datetime(2026, 12, 28, 9, tzinfo=dt.UTC), dt.datetime(2027, 1, 15, tzinfo=dt.UTC)
    assert web._kdy({"zverejneno": svoz, "prvni": prisla}) == prisla
    assert web._kdy({"zverejneno": prisla, "prvni": svoz}) == prisla and web._kdy({"zverejneno": None, "prvni": prisla}) == prisla
