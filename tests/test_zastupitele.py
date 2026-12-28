"""Zastupitelé (petka.zastupitele): reading the town's pages and documents, the database built from them
and the pages. The people are made up."""

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import lxml.html
import pytest

from petka import config
from petka.zastupitele import cteni, jobs, queries

ROOT = Path(__file__).resolve().parents[1]

KLUBY = """
                                     Magistrát Ústí nad Labem
                                 ZASTUPITELSTVO města Ústí nad Labem
             {c}. zasedání Zastupitelstva města Ústí nad Labem ze dne 02.12.2024
                                              Hlasování č.1

                                        Bod 0: Schválení návrhové komise

                                               Přijato usnesení
Hlasoval: 5                        Pro: 4         Proti: 0            Zdržel se: 1          Nehlasoval: 0

Modří (Pro: 2 , Proti: 0 , Zdržel se: 1)
                Nová Bílá Jana: Pro                  Starý Petr: Pro              Mladý Ota: Zdržel se
Zelení (Pro: 2 , Proti: 0 , Zdržel se: 0)
                     Dub Jan: Pro                      Lípa Eva: Pro
\f                                     Magistrát Ústí nad Labem
                                 ZASTUPITELSTVO města Ústí nad Labem
             {c}. zasedání Zastupitelstva města Ústí nad Labem ze dne 02.12.2024
                                              Hlasování č.2

Bod 9a: protinávrh p. Dub Oprava střechy divadla a příspěvek na provoz v
                roce 2025
                                              Nepřijato usnesení
      Hlasoval: 4                      Pro: 1         Proti: 1            Zdržel se: 2          Nehlasoval: 0

      Modří (Pro: 0 , Proti: 1 , Zdržel se: 2)
                Nová Bílá Jana: Zdržel se                Starý Petr: Proti              Mladý Ota: Zdržel se
      Zelení (Pro: 1 , Proti: 0 , Zdržel se: 0)
                     Dub Jan: Pro                      Lípa Eva:
"""

ZAZNAM = """Zastupitelstvo města Ústí nad Labem
1. ustavující zasedání · 23. listopadu 2026 · Dům kultury

Prezence / Zahájení · 15:02:29 · kód BoardARS 00

Jmenovitý záznam
Člen zastupitelstva                    Výsledek   Člen zastupitelstva            Výsledek
Ing. Petr Starý (Modří)                Přítomen   Jan Dub (Z+L)                  Nepřítomen
\fZastupitelstvo města Ústí nad Labem
1. ustavující zasedání · 23. listopadu 2026 · Dům kultury

Hlasování č. 1 / Bod 2 · 15:25:30 · kód BoardARS 1.5


Volba primátora
Návrh byl schválen
Veřejné elektronické hlasování · Přítomno 4 z celkových 5 · Odevzdáno 3 · Ke schválení 3 hlasů pro

  Pro               Proti             Zdržel se          Nehlasoval         Nepřítomen
  3                 0                 0                  1                  1
  60 %              0,00 %            0,00 %             20 %               20 %


Znění hlasovaného návrhu
Návrh zvolit primátorem
Ing. Petra Starého.

Jmenovitý záznam
Člen zastupitelstva                    Výsledek          Člen zastupitelstva            Výsledek
Ing. Petr Starý (Modří)                Pro               Jan Dub (Z+L)                  Nepřítomen
Mgr. Jana Nová Bílá, Ph.D. (Modří)     Pro               Eva Lípová (Z+L)               Nehlasoval
Bc. Ota Mladý (Modří)                  Pro

Zdroj výsledků · 20261123-152530-15.xlsx
"""

SLOZENI = """<div id="data"><p>Zastupitelstvo má 5 členů.</p><h3>Modří</h3><p><strong>Ing. Petr Starý</strong><br>(<a href="#">petr@example.cz</a>)</p>
<p><strong>Mgr. Jana Nová Bílá, Ph.D.</strong></p><p><strong>Bc. Ota Mladý</strong></p><h3>Zelení</h3><p><strong>Jan Dub</strong></p>
<p><strong>Eva Lípová</strong></p></div><footer><strong>Statutární město Ústí nad Labem</strong></footer>"""

