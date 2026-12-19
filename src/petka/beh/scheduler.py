"""`petka scheduler`: runs the portal's tasks on their schedules, for a deployment without
Kubernetes (docker-compose, one machine). With Kubernetes the CronJobs in deploy/ do the same.

Every minute, in the portal's time zone (`portal.casove_pasmo`), each task whose `rozvrh` matches
is started as its own process, `petka beh <task>` (so the run is recorded, notified and reported
the same way as under a CronJob), and the watchdog as `petka hlidac`. A task still running from
its last start is not started again (as `concurrencyPolicy: Forbid`). Runs missed while the
scheduler was down are not made up: the watchdog says which task did not run.

In Kubernetes the tasks are CronJobs (deploy/); the sources, whose list is the configuration's,
are run by `petka scheduler --jen-zdroje` as a one-replica Deployment.

The tasks and schedules are read at start: after a change of the configuration, restart it.
SIGTERM (docker stop) stops starting new runs and passes the signal to the running ones.
"""

import datetime as dt
import logging
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from . import cron, ulohy

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Polozka:
    name: str
    argv: list[str]           # after `petka`
    rozvrh: cron.Cron


def plan(tasks: list[ulohy.Uloha] | None = None, hlidac: bool = True) -> list[Polozka]:
    tasks = ulohy.ULOHY if tasks is None else tasks
    out = [Polozka(u.name, ["beh", u.name], cron.parse(u.rozvrh)) for u in tasks if u.rozvrh]
    if hlidac:
        out.append(Polozka("hlidac", ["hlidac"], cron.parse(ulohy.HLIDAC_ROZVRH)))
    return out


def _spawn(argv: list[str]) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "petka.cli", *argv])


class Scheduler:
    def __init__(self, items: list[Polozka], tz: ZoneInfo, spawn=_spawn):
        self.items, self.tz, self.spawn = items, tz, spawn
        self.running: dict[str, subprocess.Popen] = {}
        self.stopping = False

    def reap(self) -> None:
        for name, p in list(self.running.items()):
            code = p.poll()
            if code is not None:
                del self.running[name]
                (log.info if code == 0 else log.warning)("%s skončila s kódem %s", name, code)

    def tick(self, t: dt.datetime) -> list[str]:
        """Start what is due at minute `t` (local time); returns the names started."""
        self.reap()
        started = []
        for it in self.items:
            if not it.rozvrh.matches(t):
                continue
            if it.name in self.running:
                log.warning("%s: předchozí běh ještě neskončil, tentokrát se nespouští", it.name)
                continue
            log.info("spouštím %s", it.name)
            try:
                self.running[it.name] = self.spawn(it.argv)
                started.append(it.name)
            except OSError:
                log.exception("%s: nejde spustit", it.name)
        return started

    def stop(self, *_):
        self.stopping = True

    def forever(self, sleep=time.sleep, clock=None) -> None:
        clock = clock or (lambda: dt.datetime.now(self.tz))
        last = None
        while not self.stopping:
            now = clock().replace(second=0, microsecond=0)
            if now != last:
                last = now
                self.tick(now)
            # wake a little after the next minute starts; short sleeps so SIGTERM is quick
            rest = 60 - clock().second + 0.5
            sleep(min(rest, 5))
            self.reap()
        for p in self.running.values():
            p.terminate()
        for name, p in self.running.items():
            try:
                p.wait(timeout=25)
            except subprocess.TimeoutExpired:
                log.warning("%s: neskončila včas, ukončuji natvrdo", name)
                p.kill()


def vypsat_plan(items: list[Polozka], tz: ZoneInfo, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(tz)
    width = max((len(i.name) for i in items), default=10)
    lines = [f"{'úloha':{width}}  {'rozvrh':24}  příští běh ({tz.key})"]
    for i in sorted(items, key=lambda i: i.rozvrh.next(now)):
        lines.append(f"{i.name:{width}}  {i.rozvrh.text:24}  {i.rozvrh.next(now):%Y-%m-%d %H:%M}")
    return "\n".join(lines)


def _args(p) -> None:
    p.add_argument("--plan", action="store_true", help="jen vypsat úlohy, rozvrhy a příští běhy")
    p.add_argument("--bez-hlidace", action="store_true", help="nespouštět hlídač (běží jinde)")
    p.add_argument("--jen", nargs="+", metavar="ULOHA", help="spouštět jen tyto úlohy")
    p.add_argument("--jen-zdroje", action="store_true",
                   help="spouštět jen zdroje (zdroj-<id>), bez hlídače: v Kubernetes vedle CronJobů úloh")


def main(a) -> int:
    from .. import config
    tz = ZoneInfo(config.get().portal.casove_pasmo)
    items = plan(hlidac=not (a.bez_hlidace or a.jen_zdroje))
    if a.jen_zdroje:
        items = [i for i in items if i.name.startswith("zdroj-")]
    if a.jen:
        unknown = sorted(set(a.jen) - {i.name for i in items})
        if unknown:
            print(f"neznámé úlohy: {', '.join(unknown)}", file=sys.stderr)
            return 2
        items = [i for i in items if i.name in a.jen]
    for name in ulohy.nezname(config.get()):
        log.warning("konfigurace: úloha %r neexistuje (překlep, nebo zdroj bez rozvrhu?)", name)
    if a.plan:
        print(vypsat_plan(items, tz))
        return 0
    s = Scheduler(items, tz)
    signal.signal(signal.SIGTERM, s.stop)
    signal.signal(signal.SIGINT, s.stop)
    log.info("plánovač: %d úloh, časové pásmo %s", len(items), tz.key)
    s.forever()
    return 0
