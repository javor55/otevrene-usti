"""Czech words for the pages: plurals, dates, weekdays, months and the cases of a street's name.
Pure. Templates get the TEMPLATE_GLOBALS and TEMPLATE_FILTERS below (web/render.py)."""

import datetime as dt
import re
import unicodedata

WEEKDAY = ["pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle"]
WD = ["po", "út", "st", "čt", "pá", "so", "ne"]
ON_DAY = ["v pondělí", "v úterý", "ve středu", "ve čtvrtek", "v pátek", "v sobotu", "v neděli"]
MONTH = ["Leden", "Únor", "Březen", "Duben", "Květen", "Červen", "Červenec", "Srpen", "Září", "Říjen",
         "Listopad", "Prosinec"]
MONTH_GEN = ["ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října",
             "listopadu", "prosince"]
PREPOSITIONS = {"k", "ke", "na", "v", "ve", "u", "pod", "za", "nad", "pred", "mezi", "do", "po", "pri"}
NB = "\xa0"


def fold(s: str) -> str:
    """Without diacritics, lowercase."""
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def bez_formy(s: str | None) -> str | None:
    """The name of an organisation without its legal form: „Činoherní studio …, příspěvková organizace“."""
    return re.sub(r",?\s+(příspěvková organizace|p\.\s?o\.|z\.\s?s\.|z\.\s?ú\.|o\.\s?p\.\s?s\.|s\.\s?r\.\s?o\.|a\.\s?s\.|spolek)(?=$|[\s)])", "", s).strip() if s else None


def plural(n: int, one: str, few: str, many: str) -> str:
    """Czech plural: 1 ulice, 2–4 ulice, 5+ ulic (0 counts as many)."""
    return one if n == 1 else few if 2 <= n <= 4 else many


def dm(d: dt.date) -> str:
    return f"{d.day}. {d.month}."


def dmy(d: dt.date) -> str:
    """'9. prosince 2026'."""
    return f"{d.day}. {MONTH_GEN[d.month - 1]} {d.year}"


def until(d: dt.date, today: dt.date) -> str:
    n = (d - today).days
    return "dnes" if n == 0 else "zítra" if n == 1 else f"za {n} {plural(n, 'den', 'dny', 'dní')}"


def genitive(name: str) -> str:
    """'Wolkerova' -> 'Wolkerovy', 'Sokolovská' -> 'Sokolovské'; a name that is already in the
    genitive ('Josefa Ressla', 'Gorkého', 'Čs. armády') stays; one that can't be declined
    simply ('K Barvírně', 'Na Záboří') gets 'ulice'."""
    words = name.split()
    first = fold(words[0]).rstrip(".")
    if first in PREPOSITIONS:
        return f"ulice {name}"
    if len(words) == 2 and fold(words[1]) == "trida" and words[0].endswith("a"):
        return f"{words[0][:-1]}y třídy"
    if len(words) > 1 or name.endswith(("ého", "ho", "ů", "ých")):
        return name
    if name.endswith("ova"):
        return name[:-1] + "y"
    if name.endswith("á"):
        return name[:-1] + "é"
    return f"ulice {name}"


def _simple(name: str) -> bool:
    """A one-word adjective name we decline ('Wolkerova', 'Sokolovská'); the rest get 'ulice'."""
    return " " not in name and name.endswith(("ova", "á"))


def accusative(name: str) -> str:
    """'Wolkerova' -> 'Wolkerovu', 'Sokolovská' -> 'Sokolovskou', else 'ulici Josefa Ressla'."""
    if not _simple(name):
        return f"ulici {name}"
    return name[:-1] + ("u" if name.endswith("ova") else "ou")


def locative(name: str) -> str:
    """With its preposition: 'v Jiránkově', 've Wolkerově', 'v Sokolovské', else 'v ulici
    Josefa Ressla'."""
    if not _simple(name):
        return f"v ulici {name}"
    word = name[:-1] + ("ě" if name.endswith("ova") else "é")
    return ("ve " if fold(name[0]) in "vfw" else "v ") + word


def velikost(n: int) -> str:
    """A file's size for people: „840 B“, „12 kB“, „3,4 MB“."""
    if n < 1000:
        return f"{n} B"
    return f"{round(n / 1000)} kB" if n < 1_000_000 else f"{n / 1_000_000:.1f} MB".replace(".", ",")


TEMPLATE_GLOBALS = {"cl_plural": plural, "cl_until": until}
TEMPLATE_FILTERS = {"domena": lambda u: re.sub(r"^https?://(www\.)?([^/?#]*).*$", r"\2", u or ""), "cl_dm": dm, "velikost": velikost, "cl_wd": lambda d: WD[d.weekday()], "cl_weekday": lambda d: WEEKDAY[d.weekday()],
                    "cl_on": lambda d: ON_DAY[d.weekday()], "cl_month": lambda m: MONTH[m - 1],
                    "cl_cap1": lambda s: s[:1].upper() + s[1:], "cl_dmy": dmy}
