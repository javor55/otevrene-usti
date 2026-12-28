"""`petka scheduler`: runs the portal's tasks on their schedules (the service `scheduler` of
docker-compose.yml). One scheduler for one database: two would download everything twice.

Every minute, in the portal's time zone (`portal.casove_pasmo`), each task whose `rozvrh` matches
is started as its own process, `petka beh <task>` (so the run is recorded, notified and reported
the same way as one started by hand), and the watchdog as `petka hlidac`. A task still running from
its last start is not started again. Runs missed while the
scheduler was down are not made up: the watchdog says which task did not run.

The tasks and schedules are read at start. A changed configuration is taken over by itself within a
minute (petka.prevzeti): the scheduler becomes a new process and watches the runs already started on;
a file that would not start is only logged. Runs asked for in /admin/ulohy are started within
seconds (petka.beh.pozadavky).
SIGTERM (docker stop) stops starting new runs and passes the signal to the running ones.
"""

import datetime as dt
import json
import logging
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from .. import prevzeti
from . import cron, ulohy

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Polozka:
    name: str
    argv: list[str]           # after `petka`
    rozvrh: cron.Cron | None  # None = only when a person asks (/admin/ulohy)
    skupina: str = ""


def plan(tasks: list[ulohy.Uloha] | None = None, hlidac: bool = True) -> list[Polozka]:
    tasks = [*ulohy.ULOHY, *ulohy.NA_VYZADANI, *ulohy.VYPNUTE_RUCNE] if tasks is None else tasks
    out = [Polozka(u.name, ["beh", u.name], cron.parse(u.rozvrh) if u.rozvrh else None, u.skupina) for u in tasks]
    if hlidac:
        out.append(Polozka("hlidac", ["hlidac"], cron.parse(ulohy.HLIDAC_ROZVRH)))
    return out


def _spawn(argv: list[str]) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "petka.cli", *argv])


class Prevzaty:
    """A run started by the scheduler before it took over a new configuration: still a child of
    this process (the PID stays), without its Popen. The part of Popen the scheduler uses."""
    def __init__(self, pid: int):
        self.pid, self.returncode = pid, None

    def poll(self) -> int | None:
        if self.returncode is None:
            try:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
            except ChildProcessError:
                self.returncode = 0          # not ours any more; how it ended is in the table `beh`
            else:
                if pid:
                    self.returncode = os.waitstatus_to_exitcode(status)
        return self.returncode

    def wait(self, timeout: float) -> int:
        end = time.monotonic() + timeout
        while self.poll() is None:
            if time.monotonic() > end:
                raise subprocess.TimeoutExpired(str(self.pid), timeout)
            time.sleep(0.1)
        return self.returncode

    def _signal(self, sig) -> None:
        if self.poll() is None:
            os.kill(self.pid, sig)

    def terminate(self) -> None:
        self._signal(signal.SIGTERM)

    def kill(self) -> None:
        self._signal(signal.SIGKILL)


BEZICI = "PETKA_BEZICI_ULOHY"         # {name: pid} handed over to the new process, not a setting


def prevzate() -> dict[str, Prevzaty]:
    return {n: Prevzaty(pid) for n, pid in json.loads(os.environ.pop(BEZICI, "{}")).items()}


def _pozadavky(names: list[str]) -> list[str]:
    """Runs asked for in the administration; a database that doesn't answer must not hold the clock."""
    from .. import db
    from . import pozadavky
    with db.connect(connect_timeout=3) as conn:
        return pozadavky.prevzit(conn, names)


def _vratit(name: str) -> None:
    from . import pozadavky
    pozadavky.navazat(name, dt.timedelta(0))


