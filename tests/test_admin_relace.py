"""Sessions of the administration in the database, the limit on attempts, whose address counts, and
the redakce of cards at /admin/deska from the sign-in to the public page."""

import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from petka import cli, db
from petka.uredni_deska import cards
from petka.web import relace
from petka.web.app import app

TOKEN = "tajne-heslo-pro-testy"


@pytest.fixture
def conn():
    try:
        with db.pool().connection(timeout=2) as c:
            c.execute("DELETE FROM admin_relace")
            yield c
    except Exception as e:
        if "no database" in str(e):
            pytest.skip("no local database")
        raise


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(relace, "pokusy", relace.Pokusy())


def signed(**data) -> TestClient:
    c = TestClient(app, base_url="http://testserver")
    r = c.post("/admin/prihlaseni", data={"heslo": TOKEN, **data}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


def with_cookie(value: str) -> TestClient:
    return TestClient(app, base_url="http://testserver", cookies={"petka_admin": value})


# --- sessions ------------------------------------------------------------------------------

def test_each_sign_in_is_its_own_session_and_signing_out_ends_it(conn, token):
    conn.commit()
    a, b = signed(), signed()
    ca, cb = a.cookies["petka_admin"], b.cookies["petka_admin"]
    assert ca != cb and len(ca) >= 40
    kept = [r["otisk"] for r in conn.execute("SELECT otisk FROM admin_relace")]
    conn.commit()
    assert len(kept) == 2 and ca not in kept                      # the database can't sign anybody in
    assert with_cookie(ca).get("/admin", follow_redirects=False).status_code == 200
    a.post("/admin/odhlaseni")
    assert with_cookie(ca).get("/admin", follow_redirects=False).status_code == 303      # a kept copy is dead
    assert with_cookie(cb).get("/admin", follow_redirects=False).status_code == 200


def test_a_session_ends_after_twelve_hours_and_with_the_token(conn, token, monkeypatch):
    conn.commit()
    c = signed().cookies["petka_admin"]
    [r] = conn.execute("SELECT vyprsi - vytvoreno AS trva FROM admin_relace").fetchall()
    assert r["trva"] == dt.timedelta(hours=12)
    conn.commit()
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN + "-novy")
    assert with_cookie(c).get("/admin", follow_redirects=False).status_code == 303
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    assert with_cookie(c).get("/admin", follow_redirects=False).status_code == 200
    conn.execute("UPDATE admin_relace SET vyprsi = now() - interval '1 second'")
    conn.commit()
    assert with_cookie(c).get("/admin", follow_redirects=False).status_code == 303
    signed()                                                      # and the next sign-in tidies up
    assert conn.execute("SELECT count(*) AS n FROM admin_relace").fetchone()["n"] == 1


def test_without_the_database_the_page_says_so(token, monkeypatch):
    import psycopg

    def down():
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(db, "pool", down)
    c = TestClient(app, base_url="http://testserver")
    r = c.post("/admin/prihlaseni", data={"heslo": TOKEN})
    assert r.status_code == 503 and "Databáze neodpovídá" in r.text
    assert with_cookie("x").get("/admin").status_code == 503


# --- the limit -------------------------------------------------------------------------------

def test_the_limit_per_address_and_in_total():
    now = [0.0]
    p = relace.Pokusy(na_adresu=2, celkem=5, okno=100, cas=lambda: now[0])
    assert p.zkus("1.1.1.1") == 0
    now[0] = 10
    assert p.zkus("1.1.1.1") == 0
    assert p.zkus("1.1.1.1") == 90                                # until the oldest attempt is forgotten
    assert p.zkus("::ffff:1.1.1.1") == 90                         # the same address written otherwise
    assert p.zkus("2001:db8::1") == 0 and p.zkus("2001:db8::2") == 0
    assert p.zkus("2001:db8::3") == 100                           # one connection has the whole /64
    p.uspech("2001:db8::9")
    assert p.zkus("2001:db8::3") == 0                             # the right token clears the address
    assert p.zkus("3.3.3.3") == 0 and p.zkus("4.4.4.4") == 0 and p.zkus("5.5.5.5") == 90      # the total
    now[0] = 101
    assert p.zkus("5.5.5.5") == 0


def test_parallel_attempts_dont_slip_through():
    from concurrent.futures import ThreadPoolExecutor
    p = relace.Pokusy()
    with ThreadPoolExecutor(16) as ex:
        assert sorted(ex.map(lambda _: p.zkus("1.1.1.1") == 0, range(200))).count(True) == 5


def test_only_a_trusted_proxy_says_whose_address_it_is(token, monkeypatch):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    def attempts(client_addr: str) -> list[int]:
        monkeypatch.setattr(relace, "pokusy", relace.Pokusy())
        c = TestClient(ProxyHeadersMiddleware(app, trusted_hosts=cli.trusted_proxies()),
                       base_url="http://testserver", client=(client_addr, 1234))
        return [c.post("/admin/prihlaseni", data={"heslo": "x"}, headers={"x-forwarded-for": f"9.9.9.{i}"}).status_code
                for i in range(6)]
    monkeypatch.setenv("TRUSTED_PROXIES", "172.16.0.0/12")
    assert attempts("203.0.113.7") == [401] * 5 + [429]           # made-up addresses don't help a visitor
    assert attempts("172.18.0.5") == [401] * 6                    # Caddy's word counts: six visitors


