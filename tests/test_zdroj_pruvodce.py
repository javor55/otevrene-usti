"""„Přidat zdroj“ (petka.zdroje.pruvodce): what it recognises at an address and how it writes the source
into the configuration."""

import json

import httpx
import pytest
import yaml

from petka import config
from petka.zdroje import pruvodce as p

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Aktuality obce</title>
<item><title>Uzavírka mostu</title><link>https://ex.cz/1</link><guid>1</guid><pubDate>Fri, 25 Dec 2026 08:00:00 +0100</pubDate></item></channel></rss>"""
SEZNAM = """<html><head><title>Aktuality | Obec</title>{hlava}</head><body><nav><ul>
<li><a href="/a">Úřad a samospráva</a></li><li><a href="/b">Kultura a sport</a></li><li><a href="/c">Kontakty na úřad</a></li></ul></nav>
<div class="vypis">{radky}</div></body></html>"""
RADKY = "".join(f'<div class="clanek {b}"><span class="datum">{d}. 12. 2026</span><h3><a href="/clanek/{d}">Zpráva číslo {d} o dění v obci</a></h3><p>Perex</p></div>'
                for d, b in ((21, "odd"), (22, "even"), (23, "odd"), (24, "even")))


def web(stranky: dict[str, str | bytes]) -> httpx.Client:
    def odpoved(r):
        telo = stranky.get(r.url.path)
        return httpx.Response(404) if telo is None else httpx.Response(200, content=telo if isinstance(telo, bytes) else telo.encode())
    return httpx.Client(transport=httpx.MockTransport(odpoved))


def navrh(stranky, url="https://ex.cz/x", obsazena=()):
    c = web(stranky)
    z, co = p.navrhni(url, set(obsazena), c)
    return z, co, p.vyzkousej(z, c)


def test_a_feed():
    z, co, v = navrh({"/x": RSS}, obsazena={"aktuality-obce"})
    assert z["stahovani"] == {"url": "https://ex.cz/x", "format": "rss"} and z["nazev"] == "Aktuality obce" and z["id"] == "aktuality-obce-2"
    assert v["pocet"] == 1 and v["zaznamy"][0]["url"] == "https://ex.cz/1" and "RSS" in co and z["po_zmizeni"] == "ponechat"


def test_a_list_on_a_page_and_not_its_menu():
    z, _, v = navrh({"/x": SEZNAM.format(hlava="", radky=RADKY)})
    assert z["mapovani"]["polozky"] == "div.vypis > div.clanek"
    assert [(r["titulek"], r["url"], r["zverejneno"][:10]) for r in v["zaznamy"]][:1] == [("Zpráva číslo 21 o dění v obci", "https://ex.cz/clanek/21", "2026-12-21")]
    assert v["pocet"] == 4 and p.varovani(v) == []


def test_a_page_that_offers_a_feed():
    hlava = '<link rel="alternate" type="application/rss+xml" href="/rss.xml">'
    z, co, _ = navrh({"/x": SEZNAM.format(hlava=hlava, radky=RADKY), "/rss.xml": RSS})
    assert z["stahovani"]["url"] == "https://ex.cz/rss.xml" and z["stranka"] == "https://ex.cz/x" and "nabízí" in co
    z, _, v = navrh({"/x": SEZNAM.format(hlava=hlava, radky=RADKY)})              # the feed is dead: the page itself
    assert z["stahovani"]["format"] == "html" and v["pocet"] == 4


def test_a_table_by_the_place_of_its_cells():
    radky = "".join(f'<tbody><tr><td colspan="3"><a href="/z/{i}">Dodávka číslo {i} pro město</a></td></tr>'
                    f'<tr><td>VZMR</td><td>1{i}. 12. 2026</td><td>2{i}. 12. 2026</td></tr></tbody>' for i in range(1, 5))
    z, _, v = navrh({"/x": SEZNAM.format(hlava="", radky=f"<table>{radky}</table>")})
    assert v["pocet"] == 4 and v["zaznamy"][0]["zverejneno"][:10] == "2026-12-11"


def test_data():
    z, _, v = navrh({"/x": json.dumps({"stav": "ok", "data": {"polozky": [{"id": 1, "nazev": "Hřiště", "odkaz": "https://ex.cz/h", "datum": "2026-12-01"}] * 2}})})
    assert z["mapovani"]["polozky"] == "data.polozky[*]" and v["zaznamy"][0]["titulek"] == "Hřiště" and v["zaznamy"][0]["zverejneno"]
    z, _, v = navrh({"/x": "Název;Datum;Odkaz\nOprava;1. 12. 2026;https://ex.cz/o\n".encode("cp1250")})
    assert z["stahovani"]["oddelovac"] == ";" and z["stahovani"]["kodovani"] == "cp1250" and v["zaznamy"][0]["titulek"] == "Oprava"
    z, _, _ = navrh({"/x": json.dumps({"informace": [{"název": {"cs": "Záměr"}, "url": "https://ex.cz/1"}]})})
    assert z["stahovani"]["format"] == "ofn-uredni-deska" and z["druh"] == "oznameni"


@pytest.mark.parametrize("telo, slovo", [("<html><body><p>Nic</p></body></html>", "seznam s odkazy"), ('{"a": 1}', "žádný seznam"),
                                         (b"\x89PNG\r\n", "Formát"), (None, "nezná")])
def test_what_it_can_not_read(telo, slovo):
    with pytest.raises(p.Nejde, match=slovo):
        navrh({} if telo is None else {"/x": telo})


@pytest.mark.parametrize("url", ["", "ftp://ex.cz/x", "https://", "slovo", "file:///etc/passwd", "https://jmeno:heslo@ex.cz/"])
def test_what_is_not_an_address(url):
    with pytest.raises(p.Nejde):
        p.adresa(url)
    assert p.adresa(" ex.cz/a ") == "https://ex.cz/a"


@pytest.mark.parametrize("zdroje", ["", "zdroje: []\n", "zdroje:\n", "zdroje:\n- id: a\n  nazev: A   # komentář\n\nulohy: {}\n",
                                    "zdroje:\n    - id: a\n      nazev: A\n    # poznámka na konci\nulohy: {}\n"])
def test_the_source_goes_to_the_end_and_nothing_else_changes(zdroje):
    text = "# úvod\nportal:\n  nazev: X\n" + zdroje
    z, _, _ = navrh({"/x": RSS})
    novy = p.pridej(text, z)
    d = yaml.safe_load(novy)
    assert d["zdroje"][-1]["id"] == z["id"] and d["zdroje"][-1]["rozvrh"] == z["rozvrh"] and "# úvod" in novy
    assert all(r in novy.splitlines() for r in text.splitlines() if not r.startswith("zdroje"))
    assert {k: v for k, v in d.items() if k != "zdroje"} == {k: v for k, v in yaml.safe_load(text).items() if k != "zdroje"}


@pytest.mark.parametrize("priklad", sorted((config.ROOT / "config" / "priklady").glob("*.yaml")), ids=lambda f: f.stem)
def test_into_the_real_configurations(priklad):
    z, _, _ = navrh({"/x": RSS})
    cfg = config.parse(p.pridej(priklad.read_text(encoding="utf-8"), z), "test")
    assert cfg.zdroje[-1].id == z["id"] and cfg.zdroje[-1].stahovani.url == "https://ex.cz/x"
