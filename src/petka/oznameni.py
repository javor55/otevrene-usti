"""A message of the administrator on every page („Web města má výpadek…“) with the last day it is shown
(docs/ZLEPSENI.md, 36).

A file in DATA_DIR, not the configuration (that needs the web to start again) nor the database (when
that is down, there may be something to say). It is part of the backup like the rest of the data."""

import datetime as dt
import json
import logging
import os
import re
from pathlib import Path

from .spolecne import cas

log = logging.getLogger(__name__)
SOUBOR = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[2] / "data") / "oznameni.json"
DELKA = 300
NEJDELE = 60                    # days: a message nobody takes down must not stay for ever
_pamet: tuple[int, dict | None] = (-1, None)


class Chyba(ValueError):
    pass


def _nacti() -> dict | None:
    global _pamet
    try:
        zmena = SOUBOR.stat().st_mtime_ns
    except OSError:
        return None
    if _pamet[0] != zmena:
        try:
            d = json.loads(SOUBOR.read_text(encoding="utf-8"))
            d["do"] = dt.date.fromisoformat(d["do"])
        except (OSError, ValueError, KeyError, TypeError):
            log.exception("oznámení na webu nejde přečíst")
            d = None
        _pamet = (zmena, d)
    return _pamet[1]


def aktualni(dnes: dt.date | None = None) -> dict | None:
    """The message to show today: {text, odkaz, do}, or None."""
    d = _nacti()
    return d if d and d["do"] >= (dnes or cas.dnes()) else None


def uloz(text: str, odkaz: str, do: str, kdo: str, dnes: dt.date | None = None) -> None:
    dnes = dnes or cas.dnes()
    text, odkaz = " ".join(text.split()), odkaz.strip()
    if not text:
        raise Chyba("Napište, co má na webu být.")
    if len(text) > DELKA:
        raise Chyba(f"Oznámení je delší než {DELKA} znaků.")
    if odkaz and not re.fullmatch(r"(https?://[^\s/]+(/\S*)?|/(?!/)\S*)", odkaz):
        raise Chyba("Odkaz musí začínat https:// nebo / (stránka portálu).")
    try:
        den = dt.date.fromisoformat(do)
    except ValueError:
        raise Chyba("Vyberte poslední den, kdy se má oznámení ukazovat.") from None
    if not dnes <= den <= dnes + dt.timedelta(days=NEJDELE):
        raise Chyba(f"Poslední den musí být od dneška nejvýš za {NEJDELE} dní.")
    SOUBOR.parent.mkdir(parents=True, exist_ok=True)
    tmp = SOUBOR.with_suffix(".tmp")
    tmp.write_text(json.dumps({"text": text, "odkaz": odkaz or None, "do": den.isoformat(), "kdo": kdo,
                               "kdy": cas.ted().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(SOUBOR)


def smaz() -> None:
    SOUBOR.unlink(missing_ok=True)
