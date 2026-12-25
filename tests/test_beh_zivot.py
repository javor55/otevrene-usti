"""What a running task tells the administration (petka.beh.zivot): log, progress, stopping, and a
run that continues by itself once the language model's service is back."""

import datetime as dt
import logging
import subprocess
import sys
import textwrap
import time

import psycopg
import pytest

from petka import beh, db, llm
from petka.beh import cron, pozadavky, scheduler, zivot

UTC = dt.UTC
log = logging.getLogger("petka.zkouska")


@pytest.fixture
def databaze():
    try:
        with db.pool().connection(timeout=5) as conn:
            conn.execute("DELETE FROM beh_pozadavky")
            conn.execute("DELETE FROM beh WHERE uloha IN ('deska-karty', 'update')")
    except psycopg.OperationalError:
        pytest.skip("no local database")


def _run(name, execute, navazat=None, **kw):
    seen = {"navazat": [], "notified": 0}
    code = beh.run(name, execute=execute, record=lambda b, ok, code: seen.update(b=b, ok=ok, souhrn=beh.souhrn(b, ok)),
                   notify=lambda *a: seen.update(notified=seen["notified"] + 1),
                   navazat=lambda *a: seen["navazat"].append(a), **kw)
    return code, seen


def test_a_run_leaves_its_log_without_secrets(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "velmi-tajny-klic")
    logging.getLogger().setLevel(logging.INFO)
    videno = {}

    def prace(argv):
        log.info("volám službu s velmi-tajny-klic")
        beh.current().postup(2, 5, "druhá")
        print('{"hotovo": 1}')
        time.sleep(0.05)
        videno["bezi"] = zivot.bezi("doprava")
        raise RuntimeError("spadlo to na velmi-tajny-klic")
    zivot_tep, zivot.TEP = zivot.TEP, 0.01
    try:
        _run("doprava", prace)
    finally:
        zivot.TEP = zivot_tep
    (zaznam,) = zivot.logy("doprava")
    text = zivot.text("doprava", zaznam["nazev"])
    assert "volám službu s •••" in text and '{"hotovo": 1}' in text and "Traceback" in text and "velmi-tajny" not in text
    assert videno["bezi"]["postup"] == {"i": 2, "z": 5, "co": "druhá"} and zivot.bezi("doprava") is None


def test_old_logs_go_and_foreign_names_are_refused(monkeypatch):
    monkeypatch.setattr(zivot, "KEEP", 3)
    for i in range(5):
        z = zivot.Zivot("doprava", dt.datetime(2026, 1, 1, 0, i, tzinfo=UTC))
        z.start()
        z.konec()
    assert [x["zacatek"].minute for x in zivot.logy("doprava")] == [4, 3, 2]
    assert zivot.text("doprava", "../model.json") is None and zivot.text("doprava", "stav.json") is None
    with pytest.raises(ValueError):
        zivot.logy("../jinam")


def test_a_run_whose_container_was_killed_is_not_shown_as_running(monkeypatch):
    z = zivot.Zivot("doprava", dt.datetime.now(UTC))
    z.start()
    z._konec.set()                                           # nobody writes any more, nobody cleaned up
    assert zivot.bezi("doprava")
    monkeypatch.setattr(zivot, "ZIVY", -1)
    assert zivot.bezi("doprava") is None and not zivot.zastavit("doprava")
    z.konec()


def test_a_person_stops_a_run(tmp_path):
    """In a process of its own, as the scheduler starts it: the signal has to reach the main thread."""
    program = textwrap.dedent(f"""
        import pathlib, time
        from petka import beh
        from petka.beh import zivot
        zivot.SLOZKA, zivot.TEP = pathlib.Path({str(tmp_path)!r}), 0.05
        def prace(argv):
            beh.current().postup(12, 340)
            for _ in range(600):
                try:
                    time.sleep(0.05)
                except Exception:
                    pass
        print(beh.run("doprava", execute=prace, record=lambda b, ok, code: print(ok, beh.souhrn(b, ok)),
                      notify=lambda *a: print("NEHLÁSIT")))
    """)
    p = subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE, text=True)
    zivot.SLOZKA = tmp_path                                  # monkeypatched by conftest, put back there
    for _ in range(200):
        if zivot.bezi("doprava"):
            break
        time.sleep(0.05)
    assert zivot.zastavit("doprava")
    out, _ = p.communicate(timeout=20)
    assert out.split("\n")[:2] == ["True zastaveno z administrace (12 z 340)", "143"]
    assert zivot.bezi("doprava") is None


