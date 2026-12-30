"""Browser notifications (Web Push) of Můj přehled: the events of petka.ulice.feed for the streets
and kinds a browser chose, each sent once.

A subscription is the browser's address at its push service and the choice; nothing else. When
it is saved (new, or the choice changed) every event it could be sent now is marked as sent, so
it hears only of what comes after. `deliver` (the `muj-prehled-push` job, every quarter of an hour by day) sends what is
new: what cannot wait (a cut that runs or starts within a day) at once, the rest in the day's first round. One message per
event, or one that sums them up when there are more than BURST. A subscription the push service answers 404/410 for is
gone (the person blocked notifications or left) and deleted.

The keys (VAPID) are made by a button in /admin/upozorneni (petka.tajne), or given in the environment: VAPID_PUBLIC_KEY
(the page passes it to the browser), VAPID_PRIVATE_KEY, VAPID_SUBJECT (who the push services can write to; the portal's URL).
"""

import datetime as dt
import json
import logging
import os
from dataclasses import dataclass
from typing import Callable

from .. import config, tajne
from ..spolecne import slova as cw
from . import feed

log = logging.getLogger(__name__)
RANO = 7                # the hour of the morning round
BURST = 3               # more new events than this at once: one message that sums them up
TTL = 24 * 3600         # a push service keeps an undelivered message this long (seconds)


# The browsers' push services: a subscription's endpoint must be on one of them, so the job never
# posts anywhere else (an endpoint is whatever a visitor sent us).
SERVICES = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
            "web.push.apple.com", "push.apple.com", "notify.windows.com")


def allowed(endpoint: str) -> bool:
    """An https URL of a known push service: no user, no port, its host one of SERVICES or under one."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(endpoint)
        port = u.port
    except ValueError:
        return False
    host = (u.hostname or "").rstrip(".").lower()
    return (u.scheme == "https" and not u.username and not u.password and port is None and len(endpoint) < 1000
            and any(host == s or host.endswith("." + s) for s in SERVICES))


@dataclass(frozen=True)
class Keys:
    public: str
    private: str
    subject: str


def nove_klice() -> dict[str, str]:
    """A new pair, as `klice` keeps it. A new pair invalidates every subscription made with the old one."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()                            # noqa: E731
    return {"vapid_public": b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)),
            "vapid_private": b64(key.private_numbers().private_value.to_bytes(32, "big"))}


def public_key() -> str | None:
    """The key the page gives the browser; None when notifications are off."""
    if tajne.klic("push") == "vypnuto":
        return None
    return os.environ.get("VAPID_PUBLIC_KEY") or tajne.klic("vapid_public")


def keys() -> Keys | None:
    pub = public_key()
    priv = os.environ.get("VAPID_PRIVATE_KEY") if os.environ.get("VAPID_PUBLIC_KEY") else tajne.klic("vapid_private")
    if not pub or not priv:
        return None
    return Keys(pub, priv, os.environ.get("VAPID_SUBJECT") or os.environ.get("PUBLIC_URL", config.get().portal.url))


def save(conn, sub: dict, obvod: str, streets: list[tuple[str, str]], kinds: list[str], src: feed.Sources,
         now: dt.datetime) -> bool:
    """Store a subscription with its choice (a new one, or the same browser's new choice) and mark
    what it could be sent now as sent. An existing one changes only for its own auth secret (which
    only that browser knows): whoever learnt an endpoint cannot redirect or rewrite it."""
    stored = conn.execute("""INSERT INTO push_subscriptions (endpoint, p256dh, auth, obvod, streets, kinds, rano)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (endpoint) DO UPDATE SET p256dh = EXCLUDED.p256dh,
                      obvod = EXCLUDED.obvod, streets = EXCLUDED.streets, kinds = EXCLUDED.kinds, updated_at = now()
                    WHERE push_subscriptions.auth = EXCLUDED.auth""",
                 (sub["endpoint"], sub["keys"]["p256dh"], sub["keys"]["auth"], obvod, [s for _, s in streets], kinds,
                  now.date() if now.hour >= RANO else None)).rowcount
    if stored:
        _mark(conn, sub["endpoint"], feed.klice(feed.events(streets, src, now, set(kinds), pripominky=True, limit=None)))
    return stored > 0


def renew(conn, old: str, old_auth: str, sub: dict) -> bool:
    """The browser renewed its subscription (pushsubscriptionchange): the same choice, a new address."""
    return conn.execute("""UPDATE push_subscriptions SET endpoint = %s, p256dh = %s, auth = %s, updated_at = now()
                           WHERE endpoint = %s AND auth = %s""",
                        (sub["endpoint"], sub["keys"]["p256dh"], sub["keys"]["auth"], old, old_auth)).rowcount > 0


def drop(conn, endpoint: str, auth: str | None = None) -> bool:
    """Delete a subscription: the visitor's (with its auth secret), or one its push service no longer knows."""
    if auth is None:
        return conn.execute("DELETE FROM push_subscriptions WHERE endpoint = %s", (endpoint,)).rowcount > 0
    return conn.execute("DELETE FROM push_subscriptions WHERE endpoint = %s AND auth = %s", (endpoint, auth)).rowcount > 0


