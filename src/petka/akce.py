"""Akce: what is on in the town (/akce, .ics, docs/ZLEPSENI.md, 43).

The records of every configured source of the kind `akce` (petka.zdroje) with a start: a town's calendar
in JSON, RSS or on a page, no code of its own. An event over several days is „právě probíhá“, not a row
under each of them. Titles stay as the organiser wrote them: lowering capitals would spoil names.
"""

import datetime as dt
import logging
import re
from collections import Counter

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from . import config, db
from .obvody import ObvodFilter, ObvodParam
from .spolecne import cas
from .spolecne.slova import WEEKDAY, bez_formy, fold

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)

DNI = 7                 # „nejbližší dny“
POHLEDY = (("", "Nejbližší dny"), ("dnes", "Dnes"), ("vikend", "O víkendu"), ("vse", "Celý kalendář"))
NEJVIC = 1000
KATEGORII = 8


def _zdroje() -> list[str]:
    return [z.id for z in config.get().zdroje if z.zapnuto and z.druh == "akce"]


def _text(s: str | None) -> str | None:
    """The description without a dangling „více zde“ whose link is gone."""
    return re.sub(r"[;,.]?\s*(?:více(?: informací)?(?: zde| na \S+)?|více\s*)\.?\s*$", "", s or "", flags=re.I).strip() or None


def radek(r: dict) -> dict:
    a, od = r["atributy"] or {}, cas.mistni(r["plati_od"])
    do = cas.mistni(r["plati_do"]) if r["plati_do"] and r["plati_do"] > r["plati_od"] else None
    druh = next((str(x) for x in (a.get("kategorie"), a.get("druh"), a.get("typ")) if x and str(x).lower() not in ("ostatní", "jiné")), None)
    return {"id": f"{r['zdroj']}-{r['klic']}", "nazev": r["titulek"], "text": _text(r["text"]), "od": od, "do": do,
            "cas": od.strftime("%-H:%M") if (od.hour, od.minute) != (0, 0) else None, "vicedenni": bool(do and do.date() > od.date()),
            "kategorie": druh, "podrobne": a.get("druh") if a.get("druh") != "ostatní" else None, "misto": bez_formy(a.get("misto")), "adresa": r["adresa"],
            "url": r["url"], "web": a.get("web"), "lat": r["lat"], "lon": r["lon"], "zdroj": r["zdroj"]}


def akce(obvod: ObvodFilter, dnes: dt.date | None = None) -> list[dict]:
    """Everything that has not ended, by its start."""
    zacatek = dt.datetime.combine(dnes or cas.dnes(), dt.time(), cas.pasmo())
    kde, args = "", [_zdroje(), zacatek, zacatek]
    if not obvod.whole_town:
        kde = "AND (jednotky = '{}' OR jednotky && %s)"
        args.append(list(obvod.ids))
    with db.pool().connection() as conn:
        rows = conn.execute(f"""SELECT zdroj, klic, titulek, text, url, plati_od, plati_do, lat, lon, adresa, atributy FROM zaznamy
                                WHERE stav = 'aktivni' AND zdroj = ANY(%s) AND plati_od IS NOT NULL AND (plati_od >= %s OR plati_do >= %s) {kde}
                                ORDER BY plati_od, titulek LIMIT {NEJVIC}""", args).fetchall()
    return [radek(r) for r in rows]


def vikend(dnes: dt.date) -> tuple[dt.date, dt.date]:
    """Friday to Sunday: this weekend's, also when it has begun."""
    patek = dnes + dt.timedelta(days=(4 - dnes.weekday()) % 7) if dnes.weekday() < 5 else dnes - dt.timedelta(days=dnes.weekday() - 4)
    return max(patek, dnes), patek + dt.timedelta(days=2)


def rozsah(pohled: str, dnes: dt.date) -> tuple[dt.date, dt.date]:
    return {"dnes": (dnes, dnes), "vikend": vikend(dnes), "vse": (dnes, dt.date.max)}.get(pohled, (dnes, dnes + dt.timedelta(days=DNI - 1)))


def vyber(rows: list[dict], od: dt.date, do: dt.date, dnes: dt.date) -> tuple[list[dict], list[tuple[dt.date, list[dict]]]]:
    """(events of several days that run in the time, [(day, its events)])."""
    probiha = [r for r in rows if r["vicedenni"] and r["od"].date() <= do and r["do"].date() >= od]
    dny: dict[dt.date, list] = {}
    for r in rows:
        if not r["vicedenni"] and od <= r["od"].date() <= do:
            dny.setdefault(r["od"].date(), []).append(r)
    return probiha, sorted(dny.items())


def den_slovy(d: dt.date, dnes: dt.date) -> str:
    n = (d - dnes).days
    s = f"{WEEKDAY[d.weekday()]} {d.day}. {d.month}." + (f" {d.year}" if d.year != dnes.year and n > 60 else "")
    return f"Dnes, {s}" if n == 0 else f"Zítra, {s}" if n == 1 else s[0].upper() + s[1:]


def nejblizsi(obvod: ObvodFilter, kolik: int = 3) -> list[dict]:
    """The next events for the front page (one that runs for weeks is no news); none when they can't be read."""
    if not _zdroje():
        return []
    try:
        ted, dnes = cas.ted(), cas.dnes()
        rows = [r for r in akce(obvod) if not r["vicedenni"] and (r["od"] >= ted or (r["cas"] is None and r["od"].date() == dnes))][:kolik]
        return [{**r, "den": den_slovy(r["od"].date(), dnes).split(",")[0] if (r["od"].date() - dnes).days < 2
                 else f"{r['od'].day}. {r['od'].month}."} for r in rows]
    except Exception:
        log.exception("akce")
        return []


