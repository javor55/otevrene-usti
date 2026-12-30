"""What the portal keeps for itself in the database: keys it made (`klice`, they go with a backup) and passwords the
administrator typed (`tajne`, they don't). A value in the environment always wins, so a server run from `.env` stays as it is.
Read at most once a minute; a missing database means „nothing set“, the pages must not fail on it."""

import logging
import os
import time

from . import db

log = logging.getLogger(__name__)
_pamet: dict[tuple[str, str], tuple[float, str | None]] = {}
PLATI = 60


def _cti(tabulka: str, nazev: str) -> str | None:
    klic = (tabulka, nazev)
    if (hit := _pamet.get(klic)) and time.monotonic() - hit[0] < PLATI:
        return hit[1]
    try:
        with db.pool().connection() as conn:
            r = conn.execute(f"SELECT hodnota FROM {tabulka} WHERE nazev = %s", (nazev,)).fetchone()
        v = r["hodnota"] if r else None
    except Exception:
        log.warning("%s z databáze nejde přečíst", tabulka)
        v = None
    _pamet[klic] = (time.monotonic(), v)
    return v


def klic(nazev: str) -> str | None:
    return _cti("klice", nazev)


def heslo(nazev: str) -> str | None:
    """A password: the environment's (`SMTP_HESLO`), else the one typed in the administration."""
    return os.environ.get(nazev.upper()) or _cti("tajne", nazev)


def uloz_klice(hodnoty: dict[str, str]) -> None:
    """New keys; one that exists stays (two clicks at once must not make two pairs)."""
    with db.pool().connection() as conn:
        for k, v in hodnoty.items():
            conn.execute("INSERT INTO klice (nazev, hodnota) VALUES (%s, %s) ON CONFLICT DO NOTHING", (k, v))
    _pamet.clear()


def prepni(nazev: str, v: str) -> None:
    with db.pool().connection() as conn:
        conn.execute("INSERT INTO klice (nazev, hodnota) VALUES (%s, %s) ON CONFLICT (nazev) DO UPDATE SET hodnota = EXCLUDED.hodnota, kdy = now()", (nazev, v))
    _pamet.clear()


def uloz_heslo(nazev: str, v: str, kdo: str) -> None:
    with db.pool().connection() as conn:
        conn.execute("""INSERT INTO tajne (nazev, hodnota, kdo) VALUES (%s, %s, %s)
                        ON CONFLICT (nazev) DO UPDATE SET hodnota = EXCLUDED.hodnota, kdo = EXCLUDED.kdo, kdy = now()""", (nazev, v, kdo))
    _pamet.clear()
