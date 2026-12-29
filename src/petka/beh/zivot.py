"""What a running task is doing, for /admin/ulohy: its log, how far it is, and a way to stop it.

The scheduler and the web are two containers with one data directory, so this goes through files in
`DATA_DIR/behy/`:

    <úloha>/<start>.log     what the run wrote (logging and prints), the last KEEP runs
    <úloha>/stav.json       the running run: start, log, progress; rewritten every few seconds, so
                            an old one means the run is gone (a killed container leaves it behind)
    <úloha>/zastavit        a person asked for the end; the run sees it and ends itself
    model.json              the language model's service is down, and since when

Values of secrets from the environment never get into a log. Anything wrong with the files is only
logged: a task must run even with a full disk.
"""

import datetime as dt
import json
import logging
import os
import re
import signal
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..spolecne import cas

log = logging.getLogger(__name__)

SLOZKA = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[3] / "data") / "behy"
KEEP = 10                       # logs kept per task
MAX_LOG = 3_000_000             # bytes; a longer log keeps its newest part (and one older file)
TEP = 3                         # seconds between two writes of stav.json
ZIVY = 45                       # seconds without a write: the run is gone
_LOG = re.compile(r"\d{8}T\d{6}\.log")
_ULOHA = re.compile(r"[a-z0-9][a-z0-9_-]*")
_TAJNE = re.compile(r"KEY|TOKEN|PASSWORD|SECRET|DSN|HESLO|DATABASE_URL", re.I)


class Zastaveno(SystemExit):
    """The run was asked to end; a SystemExit, so that „except Exception“ in a job lets it through."""


def _slozka(uloha: str) -> Path:
    if not _ULOHA.fullmatch(uloha):
        raise ValueError(uloha)
    return SLOZKA / uloha


def _tajemstvi() -> list[str]:
    return sorted({v for k, v in os.environ.items() if _TAJNE.search(k) and len(v) >= 8}, key=len, reverse=True)


# --- the running side ------------------------------------------------------------------------

class _Radek(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        return f"{dt.datetime.fromtimestamp(record.created, cas.pasmo()):%H:%M:%S}"      # the town's time, not the server's


class _Soubor(RotatingFileHandler):
    """The run's log file; takes log records and plain text, without secrets."""
    def __init__(self, path: Path):
        super().__init__(path, maxBytes=MAX_LOG, backupCount=1, encoding="utf-8")
        self.setFormatter(_Radek("%(asctime)s %(levelname)s %(message)s"))
        self.tajne = _tajemstvi()

    def format(self, record):
        text = super().format(record)
        for t in self.tajne:
            text = text.replace(t, "•••")
        return text

    def handleError(self, record):          # a full disk: the run goes on without its log
        pass


class _Tee:
    """stdout or stderr that also goes to the log (jobs print their reports)."""
    def __init__(self, stream, soubor: _Soubor):
        self._stream, self._soubor, self._zbytek = stream, soubor, ""

    def write(self, text: str) -> int:
        self._stream.write(text)
        *radky, self._zbytek = (self._zbytek + text).split("\n")
        for r in radky:
            if r.strip():
                self._soubor.handle(logging.LogRecord("vystup", logging.INFO, "", 0, "%s", (r,), None))
        return len(text)

    def __getattr__(self, name):
        return getattr(self._stream, name)


class Zivot:
    """Around one run (`petka beh`): `start()`, then `konec()`; `postup` is what the task says."""
    def __init__(self, uloha: str, zacatek: dt.datetime, postup=lambda: None):
        self.dir, self.zacatek, self.postup = _slozka(uloha), zacatek, postup
        self.soubor: _Soubor | None = None
        self.duvod: str | None = None            # why the run was asked to end
        self.clovekem = False
        self._konec = threading.Event()
        self._vlakno: threading.Thread | None = None
        self._puvodni = None

    def start(self) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.dir / "zastavit").unlink(missing_ok=True)
            self.nazev = f"{self.zacatek:%Y%m%dT%H%M%S}.log"
            self.soubor = _Soubor(self.dir / self.nazev)
            logging.getLogger().addHandler(self.soubor)
            self._std = sys.stdout, sys.stderr
            sys.stdout, sys.stderr = _Tee(sys.stdout, self.soubor), _Tee(sys.stderr, self.soubor)
            self._uklid()
            self._zapis()
            log.info("začátek %s", self.dir.name)
        except OSError:
            log.warning("průběh běhu nejde zapisovat do %s", self.dir, exc_info=True)
        if threading.current_thread() is threading.main_thread():
            self._puvodni = signal.signal(signal.SIGTERM, self._sigterm)
        self._vlakno = threading.Thread(target=self._tep, daemon=True, name="beh-tep")
        self._vlakno.start()

    def _sigterm(self, *_):
        if self.duvod is None:                   # only once: the end itself must not be interrupted
            self.clovekem = (self.dir / "zastavit").exists()
            self.duvod = "zastaveno z administrace" if self.clovekem else "přerušeno vypnutím plánovače"
            raise Zastaveno(143)

    def _tep(self) -> None:
        while not self._konec.wait(TEP):
            try:
                self._zapis()
                if (self.dir / "zastavit").exists() and self.duvod is None:
                    os.kill(os.getpid(), signal.SIGTERM)
            except OSError:
                pass

    def _zapis(self) -> None:
        _json(self.dir / "stav.json", {"zacatek": self.zacatek.isoformat(), "log": self.nazev, "postup": self.postup()})

    def _uklid(self) -> None:
        for f in sorted((f for f in self.dir.iterdir() if _LOG.fullmatch(f.name)), reverse=True)[KEEP:]:
            f.unlink(missing_ok=True)
            f.with_name(f.name + ".1").unlink(missing_ok=True)

    def konec(self) -> None:
        self._konec.set()
        if self._vlakno:
            self._vlakno.join(5)             # a beat just being written would bring the state back
        if self._puvodni is not None:
            signal.signal(signal.SIGTERM, self._puvodni)
        if self.soubor:
            sys.stdout, sys.stderr = self._std
            logging.getLogger().removeHandler(self.soubor)
            self.soubor.close()
        for name in ("stav.json", "zastavit"):
            try:
                (self.dir / name).unlink(missing_ok=True)
            except OSError:
                pass