def test_trusted_proxies(monkeypatch):
    for value, want in (("", "127.0.0.1"), (" 10.0.0.0/8 , 172.18.0.1 ", "10.0.0.0/8,172.18.0.1"), ("*", "*")):
        monkeypatch.setenv("TRUSTED_PROXIES", value)
        assert cli.trusted_proxies() == want
    for bad in ("caddy", "172.16.1.0/12"):
        monkeypatch.setenv("TRUSTED_PROXIES", bad)
        with pytest.raises(SystemExit, match="TRUSTED_PROXIES"):
            cli.trusted_proxies()


# --- cards at /admin/deska ---------------------------------------------------------------------

IDS = ["mmp-3f9c0a1b2c3d", "mmp-77"]


@pytest.fixture
def waiting(conn, token, tmp_path, monkeypatch):
    store = cards.CardStore(tmp_path)
    monkeypatch.setattr(cards.CardStore, "__init__", lambda self, root=tmp_path, work=tmp_path / "w": (
        setattr(self, "root", root), setattr(self, "work", work),
        setattr(self, "drafts", root / "drafts"), setattr(self, "digests", root / "digests"))[0])
    conn.execute("INSERT INTO notice_boards (id, name, url, page) VALUES ('mmp', 'Magistrát', '', '') ON CONFLICT DO NOTHING")
    for i, nid in enumerate(IDS):
        conn.execute("""INSERT INTO notices (id, board, url, title, published, kind, vlastni)
                        VALUES (%s, 'mmp', %s, %s, %s, 'jine', true)""",
                     (nid, f"https://x.cz/{nid}", f"Úřední název {i}", dt.date(2026, 12, 20 - i)))
        folder = store.write({
            "notice_id": nid, "status": "draft", "cluster": "ostatni", "headline": f"Lidský název {i}", "summary": "Shrnutí.",
            "members": [], "facts": [], "period": {}, "visual_plan": "nic", "action": None, "where": None, "affects": None,
            "visual": {"drawing": {"file": "vykres.png", "caption": "Výkres"}}, "source": {},
            "quality": {"level": "ceka", "issues": ["Úplnost 1."], "scores": {}}})
        (folder / "vykres.png").write_bytes(b"png")
    with conn.transaction():
        store.load(conn)
    conn.commit()
    yield store
    conn.execute("DELETE FROM notices WHERE id = ANY(%s)", (IDS,))
    conn.commit()


def test_the_administrator_publishes_and_discards_cards(waiting, conn):
    a, b = IDS
    public = TestClient(app, base_url="http://testserver")
    for p in ("", f"/{a}", f"/obrazky/{a}/vykres.png"):           # nobody else sees a draft or its image
        r = public.get("/admin/deska" + p, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/admin/prihlaseni?kam=/admin/deska"), p
    r = public.post(f"/admin/deska/{a}/vydat", headers={"origin": "http://testserver"}, follow_redirects=False)
    assert r.headers["location"] == f"/admin/prihlaseni?kam=/admin/deska/{a}"
    assert "Lidský název" not in public.get(f"/radnice/uredni-deska/{a}").text

    c = signed(jmeno="Jana Nováková")
    assert "2 karty čekají na vydání" in c.get("/admin").text
    page = c.get("/admin/deska")
    assert "Lidský název 0" in page.text and f'href="/admin/deska/{a}"' in page.text and "/navrhy" not in page.text
    page = c.get(f"/admin/deska/{a}")
    assert page.headers["x-robots-tag"].startswith("noindex") and "/navrhy" not in page.text
    assert f'action="/admin/deska/{a}/vydat"' in page.text and f'src="/admin/deska/obrazky/{a}/vykres.png"' in page.text
    assert c.get(f"/admin/deska/obrazky/{a}/vykres.png").content == b"png"

    ours = {"origin": "http://testserver"}
    assert c.post(f"/admin/deska/{a}/vydat", headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post(f"/admin/deska/{a}/vydat").status_code == 403   # no word of where it came from
    r = c.post(f"/admin/deska/{a}/vydat", headers=ours, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/admin/deska/{b}"
    page = public.get(f"/radnice/uredni-deska/{a}").text          # out at once, without a restart
    assert "Lidský název 0" in page and "Jana" not in page
    assert public.get(f"/radnice/uredni-deska/obrazky/{a}/vykres.png").content == b"png"
    assert "Jana" not in json.dumps(public.get(f"/api/v1/uredni-deska/{a}").json(), ensure_ascii=False)
    assert waiting.read(a, published=True)["approved_by"] == "Jana Nováková"

    r = c.post(f"/admin/deska/{b}/zahodit", headers=ours, follow_redirects=False)
    assert r.headers["location"] == "/admin/deska"
    assert waiting.read(b)["status"] == "rejected" and "Jana" in waiting.read(b)["review_note"]
    assert "Lidský název" not in public.get(f"/radnice/uredni-deska/{b}").text
    assert "na vydání" not in c.get("/admin").text
    # the link of an older notification, and a second click
    r = c.get(f"/admin/deska/{a}")
    assert r.status_code == 200 and "už nečeká" in r.text
    assert "už nečeká" in c.post(f"/admin/deska/{a}/zahodit", headers=ours).text
    assert waiting.read(a, published=True)["status"] == "published"
