"""MCP tools of the section Zastupitelé: who sits in the organs and how they vote."""

import os

from .. import config
from . import queries

PUBLIC_URL = os.environ.get("PUBLIC_URL", config.get().portal.url).rstrip("/")

INSTRUCTIONS = f"""\
Sekce Zastupitelé: kdo je v orgánech města, jak podle jmen hlasoval a na kolika jednáních byl, z dokumentů města.

Při odpovědích:
- Hlas „bez hlasu“ znamená, že dokument u jména hlas neuvádí. Neříkej, že člověk chyběl nebo nechtěl hlasovat.
- Zdržet se není totéž co být proti, i když k přijetí nepomůže (je potřeba nadpoloviční většina všech členů).
- Název bodu je z dokumentu města. Z hlasu samotného nevyvozuj důvody ani názory.
- Odkazuj na {PUBLIC_URL}/radnice/zastupitele/<id> a u hlasování na jeho `url`.
"""


def zastupitel(jmeno: str) -> dict:
    """Zastupitel nebo radní podle jména: strana, funkce, výbory, účast na jednáních a souhrn hlasování po obdobích."""
    lide = queries.najit_osoby(jmeno)
    if len(lide) != 1:
        return {"nalezeno": [{"id": x["id"], "jmeno": x["jmeno"]} for x in lide], "poznamka": "Upřesněte jméno." if lide else "Nikdo takový v datech není."}
    o = queries.osoba(lide[0]["id"])
    return {"id": o["id"], "jmeno": o["jmeno"], "url": f"{PUBLIC_URL}/radnice/zastupitele/{o['id']}",
            "mandaty": [{k: m[k] for k in ("organ_nazev", "obdobi", "skupina", "soucasny", "jednani", "ucast")} for m in o["mandaty"]],
            "vybory": [{"vybor": v["vybor"], "funkce": v["funkce"]} for v in o["vybory"]],
            "hlasovani": [{k: s[k] for k in ("organ_nazev", "obdobi", "celkem", *queries.PORADI)} for s in o["souhrn"]]}


def jak_kdo_hlasoval(dotaz: str, jmeno: str | None = None, limit: int = 10) -> dict:
    """Hlasování o věci (slova z názvu bodu), nejnovější první; se `jmeno` i to, jak hlasoval ten člověk, jinak souhrn po klubech."""
    kdo = queries.najit_osoby(jmeno) if jmeno else []
    if jmeno and len(kdo) != 1:
        return {"nalezeno": [{"id": x["id"], "jmeno": x["jmeno"]} for x in kdo], "poznamka": "Upřesněte jméno."}
    rows, out = queries.hledat(dotaz, limit=max(1, min(limit, 30))), []
    for r in rows:
        h = queries.hlasovani(r["zasedani"], r["poradi"])
        kluby: dict[str, dict[str, int]] = {}
        for x in h["hlasy"]:
            kluby.setdefault(x["klub"], {}).setdefault(queries.HLAS[x["hlas"]], 0)
            kluby[x["klub"]][queries.HLAS[x["hlas"]]] += 1
        z = {"datum": str(h["datum"]), "bod": h["bod"], "nazev": h["nazev"], "prijato": h["prijato"], "pro": h["pro"], "proti": h["proti"], "zdrzelo_se": h["zdrzel"],
             "url": f"{PUBLIC_URL}/radnice/zastupitele/hlasovani/{h['zasedani']}/{h['poradi']}", "zdroj": h["url"]}
        if kdo:
            z["hlas"] = next((queries.HLAS[x["hlas"]] for x in h["hlasy"] if x["osoba"] == kdo[0]["id"]), "v tomto hlasování není uveden(a)")
        else:
            z["kluby"] = kluby
        out.append(z)
    return {"celkem": rows[0]["celkem"] if rows else 0, "hlasovani": out, **({"osoba": kdo[0]["jmeno"]} if kdo else {})}


TOOLS = [zastupitel, jak_kdo_hlasoval]