UCAST = """ Účast na jednáních                Zatupitelstvo města Ústí nad Labem (2026 - 2030)
                                 2026                                        počet    účast na
        příjmení a jméno        23.11.                                       jednání  jednáních
 1   Ing. Petr Starý                                                          1         1        100%
 2   Jan Dub                                                                  1         0         0%
 3                                                                            0         0         0%
\f Účast na jednáních                Zatupitelstvo města Ústí nad Labem (2022 - 2026)
 1   Petr Starý                                                              25        24         96%
 2   Eva Lípa              R                                                 24        20         83%
\f Účast na jednáních                Zatupitelstvo města Ústí nad Labem (2006 - 2010)
 1   Dávný Karel, Mgr.   rezignace                                           30        30        100%
"""

VYBOR = """<table><tr><td><strong>předseda:</strong></td><td>Jan Dub</td></tr><tr><td>člen:</td>
<td>Cizí Člověk&nbsp;<br>Ing. Petr Starý</td></tr></table>"""


# --- reading ----------------------------------------------------------------------------------------

def test_votes_of_the_old_voting_system():
    a, b = cteni.hlasovani(KLUBY.format(c=16)).hlasovani
    assert (a.poradi, a.bod, a.nazev, a.prijato, a.procedurni, a.sedi) == (1, "0", "Schválení návrhové komise", True, True, True)
    assert ("Nová Bílá Jana", "Modří", "pro") in a.hlasy and len(a.hlasy) == 5
    assert b.nazev == "protinávrh p. Dub Oprava střechy divadla a příspěvek na provoz v roce 2025"        # the title goes on, blocks are indented
    assert (b.bod, b.prijato, b.procedurni, b.sedi) == ("9a", False, False, True)
    assert ("Lípa Eva", "Zelení", "bez") in b.hlasy         # a name without a vote: we don't say why


def test_votes_of_the_new_record():
    d = cteni.hlasovani(ZAZNAM)
    assert not d.prijmeni_prvni and len(d.hlasovani) == 1        # the roll call at the start is no vote
    h = d.hlasovani[0]
    assert (h.nazev, h.bod, h.prijato, h.soucty, h.sedi) == ("Volba primátora", "2", True, (3, 0, 0), True)
    assert h.navrh == "Návrh zvolit primátorem Ing. Petra Starého."
    assert ("Mgr. Jana Nová Bílá, Ph.D.", "Modří", "pro") in h.hlasy and ("Eva Lípová", "Z+L", "nehlasoval") in h.hlasy


def test_votes_of_the_record_without_numbers():
    """Since 12/2026: no number and no point in the heading, what the vote was about stands below the names."""
    def blok(cas, nazev, pod):
        t = ZAZNAM.split("\f")[1].replace("Hlasování č. 1 / Bod 2 · 15:25:30", f"Hlasování · {cas}").replace("Volba primátora", nazev)
        hlava, _, zbytek = t.partition("Znění hlasovaného návrhu")
        return hlava + zbytek[zbytek.index("Jmenovitý záznam"):].replace("Zdroj výsledků", pod + "\n\nZdroj výsledků")
    d = cteni.hlasovani("\f".join([
        ZAZNAM.split("\f")[0].replace("Prezence / Zahájení", "Prezence"),
        blok("15:22:02", "Předřazení bodů 7 a 10", "Předmět hlasování\nNávrh projednat nejprve bod 7.\nZáznam jednání"),
        blok("20:05:21", "Zrušení městských obvodů", "Předmět hlasování – Zrušení čtyř obvodů\nRozhodnutí ze dne 4.\n11. 2026 o zrušení obvodů.\nNávrh usnesení v materiálu k bodu 2")]))
    a, b = d.hlasovani
    assert (a.poradi, a.bod, a.nazev, a.procedurni, a.sedi) == (1, None, "Předřazení bodů 7 a 10", True, True)
    assert (b.poradi, b.bod, b.nazev, b.procedurni, len(b.hlasy)) == (2, "2", "Zrušení městských obvodů", False, 5)
    assert a.navrh == "Návrh projednat nejprve bod 7.\n\nZáznam jednání"
    assert b.navrh == "Rozhodnutí ze dne 4. 11. 2026 o zrušení obvodů.\n\nNávrh usnesení v materiálu k bodu 2"