def _mark(conn, endpoint: str, keys_: list[str]) -> None:
    if keys_:
        conn.execute("""INSERT INTO push_sent (endpoint, key) SELECT %s, unnest(%s::text[])
                        ON CONFLICT DO NOTHING""", (endpoint, keys_))


def messages(new: list[feed.Event], names: list[str], base: str, page: str) -> list[dict]:
    """What to send for the new events (newest first): each on its own, or one for all of them."""
    new = feed.k_odeslani(new)
    if len(new) > BURST:
        n = len(new)
        kde = "z celého města" if not names or any(e.kind == "mesto" for e in new) else f"v ulici {names[0]}" if len(names) == 1 else "ve vašich ulicích"
        return [{"title": f"{n} {cw.plural(n, 'novinka', 'novinky', 'novinek')} {kde}",
                 "body": "; ".join(e.title for e in new[:3]) + ("…" if len(new) > 3 else ""),
                 "url": base + page, "tag": "petka-souhrn"}]
    return [{"title": e.title, "body": e.brief or (e.text if len(e.text) <= 180 else e.text[:179].rsplit(" ", 1)[0] + "…"),
             "url": e.path if e.path.startswith("http") else base + e.path, "tag": e.key} for e in reversed(new)]


class Gone(Exception):
    """The push service no longer knows the subscription."""


def webpush_sender(k: Keys) -> Callable[[dict, dict], None]:
    """send(subscription_info, message) through pywebpush; raises Gone on 404/410."""
    import requests
    from pywebpush import WebPushException, webpush
    session = requests.Session()
    session.max_redirects = 0           # a push service answers, it does not send us elsewhere

    def send(info: dict, msg: dict) -> None:
        if not allowed(info["endpoint"]):
            raise Gone
        try:
            webpush(info, json.dumps(msg, ensure_ascii=False), vapid_private_key=k.private,
                    vapid_claims={"sub": k.subject}, ttl=TTL, timeout=10, requests_session=session)
        except WebPushException as e:
            if e.response is not None and e.response.status_code in (404, 410):
                raise Gone from e
            raise
    return send


def zkusebni(k: Keys, sub: dict, base: str, page: str) -> bool:
    """The first message, right after they were turned on: it shows that they work."""
    try:
        webpush_sender(k)(sub, {"title": "Upozornění jsou zapnutá", "body": "Takhle vám dáme vědět, když se ve vašich ulicích něco stane.",
                                "url": base + page, "tag": "petka-zapnuto"})
        return True
    except Exception as e:
        log.warning("push: první zpráva neodešla: %s", type(e).__name__)
        return False


def deliver(conn, send: Callable[[dict, dict], None], sources: Callable[[str], feed.Sources],
            names: Callable[[str], dict[str, str]], base: str, now: dt.datetime, uloz: Callable[[], None] = lambda: None) -> dict:
    """Send every subscription what is new for it; returns counts for the job's report. `uloz` commits after each one:
    a run that dies in the middle must not send the first half again."""
    out = {"subscriptions": 0, "messages": 0, "gone": 0, "failed": 0}
    src, known = {}, {}
    for s in conn.execute("SELECT * FROM push_subscriptions ORDER BY created_at").fetchall():
        out["subscriptions"] += 1
        o = s["obvod"]
        if o not in src:
            src[o], known[o] = sources(o), names(o)
        rano = now.hour >= RANO and s["rano"] != now.date()
        streets = [(known[o][slug], slug) for slug in s["streets"] if slug in known[o]]
        evs = feed.events(streets, src[o], now, set(s["kinds"]), pripominky=True, limit=None)
        sent = {r["key"] for r in conn.execute("SELECT key FROM push_sent WHERE endpoint = %s", (s["endpoint"],))}
        new = [e for e in evs if not sent & {e.key, *e.also} and (rano or e.now)]
        if not new:
            if rano:
                conn.execute("UPDATE push_subscriptions SET rano = %s WHERE endpoint = %s", (now.date(), s["endpoint"]))
                uloz()
            continue
        page = "/muj-prehled?ulice=" + ",".join(s["streets"])
        info = {"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}}
        try:
            for m in messages(new, [n for n, _ in streets], base, page):
                send(info, m)
                out["messages"] += 1
        except Gone:
            drop(conn, s["endpoint"])
            uloz()
            out["gone"] += 1
            continue
        except Exception as e:      # one browser's push service failing is not the others' business
            # the endpoint is the browser's secret address and an error may quote it: the host only
            from urllib.parse import urlsplit
            log.warning("push via %s failed: %s %s", urlsplit(s["endpoint"]).hostname, type(e).__name__,
                        getattr(getattr(e, "response", None), "status_code", ""))
            out["failed"] += 1
            continue
        _mark(conn, s["endpoint"], feed.klice(new))
        conn.execute("UPDATE push_subscriptions SET sent_at = now(), rano = coalesce(%s, rano) WHERE endpoint = %s", (now.date() if rano else None, s["endpoint"]))
        uloz()
    conn.execute("DELETE FROM push_sent WHERE at < %s", (now - dt.timedelta(days=feed.WINDOW + 7),))
    uloz()
    return out
