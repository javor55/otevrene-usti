"""Running the portal: health without a database, security headers, API docs without other servers,
security.txt and the manifest from the configuration."""

import datetime as dt
import re
import time
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from petka import config, db
from petka.web.app import app

STATIC = Path(__file__).resolve().parents[1] / "src" / "petka" / "web" / "static"


REAL_POOL = db.pool          # at import, before conftest replaces it when there is no database


@pytest.fixture
def dead(monkeypatch):
    """The real pool against a port where nothing listens."""
    monkeypatch.setattr(db, "URL", "postgresql://nikdo@127.0.0.1:9/x")
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setattr(db, "pool", REAL_POOL)
    yield
    if db._pool is not None:
        db._pool.close(timeout=1)


def test_health_answers_soon_without_a_database(dead):
    c = TestClient(app, raise_server_exceptions=False)
    t = time.monotonic()
    r = c.get("/healthz")
    assert r.status_code == 503 and r.json()["ok"] is False and time.monotonic() - t < 3


def test_a_page_without_a_database_says_so(dead):
    c = TestClient(app, raise_server_exceptions=False)
    t = time.monotonic()
    r = c.get("/radnice/usneseni")
    assert r.status_code == 503 and "Data teď nejsou dostupná" in r.text and r.headers["retry-after"] == "60"
    assert time.monotonic() - t < 8
    assert c.get("/api/v1/zaznamy").json() == {"detail": "Data teď nejsou dostupná"}


def test_the_scheduler_is_healthy_while_its_watchdog_runs():
    from petka import cli
    try:
        with db.connect(connect_timeout=2) as conn:
            conn.execute("DELETE FROM beh WHERE uloha = 'hlidac'")
            conn.commit()
            assert cli.zdravi(None) == 1
            conn.execute("INSERT INTO beh (uloha, zacatek, konec, ok) VALUES ('hlidac', now(), now(), false)")   # it ran; what it found is another matter
            conn.commit()
            assert cli.zdravi(None) == 0
            conn.execute("UPDATE beh SET konec = now() - interval '21 minutes' WHERE uloha = 'hlidac'")
            conn.commit()
            assert cli.zdravi(None) == 1
    except psycopg.OperationalError:
        pytest.skip("no local database")


def test_security_headers_are_everywhere(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "tajne-heslo-pro-testy")

    @app.get("/_spadne", include_in_schema=False)
    def boom():
        raise RuntimeError("test")
    route = app.router.routes.pop()
    app.router.routes.insert(0, route)
    try:
        c = TestClient(app, raise_server_exceptions=False)
        for url, status in (("/soukromi", 200), ("/neni", 404), ("/_spadne", 500), ("/admin/prihlaseni", 200),
                            ("/admin/api/kontrola", 405), ("/api/docs", 200), ("/robots.txt", 200), ("/static/style.css", 200)):
            r = c.get(url)
            assert r.status_code == status, url
            h = r.headers
            assert "default-src 'self'" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"], url
            assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] and h["x-frame-options"] == "DENY", url
    finally:
        app.router.routes.remove(route)


def test_no_template_has_what_the_policy_blocks():
    for f in (STATIC.parent / "templates").rglob("*.html"):
        for tag in re.findall(r"<script\b[^>]*>", text := f.read_text(encoding="utf-8")):
            assert "src=" in tag or 'type="application/json"' in tag, f"{f.name}: {tag}"
        assert not re.search(r"<[^>]*\son(click|change|load|submit|input|error)=", text), f.name


def test_api_docs_load_nothing_from_other_servers():
    c = TestClient(app)
    page = c.get("/api/docs").text
    links = re.findall(r'(?:src|href)="([^"]+)"', page)
    assert len(links) >= 5 and all(u.startswith("/") and not u.startswith("//") for u in links)
    for u in links:
        if u.startswith("/static/"):
            assert c.get(u).status_code == 200, u
    assert c.get(re.search(r'data-openapi="([^"]+)"', page)[1]).json()["paths"]
    assert "Apache" in (STATIC / "swagger" / "LICENSE.txt").read_text(encoding="utf-8")


def test_security_txt_has_a_contact_and_does_not_expire(monkeypatch):
    c = TestClient(app)
    text = c.get("/.well-known/security.txt").text
    assert f"Contact: mailto:{config.get().portal.kontakt}\n" in text and config.get().portal.kontakt
    expires = dt.datetime.fromisoformat(re.search(r"Expires: (\S+)", text)[1])
    assert dt.timedelta(days=300) < expires - dt.datetime.now(dt.UTC) < dt.timedelta(days=366)       # RFC 9116: under a year
    cfg = config.get()
    empty = cfg.model_copy(update={"portal": cfg.portal.model_copy(update={"kontakt": ""})})
    monkeypatch.setattr(config, "get", lambda: empty)
    assert c.get("/.well-known/security.txt").status_code == 404


def test_the_manifest_has_the_brand_colour(monkeypatch):
    cfg = config.get()
    z = cfg.portal.znacka.model_copy(update={"barva": "#0a5c8a"})
    blue = cfg.model_copy(update={"portal": cfg.portal.model_copy(update={"znacka": z})})
    monkeypatch.setattr(config, "get", lambda: blue)
    m = TestClient(app).get("/site.webmanifest").json()
    assert m["theme_color"] == "#0a5c8a" and m["background_color"] == "#ffffff" and m["display"] == "standalone"


def test_notifications_name_the_portal_that_sends_them():
    for f in STATIC.glob("*.js"):
        assert "Pětk" not in f.read_text(encoding="utf-8"), f.name
    text = (STATIC.parent / "templates" / "ulice" / "upozorneni.html").read_text(encoding="utf-8")
    assert 'data-portal="{{ SITE_NAME }}"' in text
