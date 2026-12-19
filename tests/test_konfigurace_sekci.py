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
    assert r["status"] == {"/verejny-prostor/parkovani": 404, "/api/v1/parkovani": 404, "/soukromi": 200}


PAGES = """
import json, psycopg
from petka import db, nav
try:
    db.pool().connection().__enter__().execute("SELECT 1")
except Exception:
    print(json.dumps(None)); raise SystemExit
from fastapi.testclient import TestClient
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
paths = ["/", "/prehled", "/data", "/soukromi"] + [i.href for g in nav.SHOWN for i in g.items]
print(json.dumps({p: t.get(p, follow_redirects=False).status_code for p in dict.fromkeys(paths)}))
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
