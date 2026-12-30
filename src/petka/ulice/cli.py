"""Commands of the street pages (`petka ulice-…`)."""

import json

from ..section import Command


def update(a) -> int:
    """Fetch every street of the town from RÚIAN into ruian_cache (only those missing), and the
    obvody's polygons, so each obvod knows all its streets (petka.ulice.streets)."""
    import psycopg
    from psycopg.rows import dict_row

    from .. import db, obvody
    from ..spolecne.ruian import Ruian
    from . import streets
    with psycopg.connect(db.URL, autocommit=True, row_factory=dict_row) as conn:
        r = Ruian(conn)
        r.prefetch(kod for kod, _ in r.streets())
        r.obvody()
        r.parts()
        fetched = r.cache.fetched
    streets._cache.clear()
    print(json.dumps({"fetched": fetched, "streets": {o: len(streets.streets(o)) for o in obvody.BY_ID}},
                     ensure_ascii=False))
    return 0


TICHO = (21, 7)         # nothing is sent between these hours, whatever the schedule says


def _denni_doba(now) -> bool:
    return TICHO[1] <= now.hour < TICHO[0]


def _jmena(obvod: str) -> dict[str, str]:
    from . import streets
    return {s.slug: s.name for s in streets.streets(obvod).values()}


def _posilej(uloha: str, krok: str, run) -> int:
    from .. import jobs as runner
    report = runner.run(uloha, krok, lambda conn, client: [runner.Unit((krok,), krok, run)])
    print(json.dumps(report, ensure_ascii=False, default=str))
    return 1 if report["failures"] else 0


def _nic(proc: str) -> int:
    print(json.dumps({"skipped": proc, "failures": []}, ensure_ascii=False))
    return 0


def push(a) -> int:
    """Send the browser notifications of Můj přehled (petka.ulice.push): what is new since the last run."""
    import datetime as dt

    from . import feed, push as p
    from .web import _origin
    now, k = dt.datetime.now(feed.TZ), p.keys()
    if k is None:
        return _nic("upozornění v prohlížeči jsou vypnutá (/admin/upozorneni)")
    if not _denni_doba(now):
        return _nic("v noci se neposílá")
    send = p.webpush_sender(k)
    return _posilej("muj-prehled-push", "push", lambda conn, client: p.deliver(conn, send, feed.sources, _jmena, _origin(), now, conn.commit))


def email(a) -> int:
    """Send the morning e-mail of Můj přehled (petka.ulice.odbery) to those who have something new."""
    import datetime as dt

    from .. import posta
    from . import feed, odbery
    from .web import _origin
    now = dt.datetime.now(feed.TZ)
    if not posta.zapnuto():
        return _nic("e-maily jsou vypnuté (/admin/upozorneni)")
    if not _denni_doba(now):
        return _nic("v noci se neposílá")

    def run(conn, client):
        with posta.Schranka() as schranka:
            return odbery.rozesli(conn, schranka.posli, feed.sources, _jmena, _origin(), now, conn.commit)
    return _posilej("muj-prehled-email", "email", run)


def vapid(a) -> int:
    """New VAPID keys for `.env`; the button in /admin/upozorneni makes them without it."""
    from .push import nove_klice
    k = nove_klice()
    print(f"VAPID_PUBLIC_KEY={k['vapid_public']}\nVAPID_PRIVATE_KEY={k['vapid_private']}")
    return 0


COMMANDS = [
    Command("muj-prehled-push", "pošle upozornění do prohlížečů: co je od minula nového v ulicích, které si lidé vybrali", push),
    Command("muj-prehled-email", "pošle ranní souhrn e-mailem těm, pro které je v jejich ulicích něco nového", email),
    Command("muj-prehled-vapid", "vypíše nový pár klíčů VAPID pro upozornění v prohlížeči", vapid),
    Command("ulice-update", "stáhne ulice města z RÚIAN, jen co chybí", update),
]
