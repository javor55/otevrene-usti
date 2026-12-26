"""`petka bootstrap` runs before the web starts, so it mustn't wait for anybody else's server."""

import httpx
import pytest

from petka import db
from petka.beh import pozadavky
from petka.uredni_deska.cli import bootstrap


@pytest.fixture
def conn():
    try:
        with db.pool().connection(timeout=2) as c:
            yield c
    except Exception as e:
        if "no database" in str(e):
            pytest.skip("no local database")
        raise


@pytest.mark.parametrize("prazdna", [True, False])
def test_the_start_downloads_nothing(conn, monkeypatch, tmp_path, prazdna):
    volano, zadosti = [], []

    def sit(self, request, **kw):
        volano.append(str(request.url))
        raise httpx.ConnectError("network in bootstrap")
    monkeypatch.setattr(httpx.Client, "send", sit)
    monkeypatch.setattr(pozadavky, "pridat", lambda *a: zadosti.append(a))
    conn.execute("DELETE FROM notices WHERE id = 'boot-1'")
    byly = conn.execute("SELECT count(*) AS n FROM notices").fetchone()["n"]
    if prazdna and byly:
        pytest.skip("the database has notices of other tests")
    if not prazdna:
        conn.execute("INSERT INTO notice_boards (id, name, url, page) VALUES ('mo5', 'MO V', '', '') ON CONFLICT DO NOTHING")
        conn.execute("""INSERT INTO notices (id, board, url, title, published, kind, vlastni)
                        VALUES ('boot-1', 'mo5', 'https://ex.cz', 'x', '2026-12-20', 'jine', true)""")
    conn.commit()
    try:
        bootstrap()
    finally:
        conn.execute("DELETE FROM notices WHERE id = 'boot-1'")
        conn.commit()
    assert volano == []
    assert zadosti == ([("deska", "první spuštění")] if prazdna else [])      # a new portal asks the scheduler