def v_ulici(nazev: str, obvod: ObvodFilter, kolik: int = 3) -> list[dict]:
    """The next events whose place or address names the street."""
    if not _zdroje():
        return []
    slovo = re.compile(rf"(?<!\w){re.escape(fold(nazev))}(?!\w)")
    return [r for r in akce(obvod) if not r["vicedenni"] and slovo.search(fold(" ".join(x for x in (r["adresa"], r["misto"], r["nazev"]) if x)))][:kolik]


def _ma_byt() -> None:
    if not _zdroje():
        raise HTTPException(404)


@pages.get("/akce", response_class=HTMLResponse)
def akce_page(request: Request, obvod: ObvodParam, kdy: str = "", druh: str = ""):
    from .web.render import tpl
    _ma_byt()
    dnes, chyba = cas.dnes(), False
    try:
        rows = akce(obvod, dnes)
    except Exception:          # no database: say so instead of an error page
        log.exception("akce")
        rows, chyba = [], True
    kdy = kdy if kdy in dict(POHLEDY) else ""
    pocty = Counter(r["kategorie"] for r in rows if r["kategorie"])
    druh = druh if druh in pocty else ""
    vybrane = [r for r in rows if not druh or r["kategorie"] == druh]
    od, do = rozsah(kdy, dnes)
    probiha, dny = vyber(vybrane, od, do, dnes)
    z = {x.id: x for x in config.get().zdroje}
    return tpl.TemplateResponse(request, "akce/prehled.html", {
        "kdy": kdy, "druh": druh, "POHLEDY": POHLEDY, "kategorie": pocty.most_common(KATEGORII), "probiha": probiha,
        "dny": [(den_slovy(d, dnes), rr) for d, rr in dny], "celkem": len(vybrane), "chyba": chyba,
        "zdroje": [z[i] for i in _zdroje()]})


def _najdi(aid: str) -> dict:
    _ma_byt()
    for zid in sorted(_zdroje(), key=len, reverse=True):
        if aid.startswith(zid + "-"):
            with db.pool().connection() as conn:
                r = conn.execute("""SELECT zdroj, klic, titulek, text, url, plati_od, plati_do, lat, lon, adresa, atributy FROM zaznamy
                                    WHERE zdroj = %s AND klic = %s AND plati_od IS NOT NULL""", (zid, aid[len(zid) + 1:])).fetchone()
            if r:
                return radek(r)
    raise HTTPException(404)


def ics(rows: list[dict], nazev: str, base: str, ted: dt.datetime | None = None) -> str:
    """The events as a calendar; one without a time is for the whole day, one without an end for two hours."""
    from .terminy import _radek, _text as t
    host = base.split("//")[-1].split("/")[0]
    utc = lambda x: x.astimezone(dt.UTC).strftime("%Y%m%dT%H%M%SZ")                     # noqa: E731
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{t(host)}//akce//CS", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{t(nazev)}"]
    for r in rows:
        if r["cas"] and not r["vicedenni"]:
            cas_ = [f"DTSTART:{utc(r['od'])}", f"DTEND:{utc(r['do'] or r['od'] + dt.timedelta(hours=2))}"]
        else:
            cas_ = [f"DTSTART;VALUE=DATE:{r['od']:%Y%m%d}", f"DTEND;VALUE=DATE:{(r['do'] or r['od']) + dt.timedelta(days=1):%Y%m%d}"]
        out += ["BEGIN:VEVENT", f"UID:{r['id']}@{host}", f"DTSTAMP:{utc(ted or cas.ted())}", *cas_, "SUMMARY:" + t(r["nazev"]),
                "DESCRIPTION:" + t("\n".join(x for x in (r["text"], f"Podrobnosti: {base}/akce/{r['id']}") if x))]
        if kde := ", ".join(x for x in (r["misto"], r["adresa"]) if x):
            out.append("LOCATION:" + t(kde))
        out.append("END:VEVENT")
    return "\r\n".join(_radek(x) for x in [*out, "END:VCALENDAR"]) + "\r\n"


def _ics(rows: list[dict], soubor: str) -> Response:
    from .web.render import tpl
    return Response(ics(rows, f"{config.get().portal.nazev}: akce", tpl.env.globals["PUBLIC_URL"]), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'inline; filename="{soubor}.ics"'})


@pages.get("/akce.ics")
def akce_ics(obvod: ObvodParam, druh: str = ""):
    """A calendar to subscribe to; it keeps itself up to date."""
    _ma_byt()
    return _ics([r for r in akce(obvod) if not druh or r["kategorie"] == druh], "akce")


@pages.get("/akce/{aid}.ics")
def jedna_ics(aid: str):
    r = _najdi(aid)
    return _ics([r], f"akce-{r['od']:%Y-%m-%d}")


@pages.get("/akce/{aid}", response_class=HTMLResponse)
def jedna_page(request: Request, aid: str):
    from .web.render import tpl
    r, dnes = _najdi(aid), cas.dnes()
    z = next(x for x in config.get().zdroje if x.id == r["zdroj"])
    return tpl.TemplateResponse(request, "akce/detail.html", {
        "a": r, "den": den_slovy(r["od"].date(), dnes), "bylo": (r["do"] or r["od"]).date() < dnes, "z": z})
