"""/kalendar: a month with what each day holds beside the list, a filter of kinds, the same as a calendar to subscribe to."""

import calendar
import datetime as dt
import logging
from collections import Counter
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from .. import akce, config
from ..akce import den_slovy, vikend
from ..obvody import ObvodParam
from ..spolecne import cas
from ..spolecne.slova import MONTH, MONTH_GEN
from . import polozky as p
from .nastaveni import DRUHY

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)
POHLEDY = (("", "Nejbližší dny"), ("dnes", "Dnes"), ("vikend", "O víkendu"), ("mesic", "Měsíc"))
DNI, MESICU, ODBER = 7, 14, 400           # the nearest days; months ahead one can turn to; days ahead of the subscription
TYPU = 8
KONCI = 10                # days left of a month from which the next one is shown with it


def _datum(s: str, tvar: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(s, tvar).date()
    except ValueError:
        return None


def druhy_z(s: str) -> list[str]:
    return [k for k in DRUHY if k in s.split(",")]


def _posun(m: dt.date, n: int) -> dt.date:
    y, k = divmod(m.year * 12 + m.month - 1 + n, 12)
    return dt.date(y, k + 1, 1)


def pohled(kdy: str, mesic: str, den: str, dnes: dt.date) -> dict:
    """What is asked for: {kdy, od, do, den, mesic (its first day)}; anything odd is the nearest days."""
    prvni, posledni = dnes.replace(day=1), _posun(dnes, MESICU)
    d = _datum(den, "%Y-%m-%d")
    if d and dnes <= d < _posun(posledni, 1):
        return {"kdy": "den", "od": d, "do": d, "den": d, "mesic": d.replace(day=1)}
    m = _datum(mesic, "%Y-%m")
    if kdy == "mesic" or m:
        m = m if m and prvni <= m <= posledni else prvni
        return {"kdy": "mesic", "od": max(m, dnes), "do": _posun(m, 1) - dt.timedelta(days=1), "den": None, "mesic": m}
    od, do = {"dnes": (dnes, dnes), "vikend": vikend(dnes)}.get(kdy, (dnes, dnes + dt.timedelta(days=DNI - 1)))
    return {"kdy": kdy if kdy in ("dnes", "vikend") else "", "od": od, "do": do, "den": None, "mesic": od.replace(day=1)}


def mrizka(m: dt.date, rows: list[dict], dnes: dt.date) -> list[list[dict | None]]:
    """The weeks of a month: {d, druhy (what the day holds), n, minule, dnes}. An event that runs for weeks is no dot
    on every day; holidays are."""
    dny: dict[dt.date, Counter] = {}
    for r in rows:
        do = r["do"] if r["do"] and r["druh"] != "akce" else r["od"]
        d = max(r["od"], m)
        while d <= do and d.month == m.month and d.year == m.year:
            dny.setdefault(d, Counter())[r["druh"]] += 1
            d += dt.timedelta(days=1)
    out = []
    for tyden in calendar.Calendar().monthdatescalendar(m.year, m.month):
        out.append([None if d.month != m.month else
                    {"d": d, "druhy": sorted(dny.get(d, ()), key=p.PORADI.get), "n": sum(dny.get(d, Counter()).values()), "minule": d < dnes, "dnes": d == dnes,
                     "popis": f"{d.day}. {MONTH_GEN[m.month - 1]}: " + (", ".join(f"{DRUHY[k][0].lower()} {n}" for k, n in sorted(dny[d].items(), key=lambda x: p.PORADI[x[0]]))
                                                                       if d in dny else "nic")} for d in tyden])
    return out


def seznam(rows: list[dict], od: dt.date, do: dt.date, dnes: dt.date) -> tuple[list[dict], list[tuple[str, list[dict]]]]:
    """(events that already run, [(day, items)]): what lasts stands under its first day in view."""
    probiha = [r for r in rows if r["druh"] == "akce" and r["do"] and r["od"] < od]
    dny: dict[dt.date, list] = {}
    for r in rows:
        if r not in probiha:
            dny.setdefault(max(r["od"], od), []).append(r)
    return probiha, [(den_slovy(d, dnes), sorted(rr, key=lambda r: p.PORADI[r["druh"]])) for d, rr in sorted(dny.items())]


@pages.get("/kalendar", response_class=HTMLResponse)
def kalendar_page(request: Request, obvod: ObvodParam, kdy: str = "", mesic: str = "", den: str = "", druh: str = "", typ: str = ""):
    from ..sections import enabled
    from ..web.render import tpl
    dnes = cas.dnes()
    v, druhy = pohled(kdy, mesic, den, dnes), druhy_z(druh)
    m, konec = v["mesic"], _posun(v["mesic"], 1) - dt.timedelta(days=1)
    mesice = [m]
    if v["kdy"] in ("", "dnes", "vikend") and (konec - dnes).days < KONCI:        # the month is nearly over: the next one too
        mesice.append(_posun(m, 1))
        konec = _posun(m, 2) - dt.timedelta(days=1)
    vse, chyba = p.polozky(obvod, min(v["od"], m), max(v["do"], konec), dnes)
    videt = [r for r in vse if not druhy or r["druh"] in druhy]
    v_case = lambda rr: [r for r in rr if r["od"] <= v["do"] and (r["do"] or r["od"]) >= v["od"]]                  # noqa: E731
    typy = Counter(r["typ"] for r in v_case(vse) if r["druh"] == "akce" and r["typ"]).most_common(TYPU) if druhy == ["akce"] else []
    if druhy == ["akce"] and typ:
        videt = [r for r in videt if r["typ"] == typ]
    else:
        typ = ""
    pocty = Counter(r["druh"] for r in v_case(vse))

    zaklad = {"kdy": v["kdy"] if v["kdy"] in ("dnes", "vikend") else "", "mesic": f"{m:%Y-%m}" if v["kdy"] == "mesic" else "",
              "den": v["den"].isoformat() if v["den"] else "", "druh": ",".join(druhy), "typ": typ}

    def url(**zmeny) -> str:
        q = {k: x for k, x in {**zaklad, **zmeny}.items() if x}
        return "/kalendar" + ("?" + urlencode(q, safe=",") if q else "")
    cas_ = {"kdy": "", "mesic": "", "den": ""}
    prepni = lambda k: ",".join(x for x in DRUHY if (x in druhy) != (x == k))                                         # noqa: E731
    probiha, dny = seznam(v_case(videt), v["od"], v["do"], dnes)
    return tpl.TemplateResponse(request, "kalendar/prehled.html", {
        "pohledy": [(n, url(**{**cas_, **({"mesic": f"{m:%Y-%m}"} if k == "mesic" else {"kdy": k})}), k == v["kdy"]) for k, n in POHLEDY],
        "druhy": [{"id": k, "nazev": n, "n": pocty[k], "on": k in druhy, "href": url(druh=prepni(k), typ="")} for k, (n, _) in DRUHY.items() if k != "vypadky" or enabled("vypadky")],
        "vse_href": url(druh="", typ=""), "vybrano": druhy, "celkem": sum(pocty.values()),
        "typy": [(t, n, url(typ="" if t == typ else t), t == typ) for t, n in typy] if len(typy) > 1 else [],
        "mesice": [{"nazev": f"{MONTH[x.month - 1]} {x.year}", "tydny": mrizka(x, videt, dnes), "href": url(**{**cas_, "mesic": f"{x:%Y-%m}"})} for x in mesice],
        "vybrany": v["den"], "url": url,
        "predchozi": url(**{**cas_, "mesic": f"{_posun(m, -1):%Y-%m}"}) if m > dnes else None,
        "dalsi": url(**{**cas_, "mesic": f"{_posun(m, 1):%Y-%m}"}) if m < _posun(dnes, MESICU) else None,
        "probiha": probiha, "dny": dny, "chyba": chyba, "DRUHY": DRUHY, "mesic_href": url(**{**cas_, "mesic": f"{mesice[-1]:%Y-%m}"}),
        "ics": "/kalendar.ics" + (f"?druh={','.join(druhy)}" if druhy else ""),
        "obvod_filtr": obvod, "nadpis_dne": den_slovy(v["den"], dnes) if v["den"] else None})


def vevent(r: dict, base: str, razitko: str) -> list[str]:
    """One item as lines of a calendar file. A deadline reminds three days ahead."""
    from ..terminy import _text as t
    if r.get("akce"):
        return akce.vevent(r["akce"], base, razitko)
    stihnout = r["druh"] == "stihnout"
    if r["cas"]:
        zacatek = dt.datetime.combine(r["od"], dt.time(*map(int, r["cas"].split(":"))), cas.pasmo())
        konec = dt.datetime.combine(r["od"], dt.time(*map(int, r["cas_do"].split(":"))), cas.pasmo()) if r.get("cas_do") else zacatek + dt.timedelta(hours=2)
        kdy = [f"{k}:{x.astimezone(dt.UTC):%Y%m%dT%H%M%SZ}" for k, x in (("DTSTART", zacatek), ("DTEND", konec))]
    else:
        kdy = [f"DTSTART;VALUE=DATE:{r['od']:%Y%m%d}", f"DTEND;VALUE=DATE:{(r['do'] or r['od']) + dt.timedelta(days=1):%Y%m%d}", "TRANSP:TRANSPARENT"]
    odkazy = [base + u if u.startswith("/") else u for u in dict.fromkeys([r["url"], *(u for _, u in r["zdroje"])]) if u]
    popis = "\n".join(x for x in (r["text"], (r.get("termin") or {}).get("jak"), *odkazy) if x)
    return ["BEGIN:VEVENT", f"UID:{r['id']}@{base.split('//')[-1].split('/')[0]}", f"DTSTAMP:{razitko}", *kdy,
            "SUMMARY:" + t(f"Poslední den: {r['nazev']}" if stihnout else r["nazev"]), "DESCRIPTION:" + t(popis),
            *(["LOCATION:" + t(r["kde"])] if r["kde"] else []),
            *(["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + t(f"Za 3 dny: {r['nazev']}"), "TRIGGER:-P2DT15H", "END:VALARM"] if stihnout else []), "END:VEVENT"]


@pages.get("/kalendar.ics")
def kalendar_ics(obvod: ObvodParam, druh: str = ""):
    """The calendar to subscribe to, all kinds or the chosen ones; it keeps itself up to date."""
    from ..web.render import tpl
    dnes, druhy = cas.dnes(), druhy_z(druh)
    rows, _ = p.polozky(obvod, dnes, dnes + dt.timedelta(days=ODBER), dnes)
    base = tpl.env.globals["PUBLIC_URL"]
    return Response(akce.ics([vevent(r, base, akce.razitko()) for r in rows if not druhy or r["druh"] in druhy], f"{config.get().portal.nazev}: kalendář", base),
                    media_type="text/calendar; charset=utf-8", headers={"Content-Disposition": 'inline; filename="kalendar.ics"'})
