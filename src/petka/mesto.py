"""`petka mesto <název nebo kód obce>`: the `uzemi` block of a new town's configuration, from RÚIAN.

What a person would otherwise look up by hand: the town's RÚIAN code, the boxes of the map
(`mapa.obec`, `uvod`, `max`) and its městské obvody with their codes (`ruian_momc`). Czech
declension (`v`, `genitiv`) and abbreviations can't come from RÚIAN: the output marks them
„doplnit“. Read-only, ČÚZK's public map service, no key (docs/NOVE-MESTO.md).
"""

import argparse
import math
import re
import sys
import unicodedata

import httpx

SERVICE = "https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/Prohlizeci_sluzba_nad_daty_RUIAN/MapServer"
L_KU, L_MOMC, L_OBEC = 7, 8, 12


def _query(layer: int, where: str, fields: str = "kod,nazev", **extra) -> dict:
    params = {"where": where, "outFields": fields, "returnGeometry": "false", "f": "json", **extra}
    r = httpx.get(f"{SERVICE}/{layer}/query", params=params, timeout=30)
    r.raise_for_status()
    d = r.json()
    if "error" in d:
        raise RuntimeError(d["error"])
    return d


def _id(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _box(e: dict, pad: float = 0.0, nd: int = 3) -> list[float]:
    """An extent rounded outwards to `nd` decimals (and padded by `pad` degrees)."""
    f = 10 ** nd
    return [math.floor((e["xmin"] - pad) * f) / f, math.floor((e["ymin"] - pad) * f) / f,
            math.ceil((e["xmax"] + pad) * f) / f, math.ceil((e["ymax"] + pad) * f) / f]


def _fmt(b: list[float]) -> str:
    return "[" + ", ".join(f"{x:.3f}" for x in b) + "]"


def find(name_or_code: str) -> list[dict]:
    """Towns of that RÚIAN code, or of that exact name (several towns share a name)."""
    if name_or_code.isdigit():
        where = f"kod={int(name_or_code)}"
    else:
        where = "nazev='" + name_or_code.replace("'", "''") + "'"
    return [f["attributes"] for f in _query(L_OBEC, where, "kod,nazev,okres")["features"]]


def uzemi(kod: int) -> str:
    """The YAML of `uzemi` for the town with this RÚIAN code."""
    obec = _query(L_OBEC, f"kod={kod}")["features"][0]["attributes"]
    e = _query(L_OBEC, f"kod={kod}", returnExtentOnly="true", outSR=4326)["extent"]
    cx, cy = (e["xmin"] + e["xmax"]) / 2, (e["ymin"] + e["ymax"]) / 2
    w, h = (e["xmax"] - e["xmin"]) * 0.3, (e["ymax"] - e["ymin"]) * 0.3
    uvod = _box({"xmin": cx - w / 2, "ymin": cy - h / 2, "xmax": cx + w / 2, "ymax": cy + h / 2})
    momc = sorted((f["attributes"] for f in _query(L_MOMC, f"obec={kod}")["features"]), key=lambda a: a["nazev"])
    kus = _query(L_KU, f"obec={kod}", returnCountOnly="true")["count"]
    nazev, oid = obec["nazev"], _id(obec["nazev"])
    lines = [
        (f"# z RÚIAN (ČÚZK) pro obec {nazev}, kód {kod}: katastrálních území {kus}, "
         f"městských obvodů {len(momc)}. Doplnit pády, zkratky a IČO; uvod podle chuti."),
        "uzemi:",
        f"  obec: {{id: {oid}, nazev: {nazev}, ruian: {kod}}}   # doplnit v: „v …“ (6. pád), genitiv: (2. pád), ico:",
        "  mapa:",
        f"    pmtiles: map/{oid}.pmtiles   # výřez mapového podkladu (docs/NOVE-MESTO.md, krok 5)",
        f"    obec: {_fmt(_box(e))}          # obálka obce",
        f"    uvod: {_fmt(uvod)}          # co mapa ukáže po otevření (střed obce)",
        f"    max:  {_fmt(_box(e, 0.03, 2))}            # dál mapu posunout nejde",
        "  ulice_aliasy: {}",
    ]
    if momc:
        lines.append("  obvody:                   # doplnit: zkratka, kratky, v, genitiv; weby, pokud web není o celé obci")
        for a in momc:
            short = a["nazev"].removeprefix(nazev).strip(" -") or a["nazev"]
            lines.append(f"    - {{id: {_id(short)}, nazev: Městský obvod {a['nazev']}, zkratka: {a['nazev']}, "
                         f"ruian_momc: {a['kod']}}}")
    else:
        lines.append("  # obec nemá městské obvody: web je o celé obci")
    return "\n".join(lines) + "\n"


def main(a: argparse.Namespace) -> int:
    import logging
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        towns = find(a.obec)
    except (httpx.HTTPError, RuntimeError) as e:
        print(f"RÚIAN neodpovídá: {e}", file=sys.stderr)
        return 1
    if not towns:
        print(f"obec {a.obec!r} v RÚIAN není (název přesně, s diakritikou, nebo kód obce)", file=sys.stderr)
        return 1
    if len(towns) > 1:
        print(f"obcí jménem {a.obec} je víc, zadejte kód:", file=sys.stderr)
        for t in towns:
            print(f"  {t['kod']}  {t['nazev']} (okres {t['okres']})", file=sys.stderr)
        return 1
    print(uzemi(towns[0]["kod"]), end="")
    return 0


def args(p: argparse.ArgumentParser) -> None:
    p.add_argument("obec", help="název obce (přesně, s diakritikou) nebo její kód v RÚIAN")
