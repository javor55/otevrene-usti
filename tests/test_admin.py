"""Administration (petka.web.admin): off without ADMIN_TOKEN, sign-in, checking as you type,
saving only a valid file with the previous one kept, restoring a version, other sites refused."""

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from petka import config
from petka.web.app import app

EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "priklady" / "pardubice-mo5.yaml"


@pytest.fixture
def cfg_file(tmp_path, monkeypatch):
    p = tmp_path / "portal.yaml"
    p.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(config, "path", lambda: p)
    monkeypatch.setenv("ADMIN_TOKEN", "tajne-heslo")
    return p


def client(signed: bool = True) -> TestClient:
    c = TestClient(app, base_url="http://testserver")
    if signed:
        r = c.post("/admin/prihlaseni", data={"heslo": "tajne-heslo"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/admin"
    return c


def test_off_without_a_token(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    c = TestClient(app)
    assert c.get("/admin").status_code == 404 and c.get("/admin/prihlaseni").status_code == 404
    assert c.post("/admin/api/kontrola", json={"text": ""}).status_code == 404


def test_sign_in(cfg_file):
    c = client(signed=False)
    assert c.get("/admin", follow_redirects=False).headers["location"] == "/admin/prihlaseni"
    r = c.post("/admin/prihlaseni", data={"heslo": "spatne"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/prihlaseni?chyba=1"
    assert c.post("/admin/api/kontrola", json={"text": ""}).status_code == 401
    c = client()
    cookie = next(h for h in c.cookies.jar)
    assert cookie.path == "/admin" and cookie.value != "tajne-heslo"       # the token itself never goes out
    page = c.get("/admin")
    assert page.status_code == 200 and "Otevřená Pětka" in page.text and "deska-magistrat" in page.text
    assert page.headers["cache-control"] == "no-store"


def test_check_as_you_type(cfg_file):
    c = client()
    assert c.post("/admin/api/kontrola", json={"text": cfg_file.read_text(encoding="utf-8")}).json() == {"chyby": []}
    bad = c.post("/admin/api/kontrola", json={"text": "portal: {nazev: X}\n"}).json()["chyby"]
    assert {"kde": "portal.zkratka", "chyba": "Field required"} in bad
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
    r = c.post("/admin/api/ulozit", json={"text": new})
    assert r.json()["ulozeno"] and cfg_file.read_text(encoding="utf-8") == new
    [kept] = list((cfg_file.parent / "historie").iterdir())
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
