"""Own sections over records from the configuration alone (`sekce.<slug>.typ: seznam`,
petka.zdroje.obecne): checked when the configuration loads, a page in the menu that lists the
records of its sources (a fresh interpreter: the registry and the menu are built at import)."""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from petka import config

ROOT = Path(__file__).resolve().parents[1]
BASE = yaml.safe_load((ROOT / "config" / "priklady" / "usti.yaml").read_text())

OWN = """
sekce:
  akce:
    typ: seznam
    nazev: Akce ve městě
    otazka: Co se ve městě chystá?
    zdroje: [kalendar]
  smlouvy-mesta:
    typ: seznam
    nazev: Smlouvy města
    otazka: S kým město uzavřelo smlouvu?
    skupina: finance
zdroje:
  - id: kalendar
    nazev: Kalendář akcí
    druh: akce
    stahovani: {url: "https://example.org/akce.json", format: json}
    mapovani: {klic: id, titulek: nazev}
    stranka: https://example.org/akce
"""


def with_own(own: str) -> str:
    """The Ústí example with the sections and sources of `own` added to its own."""
    data, extra = copy.deepcopy(BASE), yaml.safe_load(own)
    data.setdefault("sekce", {}).update(extra["sekce"])
    data["zdroje"] = (data.get("zdroje") or []) + extra["zdroje"]
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def test_own_sections_are_checked():
    assert config.parse(with_own(OWN)).sekce["akce"].typ == "seznam"
    with pytest.raises(config.ConfigError) as e:
        config.parse(with_own(OWN.replace("    otazka: Co se ve městě chystá?\n", "")))
    assert any("nazev" in m and "otazka" in m for _, m in e.value.errors)
    with pytest.raises(config.ConfigError) as e:
        config.parse(with_own(OWN.replace("zdroje: [kalendar]", "zdroje: [kalendar, neni]")))
    assert any("neznámý zdroj neni" in m for _, m in e.value.errors)
    with pytest.raises(config.ConfigError):
        config.parse(with_own(OWN.replace("  akce:\n", "  Akce Města:\n")))


PROBE = """
import copy
import json
from petka import db, nav, sections
ok = True
try:
    with db.connect() as c:
        c.execute("DELETE FROM zaznamy WHERE zdroj = 'kalendar'")
        for i in range(35):
            c.execute('''INSERT INTO zaznamy (zdroj, klic, druh, titulek, zverejneno, lat, lon, jednotky, atributy,
                                              stav, prvni, zmeneno, videno)
                         VALUES ('kalendar', %s, 'akce', %s, now() - %s * interval '1 day', 50.66, 14.03, %s, '{}',
                                 'aktivni', now(), now(), now())''',
                      (f"a{i}", f"Koncert číslo {i}", i, ["strekov"] if i % 2 else []))
        # the boards' notices live in a table of their own (the task `deska`)
        c.execute("DELETE FROM notices WHERE id LIKE 'nov-%'")
        for board in ("deska-nestemice", "deska-vyhlasky"):
            c.execute("INSERT INTO notice_boards (id, name, url, page) VALUES (%s, %s, '', '') ON CONFLICT DO NOTHING", (board, board))
            for i, age in enumerate((1, 40)):
                c.execute('''INSERT INTO notices (id, board, url, title, published, kind, vlastni)
                             VALUES (%s, %s, 'https://example.org/x', %s, current_date - %s, 'ostatni', true)''',
                          (f"nov-{board}-{i}", board, f"Vyvěšeno {board} {i}", age))
        c.commit()
except Exception:
    ok = False
from fastapi.testclient import TestClient
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
rows = lambda p: t.get(p).text.count('<li class="row"')
out = {
    "menu": {g.label: [(i.label, i.href) for i in g.items if i.slug in ("akce", "smlouvy-mesta")] for g in nav.SHOWN},
    "registry": [s.slug for s in sections.REGISTRY if s.slug in ("akce", "smlouvy-mesta")],
    "area": t.get("/mesto", follow_redirects=False).headers.get("location"),
    "empty": t.get("/finance/smlouvy-mesta").status_code,
    "bad_obvod": t.get("/mesto/akce?obvod=xx").status_code,
}
if ok:
    out.update(page1=rows("/mesto/akce"), page2=rows("/mesto/akce?strana=2"), search=rows("/mesto/akce?q=koncert+12"),
               nestemice=rows("/mesto/akce?obvod=nestemice"), strekov=rows("/mesto/akce?obvod=strekov&strana=2"),
               deska_nestemice=t.get("/novinky?obvod=nestemice").text, deska_strekov=t.get("/novinky?obvod=strekov").text,
               novinky=rows("/novinky"), novinky_nestemice=rows("/novinky?obvod=nestemice"),
               rss=t.get("/novinky.rss").text.count("<item>"), v_hlavicce='href="/novinky"' in t.get("/").text)
    with db.connect() as c:
        c.execute("DELETE FROM notices WHERE id LIKE 'nov-%'")
        c.commit()
print(json.dumps(out))
"""


def test_own_section_is_a_page_of_its_area(tmp_path):
    cfg = tmp_path / "portal.yaml"
    cfg.write_text(with_own(OWN), encoding="utf-8")
    env = {**os.environ, "PETKA_CONFIG": str(cfg), "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True, check=True,
                         cwd=ROOT, timeout=180)
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert r["registry"] == ["akce", "smlouvy-mesta"]
    assert r["menu"]["Město"] == [["Akce ve městě", "/mesto/akce"]]           # a new area
    assert r["menu"]["Finance"] == [["Smlouvy města", "/finance/smlouvy-mesta"]]   # an existing one
    assert r["area"] == "/mesto/akce"
    assert r["bad_obvod"] == 422
    assert r["empty"] == 200
    if "page1" not in r:
        pytest.skip("no local database")
    assert (r["page1"], r["page2"], r["search"]) == (30, 5, 1)
    assert r["nestemice"] == 18          # the records for the whole town
    assert r["strekov"] == 5             # all 35 concern Střekov: 30 + 5
    # Co je nového: the last 14 days of every source (days 0…14), in the header, also as RSS
    # and the two fresh notices of the boards
    assert (r["novinky"], r["novinky_nestemice"], r["rss"]) == (17, 10, 17)
    # an obvod's own news first, those for the whole town apart
    own, town = r["deska_nestemice"].split("<details class=\"news-town\">")
    assert "Vyvěšeno deska-nestemice 0" in own and "Koncert" not in own and "/radnice/uredni-deska/nov-deska-nestemice-0" in own
    assert "Novinky pro celé město (9)" in town and "Vyvěšeno deska-vyhlasky 0" in town and "Koncert číslo 2" in town
    assert "deska-nestemice 1" not in own + town and "Vyvěšeno deska-nestemice" not in r["deska_strekov"]
    assert "Koncert číslo 1<" in r["deska_strekov"].split("<details class=\"news-town\">")[0]
    assert r["v_hlavicce"]
