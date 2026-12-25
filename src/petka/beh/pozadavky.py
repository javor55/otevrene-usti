"""Runs asked for in the administration („Spustit teď“, /admin/ulohy).

The web writes a request, the scheduler takes it over and starts the task as its own process like
any other run. The takeover is one UPDATE, so two schedulers never start the same request; a task
that is running is left waiting until it ends. A request nobody took over in `PLATNOST` is void:
a scheduler switched on the next day must not run yesterday's click. A request with `od` is the
portal's own: a run that ended because the language model's service was down continues then.
"""

import datetime as dt

from .. import db

PLATNOST = dt.timedelta(hours=1)


def pridat(uloha: str, kdo: str | None = None) -> bool:
    """False = the task already waits. A run planned for later (`navazat`) starts now instead."""
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM beh_pozadavky WHERE (prevzato IS NULL AND (vytvoreno < now() - %s OR (uloha = %s AND od IS NOT NULL))) "
                     "OR vytvoreno < now() - interval '90 days'", (PLATNOST, uloha))
        return conn.execute("INSERT INTO beh_pozadavky (uloha, kdo) VALUES (%s, %s) "
                            "ON CONFLICT (uloha) WHERE prevzato IS NULL DO NOTHING RETURNING id",
                            (uloha, kdo)).fetchone() is not None


def navazat(uloha: str, za: dt.timedelta) -> None:
    """Run the task again after `za`, by itself; a request that waits already is enough."""
    with db.connect() as conn:
        conn.execute("DELETE FROM beh_pozadavky WHERE uloha = %s AND prevzato IS NULL AND od IS NOT NULL", (uloha,))
        conn.execute("INSERT INTO beh_pozadavky (uloha, od) VALUES (%s, now() + %s) "
                     "ON CONFLICT (uloha) WHERE prevzato IS NULL DO NOTHING", (uloha, za))
        conn.commit()


def zrusit(conn, uloha: str) -> None:
    """Forget the runs that wait: the task was paused."""
    conn.execute("DELETE FROM beh_pozadavky WHERE uloha = %s AND prevzato IS NULL", (uloha,))


def prevzit(conn, ulohy: list[str]) -> list[str]:
    """Take over the waiting requests for `ulohy`: the names to start now."""
    if not ulohy:
        return []
    rows = conn.execute("UPDATE beh_pozadavky SET prevzato = now() WHERE prevzato IS NULL AND uloha = ANY(%s) "
                        "AND (od <= now() OR (od IS NULL AND vytvoreno > now() - %s)) RETURNING uloha",
                        (ulohy, PLATNOST)).fetchall()
    conn.commit()
    return [r["uloha"] for r in rows]


def posledni(conn) -> dict[str, dict]:
    """{task: its newest valid request}."""
    rows = conn.execute("SELECT DISTINCT ON (uloha) uloha, kdo, vytvoreno, prevzato, od FROM beh_pozadavky "
                        "WHERE prevzato IS NOT NULL OR od IS NOT NULL OR vytvoreno > now() - %s ORDER BY uloha, id DESC", (PLATNOST,))
    return {r["uloha"]: dict(r) for r in rows.fetchall()}
