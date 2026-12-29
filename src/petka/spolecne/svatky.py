"""Public holidays of the Czech Republic (zákon č. 245/2000 Sb.), computed for any year."""

import datetime as dt
from functools import lru_cache

PEVNE = {(1, 1): "Nový rok, Den obnovy samostatného českého státu", (1, 5): "Svátek práce", (8, 5): "Den vítězství",
         (5, 7): "Den slovanských věrozvěstů Cyrila a Metoděje", (6, 7): "Den upálení mistra Jana Husa", (28, 9): "Den české státnosti",
         (28, 10): "Den vzniku samostatného československého státu", (17, 11): "Den boje za svobodu a demokracii a Mezinárodní den studentstva",
         (24, 12): "Štědrý den", (25, 12): "1. svátek vánoční", (26, 12): "2. svátek vánoční"}


def velikonoce(rok: int) -> dt.date:
    a, b, c = rok % 19, rok // 100, rok % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    x = h + k - 7 * m + 114
    return dt.date(rok, x // 31, x % 31 + 1)


@lru_cache(maxsize=32)
def svatky(rok: int) -> dict[dt.date, str]:
    v = velikonoce(rok)
    return dict(sorted({**{dt.date(rok, m, d): n for (d, m), n in PEVNE.items()},
                        v - dt.timedelta(days=2): "Velký pátek", v + dt.timedelta(days=1): "Velikonoční pondělí"}.items()))


def svatek(d: dt.date) -> bool:
    return d in svatky(d.year)
