"""Cron expressions of the portal's tasks and sources (`rozvrh`), read without a dependency.

Five fields as in crontab: minute, hour, day of month, month, day of
week. Each field is `*`, a number, a range `a-b`, a step `*/n` or `a-b/n`, or a list of these
separated by commas; months and days of week also by name (`jan`, `mon`), Sunday is 0 or 7.
As in cron, when both the day of month and the day of week are restricted, a day matching
either one runs. Times are local (`portal.casove_pasmo`, Europe/Prague by default).
"""

import datetime as dt
import functools
from dataclasses import dataclass

_NAMES = {
    3: {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)},
    4: {d: i for i, d in enumerate("sun mon tue wed thu fri sat".split())},
}
_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
_FIELDS = ["minuta", "hodina", "den v měsíci", "měsíc", "den v týdnu"]


class CronError(ValueError):
    pass


def _value(text: str, i: int) -> int:
    t = text.lower()
    if t in _NAMES.get(i, {}):
        return _NAMES[i][t]
    if not t.isdigit():
        raise CronError(f"{_FIELDS[i]}: „{text}“ není číslo")
    v = int(t)
    lo, hi = _RANGES[i]
    if not lo <= v <= hi:
        raise CronError(f"{_FIELDS[i]}: {v} je mimo {lo}–{hi}")
    return v


def _field(text: str, i: int) -> frozenset[int]:
    lo, hi = _RANGES[i]
    out: set[int] = set()
    for part in text.split(","):
        if not part:
            raise CronError(f"{_FIELDS[i]}: prázdná položka seznamu")
        base, _, step = part.partition("/")
        if step:
            if not step.isdigit() or int(step) == 0:
                raise CronError(f"{_FIELDS[i]}: krok „{step}“ musí být kladné číslo")
        if base == "*":
            a, b = lo, hi
        elif "-" in base:
            a, b = (_value(x, i) for x in base.split("-", 1))
            if a > b:
                raise CronError(f"{_FIELDS[i]}: rozsah {a}-{b} jde pozpátku")
        else:
            a = _value(base, i)
            b = hi if step else a
        out.update(range(a, b + 1, int(step) if step else 1))
    if i == 4 and 7 in out:
        out = (out - {7}) | {0}
    return frozenset(out)


@dataclass(frozen=True)
class Cron:
    text: str
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]      # 0 = Sunday
    any_day: bool                 # day of month is `*`
    any_weekday: bool             # day of week is `*`

    def matches(self, t: dt.datetime) -> bool:
        return (t.minute in self.minutes and t.hour in self.hours and t.month in self.months
                and self._day(t))

    def next(self, after: dt.datetime) -> dt.datetime:
        """The first minute strictly after `after` that matches (same tzinfo as `after`)."""
        t = after.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
        limit = t.year + 9                     # Feb 29 on a given weekday can be years away
        while t.year < limit:
            if t.month not in self.months:
                t = (t.replace(day=28) + dt.timedelta(days=4)).replace(day=1, hour=0, minute=0)
            elif not self._day(t):
                t = (t + dt.timedelta(days=1)).replace(hour=0, minute=0)
            elif t.hour not in self.hours:
                t = (t + dt.timedelta(hours=1)).replace(minute=0)
            elif t.minute not in self.minutes:
                t += dt.timedelta(minutes=1)
            else:
                return t
        raise CronError(f"„{self.text}“ nikdy nenastane")

    def _day(self, t: dt.datetime) -> bool:
        dom = t.day in self.days
        dow = (t.isoweekday() % 7) in self.weekdays
        if self.any_day or self.any_weekday:
            return dom and dow
        return dom or dow

    def max_gap(self, start: dt.datetime | None = None) -> dt.timedelta:
        """The longest time between two runs over a year from `start` (for the watchdog)."""
        return _max_gap(self, start or dt.datetime(2026, 1, 1))


@functools.lru_cache(maxsize=256)
def _max_gap(c: Cron, start: dt.datetime) -> dt.timedelta:
    """Every day that runs runs at the same times, so it is the longest gap within one day or between the
    last run of a day and the first of the next. (Going run by run took seconds for „every 10 minutes“,
    in every process of the portal and on every /zdroje.)"""
    t = c.next(start)
    end = t + dt.timedelta(days=366)
    times = sorted(dt.timedelta(hours=h, minutes=m) for h in c.hours for m in c.minutes)
    gap = max((b - a for a, b in zip(times, times[1:])), default=dt.timedelta(0))
    while t < end:
        last = t.replace(hour=0, minute=0) + times[-1]
        t = c.next(last)
        gap = max(gap, t - last)
    return gap


def parse(text: str) -> Cron:
    parts = text.split()
    if len(parts) != 5:
        raise CronError(f"„{text}“: cron má 5 polí (minuta hodina den měsíc den-v-týdnu), ne {len(parts)}")
    f = [_field(p, i) for i, p in enumerate(parts)]
    c = Cron(text, *f, any_day=parts[2] == "*", any_weekday=parts[4] == "*")
    c.next(dt.datetime(2026, 1, 1))     # "30 * 31 2 *" never happens: say so now
    return c


def check(text: str | None) -> str | None:
    """A pydantic validator's body: the text if it parses, CronError (a ValueError) if not."""
    if text is not None:
        parse(text)
    return text
