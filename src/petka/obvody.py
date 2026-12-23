"""The obvody: the town's městské obvody, the units the portal's webs are about, which one a
request is for (ADR 0001), and the `?obvod=` filter of data sources (ADR 0002).

Everything here comes from the configuration (petka.config, ADR 0003): `uzemi.obvody` is the
town's division (empty for a town without obvody), `uzemi.weby` the webs one deployment serves
and their hosts. An unknown host gets the first web. A web may be about one obvod (the original
Otevřená Pětka) or about the whole town.

Pages show the host's unit. Data sources (API, exports) cover the whole town by default and
take `?obvod=a,b` (`ObvodParam`); every record they give carries its `obvody`.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query

from . import config as _config


@dataclass(frozen=True)
class TownObvod:
    id: str                 # "mo1", "nestemice"
    name: str               # "Městský obvod Pardubice I"
    abbr: str               # "MO Pardubice I"
    momc: int               # RÚIAN code of the městský obvod


@dataclass(frozen=True)
class Obvod:
    """A unit a web is about: one obvod, or the whole town (then `momc` is None)."""
    id: str                 # "mo5": rozpočet unit, úřední deska board id
    name: str               # "Městský obvod Pardubice V"
    abbr: str               # "MO Pardubice V", how texts name it
    brand: str              # "Otevřená Pětka", the portal's name for this web
    hosts: tuple[str, ...]  # hosts that serve it
    gordic: str | None = None       # code of the unit in the city's rozklikávací rozpočet (GORDIC)
    district_id: int | None = None  # district_id of its board in the city's úřední deska feed
    momc: int | None = None         # RÚIAN code of the městský obvod; None for the whole town
    params: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)
    short: str = ""         # "Pardubice V", "Ústí nad Labem"
    v: str = ""             # "v Pardubicích V", "v Ústí nad Labem": where (6. pád with "v")
    gen: str = ""           # "Pardubic V": of what (2. pád)
    label: str = ""         # "městský obvod Pardubice V", "město Ústí nad Labem": in a sentence

    @property
    def whole_town(self) -> bool:
        return self.momc is None

    @property
    def koho(self) -> str:
        """`label` in the 2. pád: „městského obvodu Pardubice V“, „města Ústí nad Labem“."""
        for a, b in (("městský obvod ", "městského obvodu "), ("městská část ", "městské části "),
                     ("město ", "města "), ("obec ", "obce ")):
            if self.label.startswith(a):
                return b + self.label[len(a):]
        return self.label


def _build(cfg: _config.Config):
    u = cfg.uzemi
    town = [TownObvod(o.id, o.nazev, o.zkratka, o.ruian_momc) for o in u.obvody]
    by_cfg = {o.id: o for o in u.obvody}
    webs = u.weby or [_config.Web(jednotka=u.obec.id)]
    served = []
    for w in webs:
        params = dict(w.parametry)
        if w.jednotka in by_cfg:
            o = by_cfg[w.jednotka]
            params = {**o.parametry, **params}
            short = o.kratky or o.zkratka
            served.append(Obvod(o.id, o.nazev, o.zkratka, w.nazev or cfg.portal.nazev, tuple(w.domeny),
                                params.get("gordic"), params.get("deska_district_id"), o.ruian_momc, params,
                                short, o.v or f"v {short}", o.genitiv or short, o.nazev[:1].lower() + o.nazev[1:]))
        else:
            ob = u.obec
            served.append(Obvod(ob.id, ob.nazev, ob.nazev, w.nazev or cfg.portal.nazev,
                                tuple(w.domeny), params.get("gordic"), params.get("deska_district_id"), None, params,
                                ob.nazev, ob.v or f"v {ob.nazev}", ob.genitiv or ob.nazev, f"město {ob.nazev}"))
    return town, served


CONFIG = _config.get()
TOWN_NAME = CONFIG.uzemi.obec.nazev
_ob = CONFIG.uzemi.obec
TOWN_UNIT = Obvod(_ob.id, _ob.nazev, _ob.nazev, CONFIG.portal.nazev, (), short=_ob.nazev,
                  v=_ob.v or f"v {_ob.nazev}", gen=_ob.genitiv or _ob.nazev, label=f"město {_ob.nazev}")

# Every obvod of the town, served by a web or not: what data sources filter by.
TOWN, OBVODY = _build(CONFIG)
TOWN_BY_ID = {o.id: o for o in TOWN}
BY_ID = {o.id: o for o in OBVODY}
DEFAULT = OBVODY[0]
_BY_HOST = {h: o for o in OBVODY for h in o.hosts}


def from_host(host: str | None) -> Obvod:
    """The unit a request is for, from its Host header (port and a leading www. ignored);
    an unknown host gets the default web's unit."""
    h = (host or "").strip().lower().rsplit(":", 1)[0] if not (host or "").startswith("[") else ""
    h = h.removeprefix("www.")
    return _BY_HOST.get(h, DEFAULT)


