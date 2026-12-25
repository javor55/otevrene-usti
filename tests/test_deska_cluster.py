"""The cards of the úřední deska on a running portal: the volume is the source of truth, a run reports to
petka.beh, waiting cards are let out or dropped on the preview page."""

import types

from petka import beh
from petka.uredni_deska import cards, cli, digest


def card(nid, **kw):
    return {"notice_id": nid, "members": [], "status": "published", "cluster": "ostatni", "headline": "H",
            "source": {"title": "T", "url": "u", "board": "mo5", "mo5": True}, **kw}


def test_seed_fills_only_an_empty_volume(tmp_path):
    image, volume = cards.CardStore(tmp_path / "image"), cards.CardStore(tmp_path / "volume")
    image.write(card("mo5-1", headline="z gitu"))
    volume.seed(image.root)
    assert volume.read("mo5-1", published=True)["headline"] == "z gitu"     # fresh install
    volume.write(card("mo5-1", headline="v clusteru", members=["mmp-2"]))
    image.write(card("mo5-9"))
    volume.seed(image.root)
    assert volume.read("mo5-1", published=True)["headline"] == "v clusteru"  # never overwritten
    assert volume.read("mo5-9", published=True) is None


def test_auto_tells_the_run_what_came_out_and_what_waits(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")       # the model itself is faked below
    monkeypatch.setattr(digest, "auto", lambda ids=None, done=None, nejvyse=None: [
        {"id": "mo5-1", "headline": "Uzavírka Teplého", "state": "vydano"},
        {"id": "mo5-2", "headline": "Kácení", "state": "ceka", "why": ["úplnost 3"]},
        {"id": "mo5-3", "state": "chyba", "error": "timeout"}])
    seen = {}
    beh.run("deska-karty", execute=lambda argv: cli.auto(types.SimpleNamespace(ids=[])),
            record=lambda b, ok, code: seen.update(b=b, ok=ok), notify=lambda u, b, ok: seen.update(sent=True))
    b = seen["b"]
    assert beh.souhrn(b, seen["ok"]).startswith("vydáno 1, čeká 1, chyba 1")
    assert b.polozky[0]["url"].endswith("/admin/deska/mo5-2")
    assert b.chyby == ["mo5-3: timeout"] and seen["sent"]


def test_nothing_new_still_notifies_for_this_task(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(digest, "auto", lambda ids=None, done=None, nejvyse=None: [])
    seen = {}
    beh.run("deska-karty", execute=lambda argv: cli.auto(types.SimpleNamespace(ids=[])),
            record=lambda b, ok, code: seen.update(b=b), notify=lambda u, b, ok: seen.update(sent=True))
    assert beh.souhrn(seen["b"], True).startswith("Nic nového.") and seen["sent"]


def test_writer_is_sonnet_through_the_api(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "api")
    monkeypatch.delenv("LLM_DESKA_MODEL", raising=False)
    assert digest.writer_llm().model == "claude-sonnet-5-5"


def test_preview_buttons_publish_and_go_on(monkeypatch):
    from contextlib import contextmanager

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from petka import db
    from petka.uredni_deska import queries, web
    done = []
    monkeypatch.setattr(queries, "drafts", lambda: [{"id": "mo5-1"}, {"id": "mo5-2"}])
    monkeypatch.setattr(web.digests, "publish", lambda ids, reviewed_by, approved_by: done.append(("vydat", ids, reviewed_by, approved_by)) or ids)
    monkeypatch.setattr(web.digests, "reject", lambda ids, note=None: done.append(("zahodit", ids)) or ids)
    monkeypatch.setattr(web.digests, "load", lambda conn: done.append("load"))

    class Conn:
        @contextmanager
        def transaction(self):
            yield

    class Pool:
        @contextmanager
        def connection(self):
            yield Conn()
    monkeypatch.setattr(db, "pool", lambda: Pool())
    app = FastAPI()
    app.include_router(web.pages)
    c = TestClient(app, base_url="https://petka.test")
    url = "/radnice/uredni-deska/navrhy/mo5-1/vydat"
    assert c.post(url).status_code == 404                                  # no reviewer: no page
    user = {"x-auth-user": "filip", "origin": "https://petka.test"}
    monkeypatch.delenv("REVIEW_PROXY_SECRET", raising=False)
    assert c.post(url, headers=user).status_code == 404                    # anybody can send the name
    assert c.post(url, headers=user | {"x-review-secret": ""}).status_code == 404
    monkeypatch.setenv("REVIEW_PROXY_SECRET", "tajemství-proxy")
    assert c.post(url, headers=user).status_code == 404
    assert c.post(url, headers=user | {"x-review-secret": "jiné".encode()}).status_code == 404
    auth = {"x-auth-user": "filip", "x-review-secret": "tajemství-proxy".encode()}
    assert c.post(url, headers=auth | {"x-auth-user": " "}).status_code == 404   # the proxy says who
    assert done == []
    assert c.post(url, headers=auth | {"origin": "https://evil.test"}).status_code == 403
    r = c.post(url, headers=auth | {"origin": "https://petka.test"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/navrhy/mo5-2")
    assert done == [("vydat", ["mo5-1"], "clovek", "filip"), "load"]


def test_reviewers_pages_need_the_secret_of_the_proxy(monkeypatch):
    """X-Auth-User alone opened the drafts to anybody (AUDIT_TICKETS.md, ID-001)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from petka.uredni_deska import web
    monkeypatch.setattr(web.queries, "drafts", lambda: [])
    monkeypatch.setattr(web.queries, "issued", lambda q: [])
    monkeypatch.setattr(web.queries, "draft", lambda nid: None)
    app = FastAPI()
    app.include_router(web.pages)
    c = TestClient(app)
    pages = [f"/radnice/uredni-deska/navrhy{p}" for p in ("", "/mo5-1", "/obrazky/mo5-1/a.png")]
    user = {"x-auth-user": "kdokoli"}
    monkeypatch.delenv("REVIEW_PROXY_SECRET", raising=False)
    for p in pages:
        assert c.get(p, headers=user | {"x-review-secret": "x"}).status_code == 404, p
    monkeypatch.setenv("REVIEW_PROXY_SECRET", "s3cret")
    for h in ({}, user, user | {"x-review-secret": "s3cre"}, {"x-review-secret": "s3cret"}):
        assert c.get(pages[0], headers=h).status_code == 404, h
    r = c.get(pages[0], headers=user | {"x-review-secret": "s3cret"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"


def test_caddy_drops_the_reviewers_headers_of_a_visitor():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "deploy" / "compose" / "Caddyfile").read_text(encoding="utf-8")
    live = [x.strip() for x in text.splitlines() if not x.strip().startswith("#")]
    assert "header_up -X-Auth-User" in live and "header_up -X-Review-Secret" in live


def test_cards_of_the_image_only_when_the_configuration_names_them(tmp_path, monkeypatch):
    """Another town's fresh volume gets no card of Pardubice (`sekce.uredni-deska.karty` unset)."""
    from petka.uredni_deska import cards
    assert cards.SEED is not None and cards.SEED.name == "uredni_deska"   # the example names them
    store = cards.CardStore(tmp_path / "vol")
    store.seed(None)
    assert not (tmp_path / "vol" / "digests").exists()


def test_without_a_model_the_task_skips_instead_of_failing(monkeypatch, capsys):
    """A new town without ANTHROPIC_API_KEY: deska-karty reports a skip, not a failure."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.setattr(digest, "auto", lambda ids=None, done=None, nejvyse=None: (_ for _ in ()).throw(AssertionError("no model, no run")))
    assert cli.auto(types.SimpleNamespace(ids=[])) == 0
    assert "skipped" in capsys.readouterr().out
