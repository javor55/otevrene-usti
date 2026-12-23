"""A changed configuration taken over by the running processes (petka.prevzeti): the scheduler by
itself, without ending its runs; a file that would not start is refused. Real processes."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from petka import config, prevzeti
from petka.beh import cron, scheduler

BASE = (Path(__file__).resolve().parents[1] / "config" / "priklady" / "mesto-bez-obvodu.yaml").read_text(encoding="utf-8")
PRAHA = ZoneInfo("Europe/Prague")


def wait(cond, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def test_a_file_that_would_not_start_is_named(tmp_path, monkeypatch):
    p = tmp_path / "portal.yaml"
    monkeypatch.setenv("PETKA_CONFIG", str(p))
    p.write_text(BASE, encoding="utf-8")
    assert prevzeti.zkouska("petka.beh.scheduler") is None
    p.write_text(BASE.replace("\nsekce:\n", "\nsekce:\n  preklep: {}\n"), encoding="utf-8")
    assert "sekce.preklep: neznámá sekce" in prevzeti.zkouska("petka.beh.scheduler")
    p.write_text(BASE + "\nportal: {}\n", encoding="utf-8")
    assert "neplatný YAML" in prevzeti.zkouska("petka.beh.scheduler") and "Traceback" not in prevzeti.zkouska("petka.beh.scheduler")
    p.unlink()
    assert prevzeti.zkouska("petka.beh.scheduler")


def test_the_scheduler_refuses_a_bad_file_once_and_takes_a_good_one(monkeypatch, caplog):
    tried, now = [], ["a"]
    monkeypatch.setattr(config, "otisk", lambda: now[0])
    s = scheduler.Scheduler([], PRAHA, zmenena=lambda: now[0] != "a", zkouska=lambda: tried.append(now[0]) or (now[0] == "spatna" and "chyba X"))
    assert not s.konfigurace() and tried == []
    now[0] = "spatna"
    assert not s.konfigurace() and not s.konfigurace() and tried == ["spatna"] and "chyba X" in caplog.text
    now[0] = "dobra"
    assert s.konfigurace() and s.nova_konfigurace


def test_requests_start_free_tasks_and_a_dead_database_does_not_stop_the_clock(caplog):
    asked, started = [], []

    class P:
        def poll(self):
            return None
    items = [scheduler.Polozka(n, ["beh", n], cron.parse("0 0 1 1 *")) for n in ("a", "b", "hlidac")]
    s = scheduler.Scheduler(items, PRAHA, spawn=lambda argv: started.append(argv) or P(),
                            pozadavky=lambda names: asked.append(names) or ["a"][:len(names) - 1])
    assert s.na_pozadani() == ["a"] and s.na_pozadani() == [] and asked == [["a", "b"], ["b"]] and started == [["beh", "a"]]

    def dead(names):
        raise OSError("no database")
    s.pozadavky = dead
    assert s.na_pozadani() == [] and s.na_pozadani() == [] and caplog.text.count("no database") == 1


def test_a_run_handed_over_is_watched_to_its_end(monkeypatch):
    p = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read(); sys.exit(3)"], stdin=subprocess.PIPE)
    monkeypatch.setenv(scheduler.BEZICI, f'{{"uloha": {p.pid}}}')
    run = scheduler.prevzate()["uloha"]
    assert scheduler.BEZICI not in os.environ and run.poll() is None        # the tasks don't inherit it
    p.stdin.close()
    assert run.wait(10) == 3 and run.poll() == 3
    p.returncode = 3                                                        # reaped above, not by Popen


@pytest.mark.skipif(not Path("/proc/self").exists(), reason="reads /proc")
def test_the_scheduler_takes_over_a_new_file_by_itself(tmp_path):
    p, log = tmp_path / "portal.yaml", tmp_path / "log"
    p.write_text(BASE, encoding="utf-8")
    # the real scheduler with a clock whose minute lasts a second
    code = ("import logging, sys, time; logging.basicConfig(level='INFO'); sys.argv = ['petka', 'scheduler']\n"
            "from petka.beh import scheduler as s\nimport datetime as dt\n"
            "s.vypnuto = s._spawn; s._spawn = None\nf = s.Scheduler.forever\n"
            "def forever(self):\n"
            "    self.spawn = lambda argv: (_ for _ in ()).throw(OSError('test'))\n"
            "    t = [dt.datetime(2026, 1, 1, tzinfo=self.tz)]\n"
            "    def clock(): t[0] += dt.timedelta(seconds=20); return t[0]\n"
            "    f(self, sleep=lambda x: time.sleep(0.3), clock=clock)\n"
            "s.Scheduler.forever = forever\n"
            "import argparse; a = argparse.Namespace(plan=False, bez_hlidace=True, jen=None, jen_zdroje=False)\ns.main(a)\n")
    env = os.environ | {"PETKA_CONFIG": str(p), "DATABASE_URL": "postgresql://nikdo@127.0.0.1:9/x"}
    with open(log, "w") as out:
        proc = subprocess.Popen([sys.executable, "-c", code], env=env, stderr=out, stdout=out)
    try:
        assert wait(lambda: "plánovač:" in log.read_text()), log.read_text()
        cmd = lambda: Path(f"/proc/{proc.pid}/cmdline").read_text()
        p.write_text("portal: [", encoding="utf-8")
        assert wait(lambda: "nejde použít" in log.read_text()), log.read_text()
        assert proc.poll() is None and "petka.cli" not in cmd()
        p.write_text(BASE + "\nulohy: {deska: {zapnuto: false}}\n", encoding="utf-8")
        assert wait(lambda: "petka.cli" in cmd()), log.read_text()           # the same PID, a new process
        assert proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
