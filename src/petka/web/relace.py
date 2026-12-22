"""Signing in to the administration: sessions kept by the server and a limit on wrong attempts.

A session is a random value in the cookie; the database keeps only its HMAC keyed with
`ADMIN_TOKEN` (`admin_relace`). So signing out really ends it, it ends by itself after `TRVANI`
whatever the browser does, a copy of the database signs nobody in, and changing the token ends
all sessions at once.

Attempts are counted in memory (the web is one process; the addresses are written nowhere) and a
refused attempt answers at once, so guessing never holds a thread that pages need.
"""

import hashlib
import hmac
import ipaddress
import math
import secrets
import threading
import time
from collections import deque

from .. import db

TRVANI = 12 * 3600          # seconds from the sign-in


def _otisk(token: str, cookie: str) -> str:
    return hmac.new(token.encode(), b"petka-admin-relace:" + cookie.encode(), hashlib.sha256).hexdigest()


def zaloz(token: str, jmeno: str | None = None) -> str:
    """A new session; returns the cookie's value."""
    cookie = secrets.token_urlsafe(32)
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM admin_relace WHERE vyprsi <= now()")
        conn.execute("INSERT INTO admin_relace (otisk, jmeno, vyprsi) VALUES (%s, %s, now() + make_interval(secs => %s))",
                     (_otisk(token, cookie), jmeno, TRVANI))
    return cookie


def najdi(token: str, cookie: str) -> dict | None:
    """The valid session of a cookie (`jmeno`), or None."""
    with db.pool().connection() as conn:
        return conn.execute("UPDATE admin_relace SET naposledy = now() WHERE otisk = %s AND vyprsi > now() "
                            "RETURNING jmeno", (_otisk(token, cookie),)).fetchone()


def zrus(token: str, cookie: str) -> None:
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM admin_relace WHERE otisk = %s", (_otisk(token, cookie),))


def _adresa(host: str | None) -> str:
    """What counts as one visitor: an IPv4 address, an IPv6 /64 (one connection has all of it)."""
    try:
        ip = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return host or "?"
    if ip.version == 6:
        return str(ip.ipv4_mapped) if ip.ipv4_mapped else str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class Pokusy:
    """At most `na_adresu` wrong attempts per address and `celkem` from everybody within `okno` seconds.

    The total stops guessing from many addresses; reaching it also keeps the administrator from
    signing in for a while (a session already open goes on, a restart of the web clears it)."""

    def __init__(self, na_adresu: int = 5, celkem: int = 100, okno: int = 15 * 60, cas=time.monotonic):
        self.na_adresu, self.celkem, self.okno, self.cas = na_adresu, celkem, okno, cas
        self._zamek = threading.Lock()
        self._pokusy: deque[tuple[float, str]] = deque()      # never longer than `celkem`

    def zkus(self, host: str | None) -> int:
        """0 = go on and compare the token; the attempt is counted right away, so parallel ones
        can't slip through. Otherwise the seconds to wait."""
        kdo = _adresa(host)
        with self._zamek:
            ted = self.cas()
            while self._pokusy and self._pokusy[0][0] <= ted - self.okno:
                self._pokusy.popleft()
            jeho = [t for t, a in self._pokusy if a == kdo]
            brani = []                          # the attempts whose expiry lets the next one through
            if len(jeho) >= self.na_adresu:
                brani.append(jeho[-self.na_adresu])
            if len(self._pokusy) >= self.celkem:
                brani.append(self._pokusy[-self.celkem][0])
            if brani:
                return max(1, math.ceil(max(brani) + self.okno - ted))
            self._pokusy.append((ted, kdo))
            return 0

    def uspech(self, host: str | None) -> None:
        """The right token: the address starts from zero."""
        kdo = _adresa(host)
        with self._zamek:
            self._pokusy = deque(p for p in self._pokusy if p[1] != kdo)


pokusy = Pokusy()
