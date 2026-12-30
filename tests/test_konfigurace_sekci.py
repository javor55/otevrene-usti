"""Sections, menu and tasks follow the configuration: a portal run with the Ústí example has no
Pardubice-only sections, their pages, API and tasks (a fresh interpreter: the registry is read
once, at import)."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = """
import json, psycopg
from petka import db
db.pool = lambda: (_ for _ in ()).throw(psycopg.OperationalError("no database"))
from petka import nav, sections
from petka.beh import ulohy
from fastapi.testclient import TestClient
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
print(json.dumps({
    "sekce": [s.slug for s in sections.REGISTRY],
    "menu": [i.label for g in nav.SHOWN for i in g.items],
    "ulohy": [u.name for u in ulohy.ULOHY],
    "status": {p: t.get(p, follow_redirects=False).status_code
               for p in ["/verejny-prostor/parkovani", "/api/v1/parkovani", "/soukromi"]},
}))
"""


def probe(config: str) -> dict:
    env = {**os.environ, "PETKA_CONFIG": str(ROOT / "config" / "priklady" / config), "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True, check=True,
                         cwd=ROOT, timeout=120)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_usti_runs_only_its_sections():
    r = probe("usti.yaml")
    assert "parkovani" not in r["sekce"] and "usneseni" in r["sekce"]
    assert "Parkování" not in r["menu"] and "Usnesení" in r["menu"]
    assert "parkovani" not in r["ulohy"] and "deska" in r["ulohy"]
    assert "zastupitele" in r["sekce"] and "Zastupitelé" in r["menu"] and "zastupitele" in r["ulohy"]      # from the town's own pages
    assert r["status"] == {"/verejny-prostor/parkovani": 404, "/api/v1/parkovani": 404, "/soukromi": 200}


PAGES = """
import json, psycopg
from petka import db, nav
try:
    with db.pool().connection() as c: c.execute("SELECT 1")
except Exception:
    print(json.dumps(None)); raise SystemExit
from fastapi.testclient import TestClient
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
paths = ["/", "/prehled", "/data", "/soukromi"] + [i.href for g in nav.SHOWN for i in g.items]
print(json.dumps({p: t.get(p, follow_redirects=False).status_code for p in dict.fromkeys(paths)}))
db.pool().close()
"""


def test_usti_pages_render_for_the_whole_town():
    """A web for the whole town (its unit is the town, not an obvod) renders every page of its
    menu, the front page and the catalog against a real database, with no error."""
    env = {**os.environ, "PETKA_CONFIG": str(ROOT / "config" / "priklady" / "usti.yaml"), "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", PAGES], env=env, capture_output=True, text=True, check=True,
                         cwd=ROOT, timeout=180)
    status = json.loads(out.stdout.strip().splitlines()[-1])
    if status is None:
        import pytest
        pytest.skip("no local database")
    assert {p: s for p, s in status.items() if s >= 500} == {}
    assert status["/"] == 200 and status["/data"] == 200


BRAND = """
import json, psycopg
from petka import db
from fastapi.testclient import TestClient
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
page = t.get("/soukromi").text
try:
    psycopg.connect(db.URL, connect_timeout=2).close()
    usn = t.get("/radnice/usneseni").text
except psycopg.OperationalError:
    usn = None                      # the page needs a database
db.close()                          # an open pool would hold the process for 20 s
print(json.dumps({"logo": t.get("/znacka.svg?inv=1").text, "page": page, "usn": usn}))
"""


def _brand(config_text: str | None, tmp_path) -> dict:
    env = {**os.environ, "PYTHONUTF8": "1"}
    if config_text:
        p = tmp_path / "portal.yaml"
        p.write_text(config_text, encoding="utf-8")
        env["PETKA_CONFIG"] = str(p)
    out = subprocess.run([sys.executable, "-c", BRAND], env=env, capture_output=True, text=True, check=True,
                         cwd=ROOT, timeout=120)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_brand_of_a_new_town_is_its_own(tmp_path):
    """A new town gets the monogram of its short name and its own colour, not the original
    portal's „5“; the source of the minutes is the configured one (docs/ZLEPSENI.md, 4)."""
    usti = (ROOT / "config" / "priklady" / "usti.yaml").read_text(encoding="utf-8")
    a, b = usti.index("  znacka:\n"), usti.index("  popis: >-")
    r = _brand(usti[:a] + '  znacka: {barva: "#1d4f91"}\n' + usti[b:], tmp_path)
    assert ">Ú</text>" in r["logo"] and 'fill="#1d4f91"' in r["logo"]
    assert "/znacka.svg?inv=1" in r["page"] and "brand-inv.svg" not in r["page"]
    assert "--red: #1d4f91; --red-ink: #173e71;" in r["page"]
    if r["usn"] is not None:
        assert "usti.cz</a>" in r["usn"] and "pardubice.eu/zapisy" not in r["usn"]
    assert "Nejde o oficiální web města" not in r["page"] and "Projekt statutárního města" in r["page"]          # portal.oficialni


def test_original_portal_keeps_its_brand(tmp_path):
    r = _brand((ROOT / "config" / "priklady" / "pardubice-mo5.yaml").read_text(encoding="utf-8"), tmp_path)
    assert "brand-inv.svg" in r["page"] and "--red:" not in r["page"]
    if r["usn"] is not None:
        assert "pardubice.eu</a>" in r["usn"]
