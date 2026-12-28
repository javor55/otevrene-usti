"""Opening hours of OpenStreetMap (`opening_hours`) for one day. Only what is common is read – days, times,
„closed“, public holidays; anything else (seasons, sunrise) gives None and the page says no hours."""

import datetime as dt
import re

DNY = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
_DEN = r"(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)"
_PRAVIDLO = re.compile(rf"(?:({_DEN}(?:\s?-\s?{_DEN})?(?:\s*,\s*{_DEN}(?:\s?-\s?{_DEN})?)*)\s*:?\s*)?"
                       r"(off|closed|\d{1,2}:\d{2}\s?-\s?\d{1,2}:\d{2}(?:\s*,\s*\d{1,2}:\d{2}\s?-\s?\d{1,2}:\d{2})*)")


def velikonoce(rok: int) -> dt.date:
    a, b, c = rok % 19, rok // 100, rok % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    x = h + k - 7 * m + 114
    return dt.date(rok, x // 31, x % 31 + 1)


def svatek(d: dt.date) -> bool:
    """A public holiday of the Czech Republic."""
    v = velikonoce(d.year)
    return (d.day, d.month) in {(1, 1), (1, 5), (8, 5), (5, 7), (6, 7), (28, 9), (28, 10), (17, 11), (24, 12), (25, 12), (26, 12)} \
        or d in (v - dt.timedelta(days=2), v + dt.timedelta(days=1))


def _dny(s: str) -> tuple[set[int], bool]:
    dny, ph = set(), False
    for cast in s.split(","):
        a, _, b = (x.strip() for x in cast.partition("-"))
        if a == "PH":
            ph = True
            continue
        i, j = DNY.index(a), DNY.index(b or a)
        dny |= set(range(i, j + 1)) if i <= j else set(range(i, 7)) | set(range(j + 1))
    return dny, ph


def dnes(text: str | None, d: dt.date) -> str | None:
    """„7:00–16:00“, „zavřeno“, „nonstop“ on day `d`; None when the text doesn't say (or on a holiday it
    doesn't mention)."""
    s = " ".join((text or "").split())
    if not s:
        return None
    if s == "24/7":
        return "nonstop"
    s = re.sub(rf"(\d{{1,2}}:\d{{2}}|off|closed)\s*,\s*(?={_DEN})", r"\1; ", s)
    vysledek, mluvi_o_svatku, svatecni = "zavřeno", False, svatek(d)
    for cast in filter(None, (x.strip() for x in s.split(";"))):
        if cast in ("PH off", "PH closed"):
            mluvi_o_svatku = True
            vysledek = "zavřeno" if svatecni else vysledek
            continue
        m = _PRAVIDLO.fullmatch(cast)
        if not m:
            return None
        dny, ph = _dny(m[1]) if m[1] else (set(range(7)), False)
        mluvi_o_svatku |= ph
        if (ph and svatecni) or (d.weekday() in dny and not (svatecni and mluvi_o_svatku and not ph)):       # a later rule wins
            vysledek = "zavřeno" if m[2] in ("off", "closed") else re.sub(r"\s?-\s?", "–", re.sub(r"\b0(\d:)", r"\1", m[2])).replace(",", ", ").replace("  ", " ")
    return None if svatecni and not mluvi_o_svatku else vysledek
