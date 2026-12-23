"""/admin/ulohy: every scheduled task with its last run, runs asked for by a person, documents put
aside. The takeover of a new configuration by the running processes: tests/test_prevzeti.py."""

import json
import re
from datetime import timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from petka import db
from petka.beh import pozadavky, scheduler
from petka.spolecne import cas
from petka.web import relace
from petka.web.app import app

TOKEN = "tajne-heslo-pro-testy"


@pytest.fixture
def c(monkeypatch):
    try:
        with db.pool().connection(timeout=5) as conn:
            conn.execute("DELETE FROM beh_pozadavky")
            conn.execute("DELETE FROM beh WHERE uloha IN ('doprava', 'hlidac', 'deska')")
    except psycopg.OperationalError:
        pytest.skip("no local database")
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(relace, "pokusy", relace.Pokusy())
    c = TestClient(app)
    assert c.post("/admin/prihlaseni", data={"heslo": TOKEN, "jmeno": "Jana"}, follow_redirects=False).status_code == 303
    return c


def beh(uloha, pred=timedelta(minutes=5), ok=True, **kw):
    t = cas.ted() - pred
    with db.pool().connection() as conn:
        conn.execute("INSERT INTO beh (uloha, zacatek, konec, ok, souhrn, polozky, chyby) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (uloha, t, t + timedelta(seconds=9), ok, kw.get("souhrn", ""), json.dumps(kw.get("polozky", [])),
                      json.dumps(kw.get("chyby", []))))


def claim(names):
    with db.connect() as conn:
        return pozadavky.prevzit(conn, names)


def test_every_scheduled_task_is_on_the_page(c):
    beh("doprava", ok=False, souhrn="selhalo", chyby=["zdroj <b>neodpověděl</b>"], polozky=[{"text": "podívej se", "url": "/x"}])
    page = c.get("/admin/ulohy").text
    assert set(re.findall(r'<tr id="([^"]+)"', page)) == {i.name for i in scheduler.plan(hlidac=False)}
    row = page.split('<tr id="doprava"')[1].split("</tr>")[0]
    assert "Chyba" in row and "zdroj &lt;b&gt;neodpověděl" in row and '<a href="/x">podívej se</a>' in row and "9 s" in row
    assert "Plánovač se ještě neozval" in page
    beh("hlidac")
    assert "Plánovač se" not in c.get("/admin/ulohy").text


def test_a_request_is_started_once(c):
    r = c.post("/admin/ulohy/spustit", data={"uloha": "doprava"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/ulohy?stav=zadano"
    assert "stav=ceka" in c.post("/admin/ulohy/spustit", data={"uloha": "doprava"}, follow_redirects=False).headers["location"]
    assert "Čeká na plánovač" in c.get("/admin/ulohy").text
    assert claim(["deska"]) == []                                    # another scheduler's tasks
    assert claim(["deska", "doprava"]) == ["doprava"] and claim(["doprava"]) == []
    assert "Běží od" in c.get("/admin/ulohy").text
    beh("doprava", pred=timedelta(seconds=-1))
    assert "Běží od" not in c.get("/admin/ulohy").text


def test_an_old_request_is_void(c):
    pozadavky.pridat("doprava")
    with db.pool().connection() as conn:
        conn.execute("UPDATE beh_pozadavky SET vytvoreno = now() - interval '2 hours'")
    assert claim(["doprava"]) == []
    assert pozadavky.pridat("doprava") and claim(["doprava"]) == ["doprava"]


def test_only_known_tasks_from_this_site_by_a_signed_in_person(c):
    assert c.post("/admin/ulohy/spustit", data={"uloha": "rm"}).status_code == 404
    assert c.post("/admin/ulohy/spustit", data={"uloha": "doprava"}, headers={"origin": "https://evil.example"}).status_code == 403
    other = TestClient(app)
    for path in ("spustit", "uvolnit"):
        r = other.post(f"/admin/ulohy/{path}", data={"uloha": "doprava", "klic": "x"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/admin/prihlaseni?kam=/admin/ulohy"
    assert claim(["doprava"]) == []


def test_a_document_put_aside_can_be_released(c, tmp_path, monkeypatch):
    from petka.usneseni import jobs, store
    monkeypatch.setattr(store, "DATA", tmp_path)
    (tmp_path / "text").mkdir()
    (tmp_path / "text" / "zmo-1.txt").write_text("zápis")
    key = f"zmo-1:{store.text_sha('zmo-1')}"
    jobs._save_attempts({key: 2, "zmo-2:scan": 1, "zmo-1:starsi-verze": 2})
    assert [o["klic"] for o in jobs.odlozene()] == [key]              # not one with a try left, nor an old version
    page = c.get("/admin/ulohy").text
    assert key in page and "zmo-2" not in page
    r = c.post("/admin/ulohy/uvolnit", data={"klic": key}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy?stav=uvolneno" and jobs.odlozene() == []
    assert set(jobs._attempts()) == {"zmo-2:scan", "zmo-1:starsi-verze"}
    assert "stav=neni" in c.post("/admin/ulohy/uvolnit", data={"klic": key}, follow_redirects=False).headers["location"]
