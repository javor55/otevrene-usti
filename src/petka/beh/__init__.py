"""One way to run every scheduled task of the portal: `usneseni beh <úloha>`.

A task (`ulohy.ULOHY`) is a name and the command it runs. `run` does around it what
every task needs the same way, so a task runs the same on any server, with the app's own API
key and without anyone's Claude account:

- GlitchTip/Sentry from the first line, tagged with the task (a crash anywhere is reported);
- a record of the run in the table `beh` (start, end, ok, a one-line summary, items that need a
  person, errors) – written even when the task crashes;
- a notification after the run (`notify`), as the task's rule says: every run, only when something
  needs a person, or only on errors;
- every error and every item that needs a person also goes to GlitchTip.

A task tells the run what it found through `current()`: `souhrn(...)` for the summary line,
`pozornost(...)` for what needs a person, `chyba(...)` for errors, `postup(...)` how far it is,
`navazat(...)` that the rest waits for the language model's service (the run continues by itself).
Its log and progress are watched in /admin/ulohy (petka.beh.zivot). Jobs on the shared runner
(petka.jobs.run) report their failed units there by themselves. `hlidac` checks that every task ran.
"""

import contextvars
import datetime as dt
import logging
import os
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

_current: contextvars.ContextVar["Beh | None"] = contextvars.ContextVar("beh", default=None)


@dataclass
class Beh:
    """What one run found; tasks fill it through current()."""
    uloha: str
    zacatek: dt.datetime = field(default_factory=lambda: dt.datetime.now(dt.UTC))
    _souhrn: str | None = None
    polozky: list[dict] = field(default_factory=list)     # needs a person: {text, url?}
    chyby: list[str] = field(default_factory=list)
    _postup: dict | None = None
    _navazat: str | None = None         # why the rest waits: „došel kredit“
    _zbyva: tuple[int, int] | None = None

    def postup(self, hotovo: int, celkem: int, co: str = "") -> None:
        """Item `hotovo` of `celkem` is being done."""
        self._postup = {"i": hotovo, "z": celkem, "co": co}

    def navazat(self, duvod: str) -> None:
        self._navazat = duvod

    def zbyva(self, kolik: int, hotovo: int) -> None:
        """A trial: `hotovo` items were done and `kolik` are left (for an estimate of the rest)."""
        self._zbyva = kolik, hotovo

    def souhrn(self, text: str) -> None:
        self._souhrn = text

    def pozornost(self, text: str, url: str | None = None) -> None:
        self.polozky.append({"text": text, **({"url": url} if url else {})})

    def chyba(self, text: str) -> None:
        self.chyby.append(text)


class _Nic(Beh):
    """current() outside `usneseni beh`: the calls do nothing (a command run by hand)."""
    def souhrn(self, text): pass
    def pozornost(self, text, url=None): pass
    def chyba(self, text): pass
    def postup(self, hotovo, celkem, co=""): pass
    def navazat(self, duvod): pass
    def zbyva(self, kolik, hotovo): pass


def current() -> Beh:
    return _current.get() or _Nic("")


# --- error tracking -------------------------------------------------------------------------

def sentry_init(uloha: str | None = None) -> bool:
    """Sentry/GlitchTip for this process, if SENTRY_DSN is set; tags events with the task."""
    if not os.environ.get("SENTRY_DSN"):
        return False
    import sentry_sdk
    if not sentry_sdk.is_initialized():
        sentry_sdk.init(os.environ["SENTRY_DSN"], traces_sample_rate=0, send_default_pii=False)
    if uloha:
        sentry_sdk.set_tag("uloha", uloha)
    return True


def sentry_message(message: str, level: str = "error", **tags) -> None:
    if not sentry_init():
        return
    import sentry_sdk
    with sentry_sdk.new_scope() as scope:
        for k, v in tags.items():
            scope.set_tag(k, v)
        # one issue per task and kind of message, not one per wording
        scope.fingerprint = ["beh", tags.get("uloha", ""), level, message.split(":", 1)[0][:80]]
        sentry_sdk.capture_message(message, level=level)
    sentry_sdk.flush()


# --- the run --------------------------------------------------------------------------------