def test_a_vote_that_does_not_add_up_is_known():
    h = cteni.hlasovani(KLUBY.format(c=16).replace("Starý Petr: Proti", "Starý Petr: Pro  ")).hlasovani[1]
    assert not h.sedi


def test_a_document_without_votes_says_why_and_an_unknown_shape_is_an_error():
    d = cteni.hlasovani("Magistrát\n25. zasedání Zastupitelstva ze dne 31.8.2026\n\n\nNebylo možné\nelektronické hlasování.\n")
    assert d.hlasovani == [] and d.poznamka == "Nebylo možné elektronické hlasování."
    with pytest.raises(cteni.NeznamyTvar):
        cteni.hlasovani("Úplně jiná tabulka hlasů\n" * 100)


@pytest.mark.parametrize("nadpis, bod, nazev", [
    ("Bod 0b: Doplnění programu", "0b", "Doplnění programu"),
    ("Body 24-26: dotace ve sportu", "24-26", "dotace ve sportu"),
    ("Bod 13 až 22: společné hlasování", "13 až 22", "společné hlasování"),
    ("Body: 15 až 18 a 20 až 22 Odkoupení majetku", "15 až 18 a 20 až 22", "Odkoupení majetku"),
    ("Bod 35. Nabídka prodeje", "35", "Nabídka prodeje"),
    ("Stanovení počtu členů", None, "Stanovení počtu členů"),
])
def test_points(nadpis, bod, nazev):
    assert cteni._bod(nadpis) == (bod, nazev)


def test_one_person_whatever_the_order_and_titles():
    assert cteni.klic("Ing.et Ing. Jan Novák") == cteni.klic("Novák Jan") == cteni.klic("Novák Jan, Mgr. Ph.D.")
    assert cteni.prevrat("Vonka Černá Lenka") == "Lenka Vonka Černá" and cteni.osoba_id("Mgr. et Mgr. Jan Novák") == "jan-novak"


def test_terms_and_the_outgoing_council():
    assert cteni.obdobi(dt.date(2026, 6, 1)) == "2022-2026" and cteni.obdobi(dt.date(2026, 11, 23), 1) == "2026-2030"
    assert cteni.obdobi(dt.date(2026, 11, 11), 98) == "2022-2026"          # still the old one under its high number
    # the members' page is the old one's until the new one has met, at the latest for two months
    assert jobs._ted({"2022-2026"}, dt.date(2026, 11, 1)) == "2022-2026"
    assert jobs._ted({"2022-2026"}, dt.date(2027, 1, 1)) == "2026-2030" == jobs._ted({"2022-2026", "2026-2030"}, dt.date(2026, 11, 24))


def test_members_committees_and_attendance():
    strom = lxml.html.document_fromstring(SLOZENI)
    lide = cteni.slozeni(strom, "#data h3", "#data strong")
    assert [(x["jmeno"], x["skupina"]) for x in lide][-2:] == [("Jan Dub", "Zelení"), ("Eva Lípová", "Zelení")] and len(lide) == 5
    assert cteni.vybor(lxml.html.document_fromstring(VYBOR), "table tr") == [
        {"jmeno": "Jan Dub", "funkce": "předseda"}, {"jmeno": "Cizí Člověk", "funkce": "člen"}, {"jmeno": "Ing. Petr Starý", "funkce": "člen"}]
    u = cteni.ucast(UCAST)
    assert u["2026-2030"] == {"Ing. Petr Starý": (1, 1), "Jan Dub": (1, 0)} and u["2022-2026"]["Eva Lípa"] == (24, 20)


