"""Administration (petka.web.admin): off without ADMIN_TOKEN, sign-in, checking as you type,
saving only a valid file with the previous one kept, restoring a version, other sites refused."""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from petka import config
from petka.web import admin, relace
from petka.web.app import app

EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "priklady" / "pardubice-mo5.yaml"


TOKEN = "tajne-heslo-pro-testy"


@pytest.fixture
def cfg_file(tmp_path, monkeypatch):
    p = tmp_path / "portal.yaml"
    p.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(config, "path", lambda: p)
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(relace, "pokusy", relace.Pokusy())
    # the editor's tests need no database: sessions in memory (the real ones: tests/test_admin_relace.py)
    kept = {}
    monkeypatch.setattr(relace, "zaloz", lambda t, jmeno=None: kept.setdefault(f"c{len(kept)}", {"jmeno": jmeno}) and f"c{len(kept) - 1}")
    monkeypatch.setattr(relace, "najdi", lambda t, c: kept.get(c))
    monkeypatch.setattr(relace, "zrus", lambda t, c: kept.pop(c, None))
    return p


def client(signed: bool = True) -> TestClient:
    c = TestClient(app, base_url="http://testserver")
    if signed:
        r = c.post("/admin/prihlaseni", data={"heslo": TOKEN}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/admin"
    return c


def test_off_without_a_token(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    c = TestClient(app)
    assert c.get("/admin").status_code == 404 and c.get("/admin/prihlaseni").status_code == 404
    assert c.post("/admin/api/kontrola", json={"text": ""}).status_code == 404
    assert c.get("/admin/deska").status_code == 404


def test_a_short_token_is_refused_and_the_log_says_so(monkeypatch, caplog):
    monkeypatch.setenv("ADMIN_TOKEN", "patnact-znaku-x")
    assert TestClient(app).get("/admin/prihlaseni").status_code == 404
    admin.zkontroluj()
    assert "méně než 16 znaků" in caplog.text and "patnact-znaku-x" not in caplog.text


def test_sign_in(cfg_file):
    c = client(signed=False)
    assert c.get("/admin", follow_redirects=False).headers["location"] == "/admin/prihlaseni"
    r = c.post("/admin/prihlaseni", data={"heslo": "spatne", "jmeno": "Jana <b>"}, follow_redirects=False)
    assert r.status_code == 401 and "Token nesouhlasí" in r.text and "Jana &lt;b&gt;" in r.text
    assert c.post("/admin/api/kontrola", json={"text": ""}).status_code == 401
    r = c.post("/admin/prihlaseni", data={"heslo": TOKEN}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    c = client()
    cookie = next(h for h in c.cookies.jar)
    assert cookie.path == "/admin" and TOKEN not in cookie.value       # the token itself never goes out
    page = c.get("/admin/konfigurace")
    assert page.status_code == 200 and "Otevřená Pětka" in page.text and "deska-magistrat" in page.text
    assert page.headers["cache-control"] == "no-store"


def test_sign_in_leads_back_only_within_the_administration(cfg_file):
    c = client(signed=False)
    r = c.get("/admin/deska/mo5-1", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/prihlaseni?kam=/admin/deska/mo5-1"
    assert 'value="/admin/deska/mo5-1"' in c.get(r.headers["location"]).text
    for kam, cil in (("/admin/deska/mo5-1", "/admin/deska/mo5-1"), ("//evil.example", "/admin"),
                     ("/admin/../x", "/admin"), ("https://evil.example/admin", "/admin"), ("", "/admin")):
        r = client(signed=False).post("/admin/prihlaseni", data={"heslo": TOKEN, "kam": kam}, follow_redirects=False)
        assert r.headers["location"] == cil, kam


def test_wrong_attempts_are_limited(cfg_file):
    c = client(signed=False)
    for _ in range(5):
        assert c.post("/admin/prihlaseni", data={"heslo": "x"}).status_code == 401
    t = time.monotonic()
    r = c.post("/admin/prihlaseni", data={"heslo": TOKEN})                  # even the right one, or the limit is no limit
    assert r.status_code == 429 and 0 < int(r.headers["retry-after"]) <= 900 and "15 min" in r.text
    assert time.monotonic() - t < 0.5                                       # refused at once: no thread waits


def test_check_as_you_type(cfg_file):
    c = client()
    assert c.post("/admin/api/kontrola", json={"text": cfg_file.read_text(encoding="utf-8")}).json() | {"hodnoty": 0} == {"chyby": [], "varovani": [], "hodnoty": 0}
    bad = c.post("/admin/api/kontrola", json={"text": "portal: {nazev: X}\n"}).json()["chyby"]
    assert {"kde": "portal.zkratka", "chyba": "chybí povinná hodnota", "radek": 1} in bad
    # what only the portal's start would refuse is refused here too (it would not start)
    odd = cfg_file.read_text(encoding="utf-8").replace("\nsekce:\n", "\nsekce:\n  preklep: {zapnuto: false}\n", 1)
    if "\nsekce:\n" not in odd:
        odd += "\nsekce:\n  preklep: {zapnuto: false}\n"
    bad = c.post("/admin/api/kontrola", json={"text": odd}).json()["chyby"]
    assert [b["kde"] for b in bad] == ["sekce.preklep"]
    assert c.post("/admin/api/ulozit", json={"text": odd}).status_code == 422


def test_save_keeps_the_previous_file(cfg_file):
    c = client()
    old = cfg_file.read_text(encoding="utf-8")
    r = c.post("/admin/api/ulozit", json={"text": "portal: ["})
    assert r.status_code == 422 and cfg_file.read_text(encoding="utf-8") == old       # invalid: not written
    new = old.replace("zkratka: Pětka", "zkratka: Petka")
    r = c.post("/admin/api/ulozit", json={"text": new, "otisk": config.otisk()})
    assert r.json()["ulozeno"] and cfg_file.read_text(encoding="utf-8") == new and r.json()["otisk"] == config.otisk()
    [kept] = list((cfg_file.parent / "historie").glob("*.yaml"))
    assert r.json()["verze"]["name"] == kept.name
    assert kept.read_text(encoding="utf-8") == old
    v = c.get(f"/admin/api/verze/{kept.name}").json()
    assert v["text"] == old
    assert c.get("/admin/api/verze/..%2Fportal.yaml").status_code == 404           # only history files


def test_other_sites_are_refused(cfg_file):
    c = client()
    r = c.post("/admin/api/ulozit", json={"text": cfg_file.read_text(encoding="utf-8")},
               headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_try_a_source_of_the_editor(cfg_file, monkeypatch):
    from petka.zdroje import jobs
    seen = []

    def fake_try(z, client=None, limit=20):
        seen.append(z.id)
        return {"zdroj": z.id, "pocet": 0, "zaznamy": [], "chyba": None}
    monkeypatch.setattr(jobs, "zkusit", fake_try)
    c = client()
    text = cfg_file.read_text(encoding="utf-8").replace("id: deska-magistrat", "id: nova-deska")   # unsaved
    assert c.post("/admin/api/vyzkouset", json={"text": text, "zdroj": "nova-deska"}).json()["zdroj"] == "nova-deska"
    assert seen == ["nova-deska"]
    assert c.post("/admin/api/vyzkouset", json={"text": text, "zdroj": "nic"}).status_code == 404


def test_a_change_of_somebody_else_is_not_overwritten(cfg_file):
    c = client()
    old = cfg_file.read_text(encoding="utf-8")
    opened = config.otisk()
    assert f'data-otisk="{opened}"' in c.get("/admin/konfigurace").text
    theirs, mine = old.replace("zkratka: Pětka", "zkratka: Jejich"), old.replace("zkratka: Pětka", "zkratka: Moje")
    cfg_file.write_text(theirs, encoding="utf-8")
    for stale in (opened, None):                            # None: a client that doesn't say what it has read
        r = c.post("/admin/api/ulozit", json={"text": mine, "otisk": stale})
        assert r.status_code == 409 and cfg_file.read_text(encoding="utf-8") == theirs
    j = r.json()
    assert j["text"] == theirs and "-  zkratka: Jejich" in j["rozdil"] and "+  zkratka: Moje" in j["rozdil"]
    r = c.post("/admin/api/ulozit", json={"text": mine, "otisk": j["otisk"]})        # overwriting what was shown
    assert r.json()["ulozeno"] and cfg_file.read_text(encoding="utf-8") == mine
    [kept] = list((cfg_file.parent / "historie").glob("*.yaml"))
    assert kept.read_text(encoding="utf-8") == theirs


def test_the_page_says_that_an_older_configuration_runs(cfg_file, monkeypatch):
    c = client()
    monkeypatch.setattr(config, "otisk_behu", config.otisk)
    assert 'id="pouzit-box" class="adm-box"' in (page := c.get("/admin/konfigurace").text) and "hidden>" in page.split("pouzit-box")[1][:200]
    monkeypatch.setattr(config, "otisk_behu", lambda: "jina")
    page = c.get("/admin/konfigurace").text
    assert "hidden>" not in page.split("pouzit-box")[1][:200] and "docker compose restart web" in page
    assert c.get("/admin/api/stav").json() == {"bezi": "jina", "soubor": config.otisk()}
    assert c.post("/admin/api/pouzit").status_code == 409           # not under `petka serve`: nobody would start it again


def test_apply_restarts_only_with_a_file_the_web_starts_with(cfg_file, monkeypatch):
    from petka import prevzeti
    c, asked = client(), []
    monkeypatch.setattr(prevzeti, "server", object())
    monkeypatch.setattr(prevzeti, "pozadat", lambda: asked.append(1))
    monkeypatch.setenv("PETKA_CONFIG", str(cfg_file))
    good = cfg_file.read_text(encoding="utf-8")
    cfg_file.write_text(good + "\nnesmysl: 1\n", encoding="utf-8")
    r = c.post("/admin/api/pouzit")
    assert r.status_code == 422 and "nesmysl" in r.json()["detail"] and not asked
    cfg_file.write_text(good, encoding="utf-8")
    r = c.post("/admin/api/pouzit")
    assert r.json() == {"otisk": config.otisk()} and asked == [1]
    assert c.post("/admin/api/pouzit", headers={"origin": "https://evil.example"}).status_code == 403


def test_a_variable_the_server_does_not_have_is_a_warning(cfg_file, monkeypatch):
    monkeypatch.delenv("KLIC_ZDROJE", raising=False)
    text = cfg_file.read_text(encoding="utf-8").replace("url: https://otevrenapetka.cz", 'url: "https://${KLIC_ZDROJE}x.cz"')
    r = client().post("/admin/api/kontrola", json={"text": text}).json()
    assert r["chyby"] == [] and [v["kde"] for v in r["varovani"]] == ["portal.url"] and "KLIC_ZDROJE" in r["varovani"][0]["chyba"]
