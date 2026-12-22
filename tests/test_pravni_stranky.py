"""Soukromí and Přístupnost say only what is true for this deployment, and nothing leads to the
original project's repository (AUDIT_TICKETS.md, ID-011 and ID-012). Each configuration in its own
interpreter: it is read once, at import."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ENV = ("SENTRY_DSN", "EMBED_URL", "ADMIN_TOKEN", "VAPID_PUBLIC_KEY")

PROBE = """
import json, sys
from petka import db, nav
try:
    with db.pool().connection(timeout=3) as c: c.execute("SELECT 1")
    live = True
except Exception:
    import psycopg
    db.pool = lambda: (_ for _ in ()).throw(psycopg.OperationalError("no database")); live = False
from petka.sections import SECTIONS
from fastapi.testclient import TestClient
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
paths = ["/soukromi", "/pristupnost", "/neni"]
if live:
    paths += ["/", "/prehled", "/data", "/radnice/usneseni/metodika"] + [i.href for g in nav.SHOWN for i in g.items]
out = {p: t.get(p) for p in dict.fromkeys(paths)}
assert {r.status_code for p, r in out.items() if p != "/neni"} == {200}, {p: r.status_code for p, r in out.items()}
print(json.dumps({p: r.text for p, r in out.items()}))
if live: db.pool().close()
"""


def pages(cfg: Path, **env) -> dict:
    e = {k: v for k, v in os.environ.items() if k not in ENV} | {"PETKA_CONFIG": str(cfg), "PYTHONUTF8": "1"} | env
    out = subprocess.run([sys.executable, "-c", PROBE], env=e, capture_output=True, text=True, cwd=ROOT, timeout=180)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def example(name: str) -> Path:
    return ROOT / "config" / "priklady" / name


@pytest.mark.parametrize("name", ["usti.yaml", "teplice.yaml"])
def test_a_new_town_claims_nothing_of_the_original_portal(name):
    p = pages(example(name))
    for url, text in p.items():
        assert "xaralis" not in text and "mailto:\"" not in text, url
        assert "/static/icons/" not in text, url
    s, a = p["/soukromi"], p["/pristupnost"]
    for claim in ("na našem serveru v Česku", "90 dnech", "Platné od", "cookie a po pokusu", "poskytovatel (Google", "limitu počtu dotazů"):
        assert claim not in s, claim
    assert "do logu serveru" in s and "Dotazy se nikam dál neposílají" in s
    assert "zatím nebyla posouzena" in a and "Lighthouse" not in a and "částečně v souladu" not in a


def test_the_pages_follow_the_environment_and_the_configuration(tmp_path):
    c = yaml.safe_load(example("usti.yaml").read_text(encoding="utf-8"))
    c["portal"] |= {"kontakt": "portal@example.cz", "repozitar": "https://git.example/mesto/portal",
                    "soukromi": {"server": "v Česku", "chyby": "u nás", "chyby_dny": 30, "platnost": "2027-01-15"},
                    "pristupnost": {"datum": "2027-01-10", "zpusob": ["test klávesnicí"], "povinny_subjekt": True}}
    f = tmp_path / "portal.yaml"
    f.write_text(yaml.safe_dump(c, allow_unicode=True), encoding="utf-8")
    p = pages(f, SENTRY_DSN="http://k@127.0.0.1:9/1", EMBED_URL="http://127.0.0.1:9", ADMIN_TOKEN="x" * 20, VAPID_PUBLIC_KEY="k")
    s, a = p["/soukromi"], p["/pristupnost"]
    for claim in ("Server portálu běží v Česku", "Záznamy jsou u nás a mažou se po 30 dnech.", "Platné od 15. 1. 2027",
                  "server pro hledání podle smyslu", "cookie", "poskytovatel (Google", 'href="mailto:portal@example.cz"'):
        assert claim in s, claim
    assert "nikam dál neposílají" not in s and "127.0.0.1" not in s
    assert "vypracováno 10. 1. 2027" in a and "test klávesnicí." in a and "dobrovolně" not in a
    if "/data" in p:
        assert "https://git.example/mesto/portal/blob/main/docs/otevrena-data.md" in p["/data"]
        assert "tree/main" not in p["/data"]                 # no data in git without sekce.usneseni.data


def test_the_original_portal_keeps_its_statements():
    p = pages(example("pardubice-mo5.yaml"), SENTRY_DSN="", EMBED_URL="http://127.0.0.1:9")
    assert "běží na našem serveru v Česku" in p["/soukromi"] and "Platné od 16. 11. 2026" in p["/soukromi"]
    assert "Lighthouse a axe" in p["/pristupnost"] and "přezkoumáno 1. 11. 2026" in p["/pristupnost"]


def test_no_link_to_the_original_repository_in_the_code():
    for f in (ROOT / "src").rglob("*"):
        if f.suffix in (".py", ".html", ".js"):
            assert "xaralis" not in f.read_text(encoding="utf-8"), f


def test_an_assessment_says_how():
    from petka import config
    with pytest.raises(ValueError, match="zpusob"):
        config.Pristupnost(datum="2027-01-10")


def test_caddy_keeps_no_visitors():
    text = (ROOT / "deploy" / "compose" / "Caddyfile").read_text(encoding="utf-8")
    site = text.split("{$DOMENA} {")[1]
    assert "\n\tlog" not in site and "request>client_ip delete" in text