# --- the filter of data sources (ADR 0002) ---------------------------------------------------

@dataclass(frozen=True)
class ObvodFilter:
    """Which obvody of the town a data source's answer covers: `ids` in the town's order, none
    = the whole town. A record matches when it lies in any of them."""
    ids: tuple[str, ...] = ()

    @classmethod
    def only(cls, *ids: str) -> "ObvodFilter":
        """Just these obvody (a page's own obvod); unknown ids raise ValueError. The town's own
        id (the unit of a web for the whole town) is the whole town."""
        if TOWN_UNIT.id in ids:
            return WHOLE_TOWN
        return parse(",".join(ids))

    @property
    def whole_town(self) -> bool:
        return not self.ids

    def matches(self, obvody: Iterable[str]) -> bool:
        """Whether a record lying in `obvody` (ids) is in the answer; the whole town takes
        every record, even one we couldn't place in any obvod."""
        return self.whole_town or not set(self.ids).isdisjoint(obvody)

    def sql(self, column: str, min_share: float) -> tuple[str, list]:
        """A WHERE condition and its parameters for a jsonb column of shares {obvod id: share}:
        the record lies at least `min_share` in one of the obvody. `column` is code's, never
        the request's."""
        if self.whole_town:
            return "TRUE", []
        return (f"EXISTS (SELECT 1 FROM jsonb_each_text({column}) s(k, v) "
                "WHERE s.k = ANY(%s) AND s.v::float >= %s)"), [list(self.ids), min_share]


    def sql_one(self, column: str) -> tuple[str, list]:
        """A WHERE condition and its parameters for a text column holding the one obvod a
        record lies in (its id, a point's obvod). `column` is code's, never the request's."""
        if self.whole_town:
            return "TRUE", []
        return f"{column} = ANY(%s)", [list(self.ids)]


WHOLE_TOWN = ObvodFilter()


def parse(value: str | None) -> ObvodFilter:
    """`?obvod=` as given: ids separated by commas, spaces and case ignored; none = the whole
    town. Raises ValueError (a Czech message listing the valid ids) for an unknown id."""
    asked = {x.strip().lower() for x in (value or "").split(",") if x.strip()}
    unknown = sorted(asked - TOWN_BY_ID.keys())
    if unknown:
        if not TOWN:
            raise ValueError(f"Neznámý obvod: {', '.join(unknown)}. {TOWN_NAME} nemá městské obvody, "
                             "parametr vynechte.")
        raise ValueError(f"Neznámý obvod: {', '.join(unknown)}. Platné jsou {', '.join(TOWN_BY_ID)} "
                         f"({TOWN_NAME}), víc jich oddělte čárkou; bez parametru celé město.")
    return ObvodFilter(tuple(i for i in TOWN_BY_ID if i in asked))


def share_ids(shares: dict[str, float] | None, min_share: float) -> list[str]:
    """The obvody a record lies in, from its shares {obvod id: share}: sorted ids with at least
    `min_share`. What a record's `obvody` field carries."""
    return sorted(k for k, v in (shares or {}).items() if v >= min_share)


_EXAMPLES = [o.id for o in TOWN[:2]] or ["…"]
OBVOD_DOC = (f"Jen záznamy z těchto obvodů města: id oddělená čárkou, např. `{_EXAMPLES[0]}` nebo "
             f"`{','.join(_EXAMPLES)}` ({', '.join(f'{o.id} = {o.abbr}' for o in TOWN) or 'město nemá obvody'}). "
             "Bez parametru celé město. Každý záznam má pole `obvody`.")


def obvod_filter(obvod: str | None = Query(None, description=OBVOD_DOC, examples=[_EXAMPLES[0], ",".join(_EXAMPLES)])) -> ObvodFilter:
    """FastAPI dependency: the `?obvod=` filter of a data source; an unknown id is a 422."""
    try:
        return parse(obvod)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


# A data source's endpoint declares the filter with `obvod: ObvodParam`.
ObvodParam = Annotated[ObvodFilter, Depends(obvod_filter)]


# --- texts written for an obvod, on a web for the whole town (docs/ZLEPSENI.md, 3) ----------

_OBVOD_WORDS = {"v obvodu": "ve městě", "V obvodu": "Ve městě", "obvod": "město", "obvodu": "města", "obvodem": "městem", "Obvod": "Město", "Obvodu": "Města"}
_OBVOD_RE = re.compile(r"\b(" + "|".join(_OBVOD_WORDS) + r")\b")


def pro_jednotku(text: str, unit: "Obvod | None") -> str:
    """A section's question or hint („Kolik obvod utrácí?“) as the web's unit says it: on a web
    for the whole town „obvod“ becomes „město“ (v obvodu → ve městě, obvodu → města, obvodem → městem)."""
    if not text or unit is None or unit.momc is not None:
        return text
    return _OBVOD_RE.sub(lambda m: _OBVOD_WORDS[m.group(1)], text)