def _json(p: Path, data: dict) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


# --- the watching side -------------------------------------------------------------------------

def bezi(uloha: str) -> dict | None:
    """The running run of a task: {zacatek, log, postup}, None when none runs."""
    p = _slozka(uloha) / "stav.json"
    try:
        if time.time() - p.stat().st_mtime > ZIVY:
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {**d, "zacatek": dt.datetime.fromisoformat(d["zacatek"]), "zastavuje": (p.parent / "zastavit").exists()}


def bezici() -> list[str]:
    """The names of the tasks that run."""
    try:
        return sorted(d.name for d in SLOZKA.iterdir() if d.is_dir() and _ULOHA.fullmatch(d.name) and bezi(d.name))
    except OSError:
        return []


def zastavit(uloha: str) -> bool:
    """Ask a running task to end (within seconds); False when it doesn't run."""
    if not bezi(uloha):
        return False
    (_slozka(uloha) / "zastavit").touch()
    return True


def logy(uloha: str) -> list[dict]:
    """The kept logs, newest first: {nazev, zacatek}."""
    try:
        names = sorted((f.name for f in _slozka(uloha).iterdir() if _LOG.fullmatch(f.name)), reverse=True)
    except OSError:
        return []
    return [{"nazev": n, "zacatek": dt.datetime.strptime(n[:15], "%Y%m%dT%H%M%S").replace(tzinfo=dt.UTC)} for n in names]


def text(uloha: str, nazev: str, bytu: int | None = 60_000) -> str | None:
    """The end of a log (`bytu`; None = all that is kept), None when there is no such log."""
    if not _LOG.fullmatch(nazev):
        return None
    p = _slozka(uloha) / nazev
    try:
        data = p.read_bytes()
        starsi = p.with_name(nazev + ".1")
        if (bytu is None or len(data) < bytu) and starsi.exists():
            data = starsi.read_bytes() + data
    except OSError:
        return None
    if bytu is not None and len(data) > bytu:
        data = data[-bytu:].split(b"\n", 1)[-1]
    return data.decode("utf-8", "replace")


# --- the language model's service -----------------------------------------------------------------

def model_nejede(duvod: str) -> None:
    """The service refused or doesn't answer; the first time is kept until it answers again."""
    ted = dt.datetime.now(dt.UTC).isoformat()
    try:
        SLOZKA.mkdir(parents=True, exist_ok=True)
        _json(SLOZKA / "model.json", {"duvod": duvod, "od": (model_vypadek() or {}).get("od") or ted, "kdy": ted})
    except OSError:
        log.warning("výpadek modelu nejde zapsat", exc_info=True)


def model_jede() -> None:
    try:
        (SLOZKA / "model.json").unlink(missing_ok=True)
    except OSError:
        pass


def model_vypadek() -> dict | None:
    try:
        return json.loads((SLOZKA / "model.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