def test_a_run_waiting_for_the_model_continues_and_says_so_once():
    def bez_kreditu(argv):
        zivot.model_nejede("došel kredit")
        beh.current().chyba("gemini 402")
        beh.current().navazat("došel kredit")
        return 1
    _, prvni = _run("deska-karty", bez_kreditu)
    _, druhy = _run("deska-karty", bez_kreditu)
    assert prvni["navazat"] == druhy["navazat"] == [("deska-karty", beh.NAVAZAT_ZA)]
    assert (prvni["notified"], druhy["notified"]) == (1, 0)
    zivot.model_jede()
    _, treti = _run("deska-karty", lambda argv: 0)
    assert treti["navazat"] == [] and treti["notified"] == 1 and zivot.model_vypadek() is None


def test_the_portals_own_request_waits_for_its_time(databaze):
    pozadavky.navazat("deska-karty", dt.timedelta(hours=1))
    pozadavky.navazat("deska-karty", dt.timedelta(hours=1))
    def prevzit():
        with db.connect() as conn:
            names = pozadavky.prevzit(conn, ["deska-karty"])
            conn.commit()
        return names
    assert prevzit() == []
    assert pozadavky.pridat("deska-karty", "Jana") and prevzit() == ["deska-karty"] and prevzit() == []    # a person doesn't wait
    pozadavky.navazat("deska-karty", dt.timedelta(seconds=-1))
    assert prevzit() == ["deska-karty"]


def test_tasks_with_the_same_data_take_turns():
    class P:
        code = None

        def poll(self): return self.code
    behy, vraceno = {}, []
    items = [scheduler.Polozka(n, ["beh", n], r, s) for n, r, s in
             [("update", cron.parse("0 6 * * *"), "usneseni"), ("usneseni-zkouska", None, "usneseni"), ("doprava", None, "")]]
    chce = ["update", "usneseni-zkouska", "doprava"]
    s = scheduler.Scheduler(items, UTC, spawn=lambda argv: behy.setdefault(argv[1], P()),
                            pozadavky=lambda names: [n for n in chce if n in names], vratit=vraceno.append)
    assert s.na_pozadani() == ["update", "doprava"] and vraceno == ["usneseni-zkouska"]
    assert s.na_pozadani() == []                             # update runs: its group isn't even offered
    behy["update"].code = 0
    s.reap()
    chce[:] = ["usneseni-zkouska"]
    assert s.na_pozadani() == ["usneseni-zkouska"]
    assert s.tick(dt.datetime(2026, 1, 1, 6, 0, tzinfo=UTC)) == []       # the schedule waits for the trial


def test_why_the_service_refused():
    e = lambda code, text="": llm.duvod(llm.ServiceError(text, code))       # noqa: E731
    assert "kredit" in e(402) and "kredit" in e(429, "Your prepayment credits are depleted")
    assert "limit" in e(429) and "klíč" in e(401) and "HTTP 503" in e(503) and e(0) == "služba neodpovídá"


def test_an_estimate_after_a_trial(monkeypatch):
    monkeypatch.setattr(llm, "_celkem", {"calls": 2, "input": 40_000, "output": 10_000})
    _, seen = _run("usneseni-zkouska", lambda argv: beh.current().zbyva(100, 2))
    assert "Zbývá 100, odhad na zbytek: tokenů asi 2 000 000 vstup + 500 000 výstup" in seen["souhrn"]
