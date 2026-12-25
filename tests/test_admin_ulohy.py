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
    assert set(re.findall(r'<tr id="([^"]+)"', page)) == {i.name for i in scheduler.plan(hlidac=False)}      # trials too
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
    from petka.beh import zivot
    z = zivot.Zivot("doprava", cas.ted(), postup=lambda: {"i": 3, "z": 8, "co": "Hlavní <ulice>"})
    z.start()
    row = c.get("/admin/ulohy").text.split('<tr id="doprava"')[1].split("</tr>")[0]
    assert "Běží" in row and "3 z 8" in row and "Hlavní &lt;ulice&gt;" in row and "Zastavit" in row and "Spustit teď" not in row
    assert c.get("/admin/api/ulohy").json()["bezi"]["doprava"]["postup"] == "3 z 8"
    z.konec()
    assert "Zastavit" not in c.get("/admin/ulohy").text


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
    for path in ("spustit", "uvolnit", "zastavit", "prepnout"):
        r = other.post(f"/admin/ulohy/{path}", data={"uloha": "doprava", "klic": "x", "zapnout": "false"}, follow_redirects=False)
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


@pytest.fixture
def cfg_file(tmp_path, monkeypatch):
    from petka import config
    p = tmp_path / "portal.yaml"
    p.write_bytes(config.path().read_bytes())
    monkeypatch.setenv("PETKA_CONFIG", str(p))
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    return p


def test_a_task_is_paused_and_switched_on_again(c, cfg_file):
    from petka import config
    pozadavky.navazat("mista", timedelta(hours=1))
    assert "Naváže sama" in c.get("/admin/ulohy").text
    r = c.post("/admin/ulohy/prepnout", data={"uloha": "mista", "zapnout": "false"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy?stav=pozastaveno"
    assert config.load().ulohy["mista"].zapnuto is False and len(list((cfg_file.parent / "historie").glob("*.yaml"))) == 1
    page = c.get("/admin/ulohy").text
    row = page.split('<tr id="mista"')[1].split("</tr>")[0]
    assert "Pozastavená" in row and "Zapnout" in row and "Spustit teď" not in row and "Naváže sama" not in page
    assert c.post("/admin/ulohy/spustit", data={"uloha": "mista"}).status_code == 404
    c.post("/admin/ulohy/prepnout", data={"uloha": "mista", "zapnout": "true"})
    assert config.load().ulohy["mista"].zapnuto is True
    assert "Spustit teď" in c.get("/admin/ulohy").text.split('<tr id="mista"')[1].split("</tr>")[0]
    assert c.post("/admin/ulohy/prepnout", data={"uloha": "rm", "zapnout": "false"}).status_code == 404


def test_the_log_of_a_run_and_stopping_it(c, monkeypatch):
    import logging

    from petka.beh import zivot
    monkeypatch.setattr(zivot, "TEP", 999)                   # the run is this very process: it must not stop itself
    logging.getLogger().setLevel(logging.INFO)
    assert "Zatím žádný" in c.get("/admin/ulohy/doprava").text
    z = zivot.Zivot("doprava", cas.ted())
    z.start()
    logging.getLogger("x").info("stahuji <b>uzavírky</b>")
    nazev = zivot.logy("doprava")[0]["nazev"]
    page = c.get("/admin/ulohy/doprava").text
    assert "stahuji &lt;b&gt;uzavírky" in page and "Zastavit" in page
    assert "stahuji" in c.get(f"/admin/api/ulohy?uloha=doprava&zaznam={nazev}").json()["text"]
    r = c.post("/admin/ulohy/zastavit", data={"uloha": "doprava", "odkud": "uloha"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy/doprava?stav=zastavuje" and "Zastavuje se" in c.get("/admin/ulohy/doprava").text
    z.konec()
    r = c.get(f"/admin/ulohy/doprava/zaznam/{nazev}")
    assert "stahuji" in r.text and "attachment" in r.headers["content-disposition"]
    assert c.get("/admin/ulohy/doprava/zaznam/stav.json").status_code == 404 and c.get("/admin/ulohy/neni").status_code == 404
    other = TestClient(app)
    assert other.get("/admin/api/ulohy").status_code == 401
    r = other.get(f"/admin/ulohy/doprava/zaznam/{nazev}", follow_redirects=False)
    assert r.status_code == 303 and "stahuji" not in r.text


def test_the_model_is_named_without_its_key_and_an_outage_is_said(c, monkeypatch):
    from petka.beh import zivot
    assert "Není nastavený" in c.get("/admin/ulohy").text or "ANTHROPIC_API_KEY" in __import__("os").environ
    for k, v in {"LLM_BACKEND": "gemini", "LLM_MODEL": "model-maly", "LLM_REVIEW_MODEL": "model-velky", "LLM_API_KEY": "tajny-klic-123"}.items():
        monkeypatch.setenv(k, v)
    zivot.model_nejede("došel kredit, nebo není nastavené placení")
    page = c.get("/admin/ulohy").text
    assert "model-maly" in page and "model-velky" in page and "došel kredit" in page and "tajny-klic" not in page
    zivot.model_jede()
    assert "došel kredit" not in c.get("/admin/ulohy").text


def test_backups_are_for_the_signed_in(c, tmp_path):
    from petka import zaloha
    zaloha.SLOZKA.mkdir(parents=True)
    (zaloha.SLOZKA / "zaloha-20261225-023000.tar.gz").write_bytes(b"zaloha")
    page = c.get("/admin/zalohy").text
    assert "25. 12. 02:30" in page and "Zálohovat teď" in page
    assert c.get("/admin/zalohy/zaloha-20261225-023000.tar.gz").content == b"zaloha"
    assert c.get("/admin/zalohy/portal.yaml").status_code == 404
    r = TestClient(app).get("/admin/zalohy/zaloha-20261225-023000.tar.gz", follow_redirects=False)
    assert r.status_code == 303 and r.content != b"zaloha"
    r = c.post("/admin/ulohy/spustit", data={"uloha": "zaloha", "odkud": "zalohy"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/zalohy?stav=zadano" and claim(["zaloha"]) == ["zaloha"]


def test_a_run_that_was_over_between_two_looks_is_noticed(c):
    otisk = lambda u="": c.get(f"/admin/api/ulohy?uloha={u}").json()["otisk"]       # noqa: E731
    prvni, jina = otisk(), otisk("deska")
    assert f'data-otisk="{prvni}"' in c.get("/admin/ulohy").text
    c.post("/admin/ulohy/spustit", data={"uloha": "mista"})
    druhy = otisk()
    claim(["mista"])
    beh("mista")
    assert len({prvni, druhy, otisk()}) == 3 and otisk("deska") == jina
    assert c.get("/admin/api/ulohy?uloha=neni").status_code == 404