def test_the_years_of_a_council_add_up():
    rok = " Rada města\n        {r}\n  příjmení a jméno   {d}   počet\n 1   Petr Starý      {n}   {b}   90%\n"
    assert cteni.ucast(rok.format(r=2025, d="13.1. 27.1.", n=26, b=23) + "\f" + rok.format(r="2022    2023", d="14.11. 28.11.", n=31, b=28)) \
        == {"2022-2026": {"Petr Starý": (57, 51)}}


# --- download and database -----------------------------------------------------------------------------

ORGAN = {"id": "zm", "nazev": "Zastupitelstvo města", "jednotka": "x", "mandatu": 5, "clenove": {
    "stranka": "https://mesto.cz/zm/", "skupina": "#data h3", "jmeno": "#data strong", "nazvy": {"Z+L": "Zelení"},
    "jmena": {"Eva Lípa": "Eva Lípová"},
    "hlasovani": {"stranky": ["https://mesto.cz/zapisy"], "vzor": r"^Hlasování (?P<num>\d+)\. ZM \((?P<d>\d+)\.(?P<m>\d+)\.(?P<y>\d{4})\)"},
    "ucast": "https://mesto.cz/ucast",
    "videa": {"stranky": ["https://mesto.cz/videa"], "vzor": r"^(?P<num>\d+)\. zasedání - (?P<d>\d+)\. (?P<m>\d+)\. (?P<y>\d{4})"},
    "vybory": {"stranka": "https://mesto.cz/vybory", "odkazy": "a"}}}
ZAPISY = """<a href="/h1.pdf">Hlasování 1. ZM (23.11.2026)</a><a href="/z1.pdf">1. ZM (23.11.2026)</a><a href="/h16.pdf">Hlasování 16. ZM (2.12.2024)</a>"""


@pytest.fixture
def mesto(monkeypatch, tmp_path):
    """A town's web in memory; `web` maps a path to a response body, `cteno` lists what was asked for."""
    web = {"/zm/": SLOZENI, "/zapisy": ZAPISY, "/videa": '<a href="https://youtu.be/x">1. zasedání - 23. 11. 2026</a>',
           "/vybory": '<a href="/fv">Finanční výbor</a>', "/fv": VYBOR,
           "/ucast": "%PDF" + UCAST, "/h1.pdf": "%PDF" + ZAZNAM, "/h16.pdf": "%PDF" + KLUBY.format(c=16)}
    cteno = []

    def odpoved(r):
        cteno.append(r.url.path)
        t = web.get(r.url.path)
        return httpx.Response(502) if t is None else httpx.Response(200, content=t.encode(), headers={"Content-Type": "text/html; charset=utf-8"})
    monkeypatch.setattr(jobs, "DATA", tmp_path / "zastupitele")
    monkeypatch.setattr(jobs, "client", lambda: httpx.Client(transport=httpx.MockTransport(odpoved)))
    monkeypatch.setattr(jobs, "pdf_text", lambda b: b.decode().removeprefix("%PDF"))
    o = config.Organ.model_validate(ORGAN)
    monkeypatch.setattr(jobs, "organy", lambda: [o])
    monkeypatch.setattr(queries, "organ", lambda i: o if i == "zm" else None)
    return web, cteno


