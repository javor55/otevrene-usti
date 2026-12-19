"""MCP tool over the records of configured sources."""

import datetime as dt

from .. import config, obvody
from . import queries

INSTRUCTIONS = ("Zdroje dat: `zaznamy_hledej` prohledá záznamy ze všech nastavených zdrojů (úřední desky, "
                "smlouvy, akce…) podle slov bez diakritiky, druhu, zdroje a obvodu; vždy uvádějte odkaz `url` "
                "na původní zdroj.")


def zaznamy_hledej(q: str = "", druh: str | None = None, zdroj: str | None = None, obvod: str | None = None,
                   od: str | None = None, limit: int = 20) -> dict:
    """Hledá v záznamech nastavených zdrojů (nejnovější první, s `q` podle relevance).

    q: slova (bez diakritiky stačí); druh: např. oznameni, smlouva; zdroj: id zdroje (viz `zdroje`);
    obvod: id obvodu; od: datum YYYY-MM-DD; limit: nejvýš 100."""
    rows = queries.hledat(q, [zdroj] if zdroj else None, [druh] if druh else None,
                          obvody.parse(obvod), True, dt.date.fromisoformat(od) if od else None, min(limit, 100))
    zdroje = [{"id": z.id, "nazev": z.nazev, "druh": z.druh} for z in config.get().zdroje if z.zapnuto]
    return {"zdroje": zdroje,
            "zaznamy": [{k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v)
                         for k, v in r.items() if k not in ("odvozeno",)} for r in rows]}


TOOLS = [zaznamy_hledej]
