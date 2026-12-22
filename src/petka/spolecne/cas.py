"""Time as people in the town read it: `portal.casove_pasmo` (Europe/Prague by default), whatever
zone the machine, the container or the database runs in (containers run in UTC)."""

import datetime as dt
from zoneinfo import ZoneInfo

from .. import config


def pasmo() -> ZoneInfo:
    return ZoneInfo(config.get().portal.casove_pasmo)


def ted() -> dt.datetime:
    return dt.datetime.now(pasmo())


def dnes() -> dt.date:
    return ted().date()


def mistni(t: dt.datetime) -> dt.datetime:
    """`t` in the portal's zone; a time without a zone is already local."""
    return t.astimezone(pasmo()) if t.tzinfo else t.replace(tzinfo=pasmo())
