"""A task's schedule for people: a cron expression in Czech words, and the choices of the form in
/admin/ulohy/<task> (how often, at what time) to and from cron. An expression the form can't show
stays as it is and is edited as cron.
"""

import re

from . import cron

PO_MINUTACH = (5, 10, 15, 20, 30)
DNY = ["v neděli", "v pondělí", "v úterý", "ve středu", "ve čtvrtek", "v pátek", "v sobotu"]     # by cron's number
JAK = {"minuty": "každých pár minut", "hodina": "každou hodinu", "den": "každý den", "tyden": "jednou týdně", "mesic": "jednou měsíčně",
       "cron": "jinak (cron)"}
VYCHOZI = {"jak": "den", "po": "15", "minuta": "7", "od": "0", "do": "23", "casy": "6:15", "den_t": "0", "den_m": "1", "cron": ""}
NEJVIC = 12                         # runs an hour: a web of an office is not asked more often than every 5 minutes

_HOD = r"(\*|\d+(?:-\d+)?)"
_TVARY = [("minuty", re.compile(rf"\*/(\d+) {_HOD} \* \* \*")), ("hodina", re.compile(r"(\d+) (\*|\d+-\d+) \* \* \*")),
          ("den", re.compile(r"(\d+) ([\d,]+) \* \* \*")), ("tyden", re.compile(r"(\d+) ([\d,]+) \* \* (\d)")),
          ("mesic", re.compile(r"(\d+) ([\d,]+) (\d+) \* \*"))]


class Spatne(ValueError):
    """What the person filled in can't be a schedule; the message says why."""


def pole(text: str) -> dict[str, str]:
    """The form's fields for an expression; `jak` cron when no choice fits it."""
    out = {**VYCHOZI, "cron": text}
    for jak, vzor in _TVARY:
        if not (m := vzor.fullmatch(text)):
            continue
        if jak in ("minuty", "hodina"):
            if jak == "minuty" and int(m[1]) not in PO_MINUTACH:
                break
            od, _, do = ("0-23" if m[2] == "*" else m[2]).partition("-")
            return out | {"jak": jak, "po" if jak == "minuty" else "minuta": m[1], "od": od, "do": do or od}
        out |= {"jak": jak, "casy": ", ".join(f"{h}:{int(m[1]):02d}" for h in sorted(map(int, m[2].split(","))))}
        if jak == "tyden":
            out["den_t"] = str(int(m[3]) % 7)
        elif jak == "mesic":
            out["den_m"] = m[3]
        return out
    return out | {"jak": "cron"}


def _cislo(s: str, lo: int, hi: int, co: str) -> int:
    if not (s.strip().isdecimal() and lo <= int(s) <= hi):
        raise Spatne(f"{co}: napište číslo {lo} až {hi}.")
    return int(s)


def _casy(s: str) -> tuple[int, str]:
    """„7:23, 14:23“ -> (23, „7,14“): cron has one minute for all the hours."""
    casy = set()
    for t in filter(None, (x.strip() for x in s.split(","))):
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", t)
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            raise Spatne(f"„{t}“ není čas. Napište ho jako 6:15, víc časů oddělte čárkou.")
        casy.add((int(m[1]), int(m[2])))
    if not casy:
        raise Spatne("Napište čas, třeba 6:15.")
    minuty = {m for _, m in casy}
    if len(minuty) > 1:
        raise Spatne("Víc časů denně musí mít stejné minuty, třeba 7:15, 14:15.")
    return minuty.pop(), ",".join(str(h) for h, _ in sorted(casy))


def z_poli(p: dict[str, str]) -> str:
    """The cron expression of a filled form; raises Spatne."""
    p = {**VYCHOZI, **p}
    jak = p["jak"]
    if jak in ("minuty", "hodina"):
        od, do = _cislo(p["od"], 0, 23, "Od které hodiny"), _cislo(p["do"], 0, 23, "Do které hodiny")
        if od > do:
            raise Spatne("Začátek dne musí být před koncem.")
        hodiny = "*" if (od, do) == (0, 23) else str(od) if od == do else f"{od}-{do}"
        if jak == "minuty":
            if p["po"] not in map(str, PO_MINUTACH):
                raise Spatne("Vyberte, po kolika minutách.")
            return f"*/{p['po']} {hodiny} * * *"
        return f"{_cislo(p['minuta'], 0, 59, 'V kolikáté minutě')} {hodiny} * * *"
    if jak in ("den", "tyden", "mesic"):
        minuta, hodiny = _casy(p["casy"])
        den = "* * *" if jak == "den" else f"* * {_cislo(p['den_t'], 0, 6, 'Den v týdnu')}" if jak == "tyden" \
            else f"{_cislo(p['den_m'], 1, 28, 'Den v měsíci')} * *"
        return f"{minuta} {hodiny} {den}"
    if jak != "cron":
        raise Spatne("Vyberte, jak často.")
    text = " ".join(p["cron"].split())
    try:
        c = cron.parse(text)
    except cron.CronError as e:
        raise Spatne(f"{e}.") from None
    if len(c.minutes) > NEJVIC:
        raise Spatne("Nejčastěji po 5 minutách, ať weby úřadů nezahlcujeme.")
    return text


def slovy(text: str) -> str:
    """„denně v 6:15“, „každou hodinu v :07, od 6 do 22 h“; what the form can't show is given as cron."""
    p = pole(text)
    a = "ve" if p["casy"].split(":")[0] in ("2", "3", "4", "12", "13", "14", "20", "21", "22", "23") else "v"
    kdy = p["casy"][:-len(p["casy"].split(", ")[-1])].rstrip(", ") + " a " + p["casy"].split(", ")[-1] if ", " in p["casy"] else p["casy"]
    od_do = "" if (p["od"], p["do"]) == ("0", "23") else f", od {p['od']} do {p['do']} h"
    return {"minuty": f"každých {p['po']} minut{od_do}", "hodina": f"každou hodinu v :{int(p['minuta']):02d}{od_do}", "den": f"denně {a} {kdy}",
            "tyden": f"každý týden {DNY[int(p['den_t'])]} {a} {kdy}", "mesic": f"každý měsíc {p['den_m']}. den {a} {kdy}",
            "cron": f"podle rozvrhu {text}"}[p["jak"]]
