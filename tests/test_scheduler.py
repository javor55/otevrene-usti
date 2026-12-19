"""Schedules (petka.beh.cron), the tasks the configuration runs (petka.beh.ulohy) and the
scheduler that starts them without Kubernetes (petka.beh.scheduler)."""
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from petka import config
from petka.beh import cron, scheduler, ulohy

ROOT = Path(__file__).resolve().parent.parent
PRAHA = ZoneInfo("Europe/Prague")


def t(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


# --- cron -----------------------------------------------------------------------------------

@pytest.mark.parametrize("expr,yes,no", [
    ("7 * * * *", "2026-12-19 10:07", "2026-12-19 10:08"),
    ("*/10 * * * *", "2026-12-19 10:40", "2026-12-19 10:45"),
    ("17 2,6,10 * * *", "2026-12-19 06:17", "2026-12-19 07:17"),
    ("7 7-21 * * *", "2026-12-19 21:07", "2026-12-19 22:07"),
    ("30 5 * * 0", "2026-12-20 05:30", "2026-12-19 05:30"),      # Sunday
    ("30 5 * * 7", "2026-12-20 05:30", "2026-12-21 05:30"),      # Sunday as 7
    ("30 5 * * mon-fri", "2026-12-21 05:30", "2026-12-20 05:30"),
    ("0 0 1 jan *", "2027-01-01 00:00", "2027-02-01 00:00"),
    ("0 12 1-10/3 * *", "2026-12-07 12:00", "2026-12-08 12:00"),
    # both day fields restricted: either matches (as in cron)
    ("0 8 1 * 1", "2026-12-21 08:00", "2026-12-22 08:00"),
])
def test_cron_matches(expr, yes, no):
    c = cron.parse(expr)
    assert c.matches(t(yes)) and not c.matches(t(no))


def test_cron_both_day_fields_or():
    assert cron.parse("0 8 1 * 1").matches(t("2026-12-01 08:00"))    # a Tuesday, but the 1st


@pytest.mark.parametrize("expr", ["", "* * * *", "60 * * * *", "* 24 * * *", "5-1 * * * *",
                                  "*/0 * * * *", "a * * * *", "1,,2 * * * *", "0 0 30 2 *"])
def test_cron_errors(expr):
    with pytest.raises(cron.CronError):
        cron.parse(expr)


def test_cron_next_and_gap():
    assert cron.parse("47 3 2 * *").next(t("2026-12-19 23:00")) == t("2027-01-02 03:47")
    assert cron.parse("0 0 29 2 *").next(t("2026-03-01 00:00")) == t("2028-02-29 00:00")
    assert cron.parse("*/10 * * * *").max_gap() == dt.timedelta(minutes=10)
    assert cron.parse("23 7,11,14,18 * * *").max_gap() == dt.timedelta(hours=13)
    assert cron.parse("47 3 2 * *").max_gap() == dt.timedelta(days=31)


def test_cron_next_keeps_the_time_zone():
    n = cron.parse("15 6 * * *").next(dt.datetime(2026, 3, 28, 7, 0, tzinfo=PRAHA))
    assert n == dt.datetime(2026, 3, 29, 6, 15, tzinfo=PRAHA) and n.tzinfo is PRAHA


# --- tasks from the configuration -----------------------------------------------------------

BASE = (ROOT / "config" / "priklady" / "mesto-bez-obvodu.yaml").read_text()

ZDROJE = """
zdroje:
  - id: deska
    nazev: Deska
    druh: oznameni
    rozvrh: "30 */2 * * *"
    stahovani: {url: "https://example.org/deska.json", format: ofn-uredni-deska}
  - id: rucne
    nazev: Jen ručně
    druh: oznameni
    stahovani: {url: "https://example.org/x.json", format: ofn-uredni-deska}
  - id: vypnuty
    nazev: Vypnutý
    druh: oznameni
    zapnuto: false
    rozvrh: "0 * * * *"
    stahovani: {url: "https://example.org/y.json", format: ofn-uredni-deska}
"""


def cfg(extra: str = "") -> config.Config:
    return config.parse(BASE + ZDROJE + extra)


ALL = {c for u in ulohy.VSECHNY for c in u.prikaz[:1]} | {"zdroj"}


def test_scheduled_sources_are_tasks():
    tasks = {u.name: u for u in ulohy.sestavit(cfg(), ALL)}
    z = tasks["zdroj-deska"]
    assert z.prikaz == ["zdroj", "stahnout", "deska"] and z.rozvrh == "30 */2 * * *"
    assert z.mezera == dt.timedelta(hours=4)
    assert "zdroj-rucne" not in tasks and "zdroj-vypnuty" not in tasks


def test_switched_off_sections_have_no_tasks():
    names = {u.name for u in ulohy.sestavit(cfg(), {"deska-update"})}
    assert names == {"deska"}


def test_configuration_changes_schedules_and_switches_tasks_off():
    c = cfg("""
ulohy:
  deska: {rozvrh: "7 6-22 * * *"}
  doprava: {zapnuto: false}
  zdroj-deska: {rozvrh: "0 3 * * *"}
  preklep: {zapnuto: false}
""")
    tasks = {u.name: u for u in ulohy.sestavit(c, ALL)}
    assert tasks["deska"].rozvrh == "7 6-22 * * *"
    assert tasks["deska"].mezera == dt.timedelta(hours=8 + 2)     # 22:07 → 6:07, plus room
    assert "doprava" not in tasks
    assert tasks["zdroj-deska"].rozvrh == "0 3 * * *" and tasks["zdroj-deska"].mezera == dt.timedelta(hours=26)
    assert ulohy.nezname(c) == ["preklep"]


def test_bad_schedules_are_refused_with_their_place():
    with pytest.raises(config.ConfigError) as e:
        config.parse(BASE + 'ulohy:\n  deska: {rozvrh: "61 * * * *"}\n')
    assert any("ulohy.deska.rozvrh" in loc and "61" in msg for loc, msg in e.value.errors)
    with pytest.raises(config.ConfigError):
        config.parse(BASE + ZDROJE.replace("30 */2 * * *", "každou hodinu"))
    with pytest.raises(config.ConfigError):
        config.parse(BASE.replace("portal:\n", "portal:\n  casove_pasmo: Evropa/Ústí\n", 1))


def test_every_task_has_a_schedule_that_parses():
    for u in ulohy.VSECHNY:
        assert cron.parse(u.rozvrh).max_gap() <= u.mezera, u.name


def test_default_schedules_are_those_of_the_cronjobs():
    """The scheduler and Kubernetes run a task at the same times."""
    jobs = {d["metadata"]["name"]: d["spec"]["schedule"]
            for d in yaml.safe_load_all((ROOT / "deploy" / "cronjobs.yaml").read_text()) if d}
    assert jobs.pop("hlidac") == ulohy.HLIDAC_ROZVRH
    assert jobs == {u.name: u.rozvrh for u in ulohy.VSECHNY}


# --- the scheduler --------------------------------------------------------------------------

class FakeProc:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


def make(tasks, hlidac=False):
    started = []

    def spawn(argv):
        p = FakeProc()
        started.append((argv, p))
        return p
    s = scheduler.Scheduler(scheduler.plan(tasks, hlidac=hlidac), PRAHA, spawn)
    return s, started


def test_due_tasks_start_as_their_own_runs():
    tasks = ulohy.sestavit(cfg(), ALL)
    s, started = make(tasks, hlidac=True)
    assert set(s.tick(dt.datetime(2026, 12, 19, 10, 30, tzinfo=PRAHA))) == {"doprava", "hlidac", "zdroj-deska"}
    assert sorted(a for a, _ in started) == [["beh", "doprava"], ["beh", "zdroj-deska"], ["hlidac"]]
    assert s.tick(dt.datetime(2026, 12, 19, 10, 31, tzinfo=PRAHA)) == []


def test_a_task_still_running_is_not_started_again():
    tasks = [u for u in ulohy.VSECHNY if u.name == "doprava"]
    s, started = make(tasks)
    assert s.tick(t("2026-12-19 10:00")) == ["doprava"]
    assert s.tick(t("2026-12-19 10:10")) == []          # still running
    started[0][1].code = 0
    assert s.tick(t("2026-12-19 10:20")) == ["doprava"]
    assert len(started) == 2


def test_forever_ticks_once_a_minute_and_stops():
    tasks = [u for u in ulohy.VSECHNY if u.name == "doprava"]
    s, started = make(tasks)
    times = iter([t("2026-12-19 10:09:58"), t("2026-12-19 10:09:58"),
                  t("2026-12-19 10:10:01"), t("2026-12-19 10:10:01"),
                  t("2026-12-19 10:10:30"), t("2026-12-19 10:10:30")])
    sleeps = []

    def sleep(sec):
        sleeps.append(sec)
        if len(sleeps) == 3:
            s.stop()
    started_procs = []
    s.spawn = lambda argv: started_procs.append(argv) or type("P", (), {"poll": lambda self: 0})()
    s.forever(sleep=sleep, clock=lambda: next(times))
    assert started_procs == [["beh", "doprava"]]        # 10:10 once, not again at 10:10:30
    assert all(0 < x <= 5 for x in sleeps)


def test_plan_lists_next_runs():
    tasks = [u for u in ulohy.VSECHNY if u.name in ("doprava", "ulice")]
    out = scheduler.vypsat_plan(scheduler.plan(tasks), PRAHA, dt.datetime(2026, 12, 19, 23, 1, tzinfo=PRAHA))
    lines = out.splitlines()
    assert "Europe/Prague" in lines[0]
    assert lines[1].split()[0] == "doprava" and lines[1].endswith("2026-12-19 23:10")
    assert lines[2].split()[0] == "hlidac"
    assert lines[3].split()[0] == "ulice" and lines[3].endswith("2027-01-02 03:47")