def run(name: str, *, execute=None, record=None, notify=None, navazat=None, now=None) -> int:
    """Run task `name`; returns its exit code. `execute(argv) -> int`, `record(beh, ok, exit)`
    and `notify(uloha, beh, ok)` default to the real ones; tests pass fakes."""
    from . import pozadavky, ulohy, zivot
    from .notify import send
    uloha = ulohy.BY_NAME[name]
    navazat = navazat or (pozadavky.navazat if record is None else lambda *a: None)
    execute = execute or _execute
    record = record or _record
    notify = notify or send
    sentry_init(name)
    b = Beh(name, zacatek=now or dt.datetime.now(dt.UTC))
    token = _current.set(b)
    zije = zivot.Zivot(name, b.zacatek, postup=lambda: b._postup)
    code = 1
    try:
        zije.start()
        code = execute(uloha.prikaz)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception as e:
        log.exception("%s crashed", name)
        b.chyba(f"spadlo: {type(e).__name__}: {e}")
        _capture_exception()
        code = 1
    finally:
        _current.reset(token)
    if zije.duvod:                    # asked to end: neither done nor an error
        p = b._postup
        b.souhrn(zije.duvod + (f" ({p['i']} z {p['z']})" if p else ""))
    elif code and not b.chyby and not b.polozky:   # a task that only left work for a person exits 1 too
        b.chyba(f"skončilo s kódem {code}")
    ok = not b.chyby
    for c in b.chyby:
        sentry_message(f"{name}: {c}", "error", uloha=name)
    for p in b.polozky:
        sentry_message(f"{name}: potřebuje člověka: {p['text']}", "warning", uloha=name)
    try:
        record(b, ok, code)
    except Exception:
        log.exception("%s: the run could not be recorded", name)
        _capture_exception()
    try:
        if b._navazat:
            navazat(name, NAVAZAT_ZA)
        elif zije.duvod and not zije.clovekem and uloha.model:       # a restart of the server or an update
            navazat(name, dt.timedelta(minutes=1))
    except Exception:
        log.exception("%s: the rest could not be planned", name)
        _capture_exception()
    try:
        if not zije.duvod and not _uz_receno(b) and uloha.hlasit_ted(ok, bool(b.polozky)):
            notify(uloha, b, ok)
    except Exception:
        log.exception("%s: the notification failed", name)
        _capture_exception()
    zije.konec()
    return code


NAVAZAT_ZA = dt.timedelta(hours=1)     # a run that waits for the model's service tries again after


def _uz_receno(b: Beh) -> bool:
    """The service was down before this run already: people know, they needn't hear it every hour."""
    from . import zivot
    v = zivot.model_vypadek()
    return bool(b._navazat and v and dt.datetime.fromisoformat(v["od"]) < b.zacatek)


def _capture_exception() -> None:
    if sentry_init():
        import sentry_sdk
        sentry_sdk.capture_exception()
        sentry_sdk.flush()


def _execute(argv: list[str]) -> int:
    from ..cli import parser
    a = parser().parse_args(argv)
    return a.run(a) or 0


def _tokeny() -> str:
    """What the run used of the language model, for its summary (somebody pays for it)."""
    import sys
    llm = sys.modules.get("petka.llm")
    s = llm.spotreba() if llm else {"calls": 0}
    if not s["calls"]:
        return ""
    cislo = lambda n: f"{n:,}".replace(",", " ")
    return f" (jazykový model: dotazů {s['calls']}, tokenů {cislo(s['input'])} vstup + {cislo(s['output'])} výstup)"


def souhrn(b: Beh, ok: bool) -> str:
    return _souhrn(b, ok) + _tokeny() + _odhad(b)


def _odhad(b: Beh) -> str:
    """After a trial: how much the rest will take of the model."""
    from .. import llm
    s = llm.spotreba()
    if not b._zbyva or not b._zbyva[1] or not s["calls"]:
        return ""
    kolik, hotovo = b._zbyva
    tisic = lambda n: f"{int(round(n / hotovo * kolik, -3)):,}".replace(",", " ")      # noqa: E731
    return f". Zbývá {kolik}, odhad na zbytek: tokenů asi {tisic(s['input'])} vstup + {tisic(s['output'])} výstup"


def _souhrn(b: Beh, ok: bool) -> str:
    if b._souhrn:
        return b._souhrn
    if not ok:
        return "selhalo: " + "; ".join(b.chyby)[:300]
    if b.polozky:
        return f"potřebuje člověka: {len(b.polozky)}"
    return "proběhlo bez chyb"


def _record(b: Beh, ok: bool, code: int) -> None:
    import json

    from .. import db
    from .. import llm
    s = llm.spotreba()
    db.migrate()
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO beh (uloha, zacatek, konec, ok, kod, souhrn, polozky, chyby, dotazu, tokenu_vstup, tokenu_vystup)
               VALUES (%s, %s, now(), %s, %s, %s, %s, %s, %s, %s, %s)""",
            (b.uloha, b.zacatek, ok, code, souhrn(b, ok), json.dumps(b.polozky, ensure_ascii=False),
             json.dumps(b.chyby, ensure_ascii=False), s["calls"], s["input"], s["output"]))
        conn.commit()