def test_download_and_rows(mesto):
    web, cteno = mesto
    r = jobs.stahnout()
    assert r == {"nove": ["zm-2024-12-02-16", "zm-2026-11-23-1"], "pozor": [], "chyby": []} and "/z1.pdf" not in cteno
    d = jobs.sestavit()
    osoby = {i: j for i, j, _ in d["osoby"]}
    assert osoby == {"petr-stary": "Ing. Petr Starý", "jana-nova-bila": "Mgr. Jana Nová Bílá, Ph.D.", "ota-mlady": "Bc. Ota Mladý",
                     "jan-dub": "Jan Dub", "eva-lipova": "Eva Lípová"}           # one person each, a changed surname too
    m = d["mandaty"]
    assert m["petr-stary", "zm", "2022-2026"] == {"skupina": "Modří", "poradi": 100, "soucasny": False, "jednani": 25, "ucast": 24}
    assert m["eva-lipova", "zm", "2026-2030"]["soucasny"] and m["eva-lipova", "zm", "2022-2026"]["ucast"] == 20
    assert not any(t == "2006-2010" for _, _, t in m)                 # an old attendance table alone is no term here
    assert ("zm-2026-11-23-1-1", "jan-dub", "Zelení", "nepritomen") in d["hlasy"]        # the club as the web names it
    assert d["vybory"] == [("jan-dub", "zm", "Finanční výbor", "předseda", "https://mesto.cz/fv"), ("petr-stary", "zm", "Finanční výbor", "člen", "https://mesto.cz/fv")]
    assert [z["video"] for z in d["zasedani"]] == [None, "https://youtu.be/x"]


def test_what_does_not_download_keeps_the_last_state(mesto):
    web, cteno = mesto
    jobs.stahnout()
    pred = jobs.sestavit()
    web["/zm/"], web["/ucast"], web["/h1.pdf"] = "<h1>Údržba</h1>", None, "%PDF" + "Něco úplně jiného\n" * 200
    r = jobs.stahnout()
    assert r["nove"] == [] and len(r["chyby"]) == 3 and "nejspíš se změnila" in r["chyby"][0]
    assert jobs.sestavit() == pred


def test_old_documents_are_not_downloaded_again(mesto, monkeypatch):
    web, cteno = mesto
    monkeypatch.setattr(jobs, "ZNOVU", 1)
    jobs.stahnout()
    cteno.clear()
    web["/h1.pdf"] += "\nopraveno"
    assert jobs.stahnout()["nove"] == ["zm-2026-11-23-1"] and "/h16.pdf" not in cteno


@pytest.fixture
def databaze(mesto):
    import psycopg

    from petka import db
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError:
        pytest.skip("no local database")
    jobs.stahnout()
    jobs.nahrat()
    yield mesto
    with db.connect() as conn:
        conn.execute("DELETE FROM zast_osoby")
        conn.execute("DELETE FROM zast_zasedani")
        conn.commit()


def test_queries(databaze):
    assert queries.obdobi() == ["2026-2030", "2022-2026"]
    o = queries.osoba("ota-mlady")
    assert {s["obdobi"]: (s["pro"], s["zdrzel"], s["celkem"]) for s in o["souhrn"]} == {"2026-2030": (1, 0, 1), "2022-2026": (0, 2, 2)}
    assert [h["nazev"] for h in queries.hlasy_osoby("ota-mlady", co="vse")] == [
        "Volba primátora", "Protinávrh p. Dub Oprava střechy divadla a příspěvek na provoz v roce 2025", "Schválení návrhové komise"]
    assert len(queries.hlasy_osoby("ota-mlady")) == 2                         # without the procedural one
    assert [h["poradi"] for h in queries.hlasy_osoby("jan-dub", co="jinak")] == [2]      # for what didn't pass
    assert queries.hlasy_osoby("petr-stary", co="jinak") == []                # against what didn't pass is no difference
    assert [h["bod"] for h in queries.hledat("STŘECHY divadla")] == ["9a"] and queries.hledat("100% _") == []
    assert [x["id"] for x in queries.najit_osoby("stary")] == ["petr-stary"] == [x["id"] for x in queries.najit_osoby("Petr Starý")]
    assert queries.hlasovani("zm-2024-12-02-16", 1)["dalsi"] == 2 and queries.hlasovani("zm-2024-12-02-16", 9) is None


def test_a_second_load_replaces_the_first(databaze):
    n = jobs.nahrat()
    assert n == {"osob": 5, "jednani": 2, "hlasovani": 3} == jobs.nahrat()


