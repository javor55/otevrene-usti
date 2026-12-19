"""The portal's scheduled tasks. Each runs as `usneseni beh <name>`: started by `petka scheduler`
(docker-compose, one machine) or by a CronJob in deploy/cronjobs.yaml (Kubernetes). `rozvrh` is
the default schedule, the same as the CronJob's (tests/test_deploy.py keeps the two in step); the
configuration (`ulohy: {<name>: {rozvrh, zapnuto}}`) can change it or switch the task off.

Every configured source with a `rozvrh` is a task too, `zdroj-<id>`, running
`zdroj stahnout <id>` (petka.zdroje).

`mezera` is the longest a task may go without a finished run before `hlidac` says it did not run:
the schedule's interval plus room for a slow run. `hlasit` is when a run notifies a person:
- "vzdy": after every run (what Filip watches: cards on the board, places without a position);
- "pozornost": when something needs a person, or on errors;
- "chyba": only on errors (frequent background jobs).
Errors and items that need a person always go to GlitchTip as well, whatever the rule.
"""

import datetime as dt
from dataclasses import dataclass, replace

from . import cron

H = dt.timedelta(hours=1)
D = dt.timedelta(days=1)


@dataclass(frozen=True)
class Uloha:
    name: str                   # the CronJob's name
    prikaz: list[str]           # the command, as for `usneseni …`
    popis: str                  # how a notification calls it
    mezera: dt.timedelta
    hlasit: str = "chyba"       # vzdy | pozornost | chyba
    rozvrh: str = ""            # cron, local time (portal.casove_pasmo)

    def hlasit_ted(self, ok: bool, pozornost: bool) -> bool:
        if not ok:
            return True
        return self.hlasit == "vzdy" or (self.hlasit == "pozornost" and pozornost)


VSECHNY = [
    Uloha("update", ["update"], "Usnesení a hlasování", D + 2 * H, "pozornost", "15 6 * * *"),
    Uloha("deska", ["deska-update"], "Úřední deska (stažení)", 3 * H, rozvrh="7 * * * *"),
    # overnight 18:23 → 7:23 is the longest gap
    Uloha("deska-karty", ["deska-auto"], "Úřední deska – karty pro lidi", 14 * H, "vzdy", "23 7,11,14,18 * * *"),
    Uloha("doprava", ["doprava-update"], "Uzavírky", H, rozvrh="*/10 * * * *"),
    Uloha("cisteni", ["cisteni-update"], "Blokové čištění", D + 2 * H, "pozornost", "23 4 * * *"),
    Uloha("parkovani", ["parkovani-update"], "Parkoviště", D + 2 * H, rozvrh="4 4 * * *"),
    Uloha("mista", ["mista-update"], "Místa", D + 2 * H, rozvrh="40 4 * * *"),
    Uloha("odpady", ["odpady-update"], "Separační dvory", D + 2 * H, rozvrh="23 5 * * *"),
    Uloha("mista-doplnky", ["mista-doplnky"], "Místa – doplňky", 7 * D + 3 * H, rozvrh="30 5 * * 0"),
    Uloha("rozpocet", ["rozpocet-update"], "Rozpočet", D + 2 * H, rozvrh="41 5 * * *"),
    Uloha("podnety", ["podnety-update"], "Podněty", 6 * H, rozvrh="17 2,6,10,14,18,22 * * *"),
    Uloha("ulice", ["ulice-update"], "Ulice a obvody", 32 * D, rozvrh="47 3 2 * *"),
    Uloha("muj-prehled-push", ["muj-prehled-push"], "Můj přehled – upozornění", 12 * H, rozvrh="7 7-21 * * *"),
]

# `petka hlidac` is not a task (it checks the tasks); the scheduler runs it on this schedule.
HLIDAC_ROZVRH = "*/15 * * * *"


def _provided() -> set[str]:
    """The commands the sections the configuration runs provide (petka.cli)."""
    from ..cli import commands
    return {c.name for c in commands()}


def zdroj_uloha(z) -> Uloha:
    """The task that downloads source `z` on its schedule; missing after its longest gap + 2 h."""
    return Uloha(f"zdroj-{z.id}", ["zdroj", "stahnout", z.id], f"Zdroj: {z.nazev}",
                 cron.parse(z.rozvrh).max_gap() + 2 * H, rozvrh=z.rozvrh)


def sestavit(cfg, have: set[str]) -> list[Uloha]:
    """The tasks that run: those of switched-on sections (a switched-off section's task is neither
    run nor missed) and of scheduled sources, with the configuration's schedules applied."""
    out = [u for u in VSECHNY if u.prikaz[0] in have]
    if "zdroj" in have:
        out += [zdroj_uloha(z) for z in cfg.zdroje if z.zapnuto and z.rozvrh]
    res = []
    for u in out:
        nast = cfg.ulohy.get(u.name)
        if nast is None:
            res.append(u)
        elif nast.zapnuto:
            res.append(replace(u, rozvrh=nast.rozvrh, mezera=max(u.mezera, cron.parse(nast.rozvrh).max_gap() + 2 * H))
                       if nast.rozvrh else u)
    return res


def nezname(cfg) -> list[str]:
    """Names under `ulohy:` in the configuration that are no task (a typo, or a source without rozvrh)."""
    known = {u.name for u in VSECHNY} | {f"zdroj-{z.id}" for z in cfg.zdroje}
    return sorted(set(cfg.ulohy) - known)


def _build() -> list[Uloha]:
    from .. import config
    return sestavit(config.get(), _provided())


ULOHY = _build()
BY_NAME = {u.name: u for u in ULOHY}