class Scheduler:
    def __init__(self, items: list[Polozka], tz: ZoneInfo, spawn=_spawn, pozadavky=lambda names: [],
                 zmenena=lambda: False, zkouska=lambda: None, vratit=lambda name: None):
        self.items, self.tz, self.spawn = items, tz, spawn
        self.pozadavky, self.zmenena, self.zkouska = pozadavky, zmenena, zkouska
        self.vratit = vratit
        self.running: dict[str, subprocess.Popen | Prevzaty] = {}
        self.stopping = False
        self.nova_konfigurace = False
        self._odmitnuta: str | None = None       # the fingerprint of a file that would not start
        self._bez_pozadavku = False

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
            if not (it.rozvrh and it.rozvrh.matches(t)):
                continue
            if it.name in self.running:
                log.warning("%s: předchozí běh ještě neskončil, tentokrát se nespouští", it.name)
                continue
            if jina := self._ve_skupine(it):
                log.warning("%s: běží %s se stejnými daty, tentokrát se nespouští", it.name, jina)
                continue
            if self._start(it):
                started.append(it.name)
        return started

    def _ve_skupine(self, it: Polozka) -> str | None:
        """A running task that works with the same data."""
        return next((i.name for i in self.items if it.skupina and i.skupina == it.skupina and i.name != it.name
                     and i.name in self.running), None)

    def _start(self, it: Polozka) -> bool:
        log.info("spouštím %s", it.name)
        try:
            self.running[it.name] = self.spawn(it.argv)
            return True
        except OSError:
            log.exception("%s: nejde spustit", it.name)
            return False

    def na_pozadani(self) -> list[str]:
        """Start what a person asked for; a running task is left for when it ends."""
        free = {i.name: i for i in self.items if i.name not in self.running and i.name != "hlidac"
                and not self._ve_skupine(i)}
        try:
            names = self.pozadavky(list(free))
        except Exception as e:               # no database: said once, until it answers again
            if not self._bez_pozadavku:
                log.warning("požadavky z administrace nejde přečíst: %s", e)
            self._bez_pozadavku = True
            return []
        self._bez_pozadavku = False
        started = []
        for n in names:
            if self._ve_skupine(free[n]):        # both of one group asked for at once: the other one after it
                self.vratit(n)
            elif self._start(free[n]):
                started.append(n)
        return started

    def konfigurace(self) -> bool:
        """Is there a new configuration to take over? One that would not start is refused, once."""
        from .. import config
        if not self.zmenena():
            self._odmitnuta = None
            return False
        ted = config.otisk()
        if ted == self._odmitnuta:
            return False
        if chyba := self.zkouska():
            self._odmitnuta = ted
            log.warning("nová konfigurace nejde použít, plánovač jede dál se starou: %s", chyba)
            return False
        self.nova_konfigurace = True
        return True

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
                if self.konfigurace():
                    return                   # the runs go on, the new process watches them
            self.na_pozadani()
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
    for i in sorted((i for i in items if i.rozvrh), key=lambda i: i.rozvrh.next(now)):
        lines.append(f"{i.name:{width}}  {i.rozvrh.text:24}  {i.rozvrh.next(now):%Y-%m-%d %H:%M}")
    return "\n".join(lines)


def _args(p) -> None:
    p.add_argument("--plan", action="store_true", help="jen vypsat úlohy, rozvrhy a příští běhy")
    p.add_argument("--bez-hlidace", action="store_true", help="nespouštět hlídač (běží jinde)")
    p.add_argument("--jen", nargs="+", metavar="ULOHA", help="spouštět jen tyto úlohy")


PRVNI = ("okoli", "zastupitele")       # besides every source: small downloads without a language model


def prvni_behy(items: list[Polozka]) -> list[str]:
    """A source added to the configuration doesn't wait for its schedule (a monthly one up to a month): tasks
    that have never run are asked for, one a minute so that a new portal doesn't start all of them at once."""
    from .. import db
    from . import pozadavky
    jmena = [i.name for i in items if i.rozvrh and (i.name.startswith("zdroj-") or i.name in PRVNI)]
    try:
        with db.connect(connect_timeout=3) as conn:
            bezely = {r["uloha"] for r in conn.execute("SELECT DISTINCT uloha FROM beh WHERE uloha = ANY(%s) UNION "
                                                       "SELECT uloha FROM beh_pozadavky WHERE uloha = ANY(%s)", (jmena, jmena)).fetchall()}
        nove = [n for n in jmena if n not in bezely]
        for i, n in enumerate(nove):
            pozadavky.navazat(n, dt.timedelta(minutes=i))
        return nove
    except Exception as e:             # no database or an old one: they run on their schedule
        log.warning("první běhy nových úloh nejde naplánovat: %s", e)
        return []


def main(a) -> int:
    from .. import config
    tz = ZoneInfo(config.get().portal.casove_pasmo)
    items = plan(hlidac=not a.bez_hlidace)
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
    s = Scheduler(items, tz, pozadavky=_pozadavky, zmenena=prevzeti.zmenena, vratit=_vratit,
                  zkouska=lambda: prevzeti.zkouska("petka.beh.scheduler"))
    s.running = prevzate()
    signal.signal(signal.SIGTERM, s.stop)
    signal.signal(signal.SIGINT, s.stop)
    log.info("plánovač: %d úloh, časové pásmo %s", len(items), tz.key)
    if not a.jen and (nove := prvni_behy(items)):
        log.info("poprvé se spustí: %s", ", ".join(nove))
    s.forever()
    if s.nova_konfigurace:
        log.info("plánovač přebírá novou konfiguraci")
        prevzeti.nahradit(**{BEZICI: json.dumps({n: p.pid for n, p in s.running.items() if p.poll() is None})})
    return 0