def test_a_vote_and_its_resolution_only_when_there_is_no_doubt():
    assert queries._stejne("Oprava střechy divadla, příspěvek", "Oprava střechy divadla příspěvek")
    assert not queries._stejne("Různé", "Různé") and not queries._stejne("Rozpočtové opatření odboru školství", "Rozpočtové opatření odboru dopravy")


STRANKY = """
import json, sys
from fastapi.testclient import TestClient
from petka import db, nav, config
from petka.beh import ulohy
from petka.usneseni import store
from petka.zastupitele import cteni, jobs
from petka.web.app import app
db.migrate()
jobs.nahrat()
t = TestClient(app, raise_server_exceptions=False)
out = {p: (r.status_code, r.text) for p in sys.argv[1:] for r in [t.get(p, follow_redirects=False)]}
with db.connect() as c:
    c.execute("DELETE FROM zast_osoby"); c.execute("DELETE FROM zast_zasedani"); c.commit()
db.pool().close()
print(json.dumps({"menu": [i.label for g in nav.SHOWN for i in g.items], "ulohy": [u.name for u in ulohy.ULOHY], "stranky": out}))
"""


def test_the_pages(databaze, tmp_path):
    """In a fresh interpreter: with `clenove` in the configuration the pages come from this section."""
    import yaml
    cfg = yaml.safe_load((ROOT / "config" / "priklady" / "usti.yaml").read_text())
    cfg["organy"] = [{**ORGAN, "jednotka": "usti", "zapisy": next(o["zapisy"] for o in cfg["organy"] if o["id"] == "zm")}]
    (tmp_path / "portal.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True))
    cesty = ["/radnice/zastupitele", "/radnice/zastupitele?obdobi=2022-2026", "/radnice/zastupitele/ota-mlady", "/radnice/zastupitele/ota-mlady?hlasy=jinak&strana=x",
             "/radnice/zastupitele/hlasovani", "/radnice/zastupitele/hlasovani?q=divadla", "/radnice/zastupitele/hlasovani/zm-2024-12-02-16",
             "/radnice/zastupitele/hlasovani/zm-2024-12-02-16/2", "/radnice/zastupitele/ucast", "/api/v1/zastupitele", "/api/v1/zastupitele/hlasovani/zm-2026-11-23-1",
             "/hledat?q=divadla", "/hledat?q=mladý", "/zdroje", "/sitemap.xml", "/radnice/zastupitele/nikdo", "/radnice/zastupitele/hlasovani/nic", "/radnice/zastupitele/hlasovani/zm-2024-12-02-16/²"]
    r = subprocess.run([sys.executable, "-c", STRANKY, *cesty], cwd=ROOT, capture_output=True, text=True, timeout=120, env={
        **os.environ, "PETKA_CONFIG": str(tmp_path / "portal.yaml"), "DATA_DIR": str(tmp_path), "PYTHONUTF8": "1"})
    assert r.returncode == 0, r.stderr[-2000:]
    d = json.loads(r.stdout.strip().splitlines()[-1])
    kody = {p: s[0] for p, s in d["stranky"].items()}
    assert "Zastupitelé" in d["menu"] and "zastupitele" in d["ulohy"]
    assert [p for p, k in kody.items() if k != 200] == cesty[-3:] and set(kody[p] for p in cesty[-3:]) == {404}
    s = {p: t for p, (_, t) in d["stranky"].items()}
    assert "Modří" in s[cesty[0]] and "3 mandáty z 5" in s[cesty[0]]
    assert "Bc. Ota Mladý" in s[cesty[2]] and "Volba primátora" in s[cesty[2]] and "Schválení návrhové komise" not in s[cesty[2]]
    assert "Žádné takové hlasování" in s[cesty[3]] and "bez hlasu" in s[cesty[7]].lower() and "Neprošlo" in s[cesty[7]]
    assert "/radnice/zastupitele/ota-mlady" in s["/hledat?q=mladý"] and "https://mesto.cz/ucast" in s["/zdroje"] and "zm-2026-11-23-1" in s["/sitemap.xml"]
    assert len(json.loads(s[cesty[10]])["hlasovani"][0]["hlasy"]) == 5
