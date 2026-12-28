"""What keeps the pages fast (docs/ZLEPSENI.md, 38): nobody waits for the list of streets, schedules
are worked out at once, the web prepares its pages after a start."""

import datetime as dt
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from petka import db
from petka.beh import cron
from petka.ulice import streets as st
from petka.web import zahrati


@pytest.fixture
def cisto(monkeypatch):
    monkeypatch.setattr(st, "_cache", {})
    monkeypatch.setattr(st, "_prvni", threading.Lock())
    monkeypatch.setattr(st, "_obnova", threading.Lock())


def nacitac(monkeypatch, vysledky, pauza=0.0):
    volani = []

    def nacti(obvod):
        volani.append(obvod)
        time.sleep(pauza)
        v = vysledky[min(len(volani), len(vysledky)) - 1]
        if isinstance(v, Exception):
            raise v
        st._cache[obvod] = (time.monotonic(), v)
        return v
    monkeypatch.setattr(st, "_nacti", nacti)
    return volani


def pockej(podminka):
    for _ in range(200):
        if podminka():
            return
        time.sleep(0.01)
    raise AssertionError("nestalo se")


def test_visitors_at_once_read_the_streets_once(cisto, monkeypatch):
    volani = nacitac(monkeypatch, [{"a": 1}], pauza=0.05)
    out = []
    ts = [threading.Thread(target=lambda: out.append(st.streets("x"))) for _ in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert out == [{"a": 1}] * 6 and len(volani) == 1


def test_an_old_list_is_served_while_a_new_one_is_read(cisto, monkeypatch):
    volani = nacitac(monkeypatch, [{"nove": 1}], pauza=0.1)
    st._cache["x"] = (time.monotonic() - st.TTL - 1, {"stare": 1})
    t = time.monotonic()
    assert st.streets("x") == st.streets("x") == {"stare": 1} and time.monotonic() - t < 0.08
    pockej(lambda: st.streets("x") == {"nove": 1})
    assert len(volani) == 1


def test_a_database_that_is_away_leaves_the_old_list(cisto, monkeypatch):
    volani = nacitac(monkeypatch, [OSError("pryč"), {"nove": 1}])
    st._cache["x"] = (time.monotonic() - st.TTL - 1, {"stare": 1})
    assert st.streets("x") == {"stare": 1}
    pockej(lambda: volani and not st._obnova.locked())
    assert st.streets("x") == {"stare": 1}                  # and tries again
    pockej(lambda: st.streets("x") == {"nove": 1})


def test_an_empty_list_is_not_kept_for_an_hour(cisto, monkeypatch):
    nacitac(monkeypatch, [{"a": 1}])
    st._cache["x"] = (time.monotonic() - st.TTL_PRAZDNE - 1, {})
    assert st.streets("x") == {"a": 1}


@pytest.mark.parametrize("rozvrh", ["*/20 * * * *", "23 7,11,14,18 * * *", "47 3 2 * *", "0 0 29 2 *", "5,50 1,13 */9 * *",
                                    "0 0 13 * 5", "30 5 * * 0", "7 7-21 * 3,12 1-5", "0,30 0 1 1 *"])
def test_the_longest_gap_is_the_same_as_run_by_run(rozvrh):
    c = cron.parse(rozvrh)
    t = c.next(dt.datetime(2026, 1, 1))
    konec, nejdelsi = t + dt.timedelta(days=366), dt.timedelta(0)
    while t < konec:
        n = c.next(t)
        nejdelsi, t = max(nejdelsi, n - t), n
    assert c.max_gap() == nejdelsi


def test_the_pages_are_opened_after_the_start(monkeypatch):
    videno, cekane = [], [u.split("?")[0] for u in zahrati.stranky()]

    def odpoved(r):
        videno.append(r.url.path)
        if r.url.path == "/novinky":
            raise httpx.ConnectError("nejde")
        return httpx.Response(200)
    skutecny = httpx.Client
    monkeypatch.setattr(zahrati.httpx, "Client", lambda **kw: skutecny(transport=httpx.MockTransport(odpoved), base_url=kw["base_url"]))
    zahrati.zahrej(SimpleNamespace(started=True, should_exit=False), "http://127.0.0.1:1")
    assert videno == cekane and videno[0] == "/"       # one that fails doesn't stop the rest
    videno.clear()
    zahrati.zahrej(SimpleNamespace(started=False, should_exit=True), "http://127.0.0.1:1")       # it never started
    assert videno == []


def test_nothing_is_imported_before_the_web_runs(monkeypatch):
    """Two threads importing the app at once can end in _DeadlockError: the web doesn't start."""
    import builtins
    importy, skutecny = [], builtins.__import__
    server = SimpleNamespace(started=False, should_exit=False)

    def spi(_):
        assert importy == []
        server.should_exit = True
    monkeypatch.setattr(zahrati.time, "sleep", spi)
    monkeypatch.setattr(builtins, "__import__", lambda name, *a, **kw: (importy.append(name), skutecny(name, *a, **kw))[1])
    zahrati.zahrej(server, "http://127.0.0.1:1")
    assert importy == []


def test_a_search_in_cards_uses_the_words_kept_ready():
    try:
        with db.pool().connection(timeout=2) as c:
            row = c.execute("SELECT is_generated FROM information_schema.columns WHERE table_name = 'notice_digests' AND column_name = 'hledani'").fetchone()
    except Exception as e:
        if "no database" in str(e):
            pytest.skip("no local database")
        raise
    assert row["is_generated"] == "ALWAYS"
