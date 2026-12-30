"""The portal's scheduled tasks. Each runs as `usneseni beh <name>`: started by `petka scheduler`,
by „Spustit teď“ in /admin/ulohy or by hand. `rozvrh` is the default schedule (docs/PROVOZ.md lists
them, tests/test_deploy.py keeps the two in step); the configuration (`ulohy: {<name>: {rozvrh, zapnuto}}`) can change it or switch the task off.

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
    name: str                   # the name in `beh`, in `ulohy:` and in /admin
    prikaz: list[str]           # the command, as for `usneseni …`
    popis: str                  # how a notification calls it
    mezera: dt.timedelta
    hlasit: str = "chyba"       # vzdy | pozornost | chyba
    rozvrh: str = ""            # cron, local time (portal.casove_pasmo); "" = only on request
    skupina: str = ""           # tasks of one group write the same data: they don't run at once
    model: bool = False         # asks the language model (somebody pays for it)

    def hlasit_ted(self, ok: bool, pozornost: bool) -> bool:
        if not ok:
            return True
        return self.hlasit == "vzdy" or (self.hlasit == "pozornost" and pozornost)


VSECHNY = [
    Uloha("update", ["update"], "Usnesení a hlasování", D + 2 * H, "pozornost", "15 6 * * *", skupina="usneseni", model=True),
    Uloha("deska", ["deska-update"], "Úřední deska (stažení)", 3 * H, rozvrh="7 * * * *"),
    # overnight 18:23 → 7:23 is the longest gap
    Uloha("deska-karty", ["deska-auto"], "Úřední deska – karty pro lidi", 14 * H, "vzdy", "23 7,11,14,18 * * *", skupina="karty", model=True),
    Uloha("zaloha", ["zaloha"], "Záloha", D + 2 * H, rozvrh="30 2 * * *"),
    Uloha("doprava", ["doprava-update"], "Uzavírky", H, rozvrh="*/10 * * * *"),
    Uloha("mista", ["mista-update"], "Místa", D + 2 * H, rozvrh="40 4 * * *"),
    Uloha("mista-doplnky", ["mista-doplnky"], "Místa – doplňky", 7 * D + 3 * H, rozvrh="30 5 * * 0"),
    Uloha("zastupitele", ["zastupitele-update"], "Zastupitelé a hlasování", D + 2 * H, rozvrh="35 5 * * *"),
    Uloha("rozpocet", ["rozpocet-update"], "Rozpočet", D + 2 * H, rozvrh="41 5 * * *"),
    Uloha("ulice", ["ulice-update"], "Ulice a obvody", 32 * D, rozvrh="47 3 2 * *"),
    Uloha("okoli", ["okoli-update"], "Spádové školy", 32 * D, rozvrh="53 3 3 * *"),
    Uloha("muj-prehled-push", ["muj-prehled-push"], "Můj přehled – upozornění", 13 * H, rozvrh="*/15 7-20 * * *"),
    Uloha("muj-prehled-email", ["muj-prehled-email"], "Můj přehled – ranní e-mail", D + 2 * H, rozvrh="12 7 * * *"),
]

# Only on request, from /admin/ulohy: trials before something big is let loose, and parts of a task.
RUCNI = [
    Uloha("model-zkouska", ["model"], "Vyzkoušet jazykový model jednou otázkou", D, model=True),
    Uloha("deska-karty-zkouska", ["deska-auto", "--nejvyse", "3"], "Zkusit karty u 3 oznámení", D, skupina="karty", model=True),
    Uloha("usneseni-stazeni", ["fetch"], "Jen stáhnout usnesení, bez jazykového modelu", D, skupina="usneseni"),
    Uloha("usneseni-zkouska", ["process", "--nejvyse", "2"], "Zkusit usnesení ze 2 jednání", D, skupina="usneseni", model=True),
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


def owned(cfg, have: set[str]) -> set[str]:
    """Sources a section downloads itself: the boards of the úřední deska (`deska-update`)."""
    s = cfg.sekce.get("uredni-deska")
    return set(s.zdroje) if s and "deska-update" in have else set()


def sestavit(cfg, have: set[str]) -> list[Uloha]:
    """The tasks that run: those of switched-on sections (a switched-off section's task is neither
    run nor missed) and of scheduled sources, with the configuration's schedules applied."""
    out = [u for u in VSECHNY if u.prikaz[0] in have]
    if "zdroj" in have:
        mine = owned(cfg, have)
        out += [zdroj_uloha(z) for z in cfg.zdroje if z.zapnuto and z.rozvrh and z.id not in mine]
    res = []
    for u in out:
        nast = cfg.ulohy.get(u.name)
        if nast is None:
            res.append(u)
        elif nast.zapnuto:
            res.append(replace(u, rozvrh=nast.rozvrh, mezera=max(u.mezera, cron.parse(nast.rozvrh).max_gap() + 2 * H))
                       if nast.rozvrh else u)
    return res


def vypnute(cfg, have: set[str]) -> list[Uloha]:
    """The tasks the configuration switched off (`zapnuto: false`), as they would run otherwise."""
    off = {n for n, u in cfg.ulohy.items() if not u.zapnuto}
    on = {n: (u.model_copy(update={"zapnuto": True}) if n in off else u) for n, u in cfg.ulohy.items()}
    return [u for u in sestavit(cfg.model_copy(update={"ulohy": on}), have) if u.name in off]


def vychozi_rozvrh(cfg, name: str) -> str | None:
    """The schedule a task has before `ulohy:` changes it: the code's, or the source's own."""
    return next((u.rozvrh for u in VSECHNY if u.name == name), None) \
        or next((z.rozvrh for z in cfg.zdroje if f"zdroj-{z.id}" == name), None)


def rucni(have: set[str]) -> list[Uloha]:
    return [u for u in RUCNI if u.prikaz[0] in have]


def nezname(cfg) -> list[str]:
    """Names under `ulohy:` in the configuration that are no task (a typo, or a source without rozvrh)."""
    known = {u.name for u in VSECHNY} | {f"zdroj-{z.id}" for z in cfg.zdroje}
    return sorted(set(cfg.ulohy) - known)


def _build() -> list[Uloha]:
    from .. import config
    return sestavit(config.get(), _provided())


def _rucne_i_vypnute() -> list[Uloha]:
    """Tasks a person can still run when their schedule is off (without a schedule here)."""
    from .. import config
    return [replace(u, rozvrh="") for u in vypnute(config.get(), _provided()) if u.name in RUCNE_VZDY]


RUCNE_VZDY = {"zaloha"}         # „Zálohovat teď“ works also with regular backups off
ULOHY = _build()
NA_VYZADANI = rucni(_provided())
VYPNUTE_RUCNE = _rucne_i_vypnute()
BY_NAME = {u.name: u for u in [*ULOHY, *NA_VYZADANI, *VYPNUTE_RUCNE]}
