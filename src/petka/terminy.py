"""Termíny: what can still be done, and until when (/radnice/terminy, .ics, docs/ZLEPSENI.md, 31).

Two lists, both only from what the portal already knows (no question to a language model):

- `stihnout`: something to do by a day – the card of a notice says what (`action`: comments on a
  proposal, a bid for a flat), or a tender takes offers until then;
- `deje_se`: what starts or ends soon – a closure, a power cut, an event of a source with dates.

The day a notice is taken down is not a deadline and is never shown as one. A notice already taken
down stays while its deadline runs: comments on a traffic proposal are taken for 30 days after it.
"""

import datetime as dt
import hashlib
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from . import config, db
from .obvody import ObvodFilter, ObvodParam
from .spolecne import cas

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)

VYHLED = 60             # days ahead „co začíná a končí“ reaches; a deadline is shown however far it is
DEJE_SE = {"doprava", "energie", "stavby", "prostredi", "jednani", "volby", "ostatni"}    # clusters whose period is an event
NABIDKY = {"zakazka"}   # kinds of records whose end is the last day for offers


def _den(s) -> dt.date | None:
    if isinstance(s, dt.datetime):
        return cas.mistni(s).date()
    if isinstance(s, dt.date):
        return s
    try:
        return dt.date.fromisoformat((s or "")[:10])
    except (TypeError, ValueError):
        return None


def za(den: dt.date, dnes: dt.date) -> str:
    """'dnes', 'zítra', 'za 5 dní'."""
    n = (den - dnes).days
    return "dnes" if n == 0 else "zítra" if n == 1 else f"za {n} {'dny' if n < 5 else 'dní'}"


def _id(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _udalost(od: dt.date | None, do: dt.date | None, dnes: dt.date) -> tuple[dt.date, str] | None:
    """The next thing that happens within VYHLED days: its start when it is ahead, else its end."""
    konec = dnes + dt.timedelta(days=VYHLED)
    if od and dnes <= od <= konec:
        return od, "jen tento den" if od == do else "začíná"
    if do and dnes <= do <= konec and (od is None or od <= dnes):
        return do, "končí"
    return None


def _deska(n: dict) -> str:
    """„Úřední deska“, with whose it is where there are more of them."""
    from .uredni_deska.source import BOARDS, BY_ID
    b = BY_ID.get(n.get("board"))
    return f"Úřední deska: {b.short}" if b and len(BOARDS) > 1 else "Úřední deska"


def z_oznameni(rows: list[dict], dnes: dt.date) -> tuple[list[dict], list[dict]]:
    """(deadlines, events) of notices: rows of uredni_deska.queries with `digest` and `measure`."""
    stihnout, deje = [], []
    for n in rows:
        d, m = n.get("digest"), n.get("measure")
        if n["kind"] == "doruceni" or n.get("redacted") or (d and d.get("cluster") == "doruceni"):
            continue
        spolecne = {"url": f"/radnice/uredni-deska/{n['id']}", "zdroj": _deska(n), "puvod": n.get("url"), "nazev": d["headline"] if d else n["title"],
                    "kde": (d or {}).get("where")}
        a = (d or {}).get("action") or {}
        do = _den(a.get("deadline"))
        if do and do >= dnes:
            stihnout.append({**spolecne, "id": _id(n["id"], "lhuta"), "den": do, "co": a["what"], "jak": a.get("how")})
        if n.get("removed_at"):
            continue
        if d and d.get("cluster") in DEJE_SE:
            p = d.get("period") or {}
            od, do = _den(p.get("from")), _den(p.get("to"))
        elif m and not d:
            od, do = _den(m.get("valid_from")), _den(m.get("valid_to"))
        else:
            continue
        if u := _udalost(od, do, dnes):
            deje.append({**spolecne, "id": _id(n["id"], "deje"), "den": u[0], "co": u[1], "od": od, "do": do, "skupina": (d or {}).get("cluster")})
    return stihnout, deje


def ze_zaznamu(rows: list[dict], nazvy: dict[str, str], dnes: dt.date) -> tuple[list[dict], list[dict]]:
    """The same of the sources' records."""
    stihnout, deje = [], []
    for r in rows:
        od, do = _den(r["plati_od"]), _den(r["plati_do"])
        spolecne = {"url": r["url"] or "/novinky", "zdroj": nazvy.get(r["zdroj"], r["zdroj"]), "nazev": r["titulek"] or "Bez názvu",
                    "kde": r.get("adresa")}
        if r["druh"] in NABIDKY:
            if do and do >= dnes:
                stihnout.append({**spolecne, "id": _id(r["zdroj"], r["klic"], "lhuta"), "den": do, "co": "Podat nabídku", "jak": None})
        elif u := _udalost(od, do, dnes):
            deje.append({**spolecne, "id": _id(r["zdroj"], r["klic"], "deje"), "den": u[0], "co": u[1], "od": od, "do": do})
    return stihnout, deje


def _oznameni(obvod: ObvodFilter, dnes: dt.date) -> list[dict]:
    from .uredni_deska import queries as q
    with db.pool().connection() as conn:
        rows = conn.execute(
            f"""SELECT {q.COLUMNS} FROM notices n WHERE {q.NOT_MEMBER} AND NOT n.redacted AND n.kind <> 'doruceni'
                AND (n.removed_at IS NULL OR EXISTS (SELECT 1 FROM notice_digests d WHERE d.notice_id = n.id AND d.status = 'published'
                                                     AND d.data->'action'->>'deadline' >= %s))""", (dnes.isoformat(),)).fetchall()
    return [n for n in rows if q.tyka_se(n, obvod)]


def _zaznamy(obvod: ObvodFilter, dnes: dt.date) -> list[dict]:
    from .uredni_deska.source import BY_ID
    from .zdroje import queries as q
    zdroje = [z for z in q.zapnute() if z not in BY_ID]       # the boards' records are notices already
    kde, args = "", [zdroje, dnes, dnes]
    if not obvod.whole_town:
        kde = "AND (jednotky = '{}' OR jednotky && %s)"
        args.append(list(obvod.ids))
    with db.pool().connection() as conn:
        return conn.execute(f"""SELECT {q.COLUMNS} FROM zaznamy WHERE stav = 'aktivni' AND zdroj = ANY(%s) AND NOT druh = ANY('{{akce,jednani,svoz,vypadek}}')
                                AND (plati_od >= %s OR plati_do >= %s) {kde}""", args).fetchall()


def terminy(obvod: ObvodFilter, dnes: dt.date | None = None) -> tuple[list[dict], list[dict]]:
    """(stihnout, deje_se), each by its day; the same thing posted twice once."""
    dnes = dnes or cas.dnes()
    a, b = z_oznameni(_oznameni(obvod, dnes), dnes)
    c, d = ze_zaznamu(_zaznamy(obvod, dnes), {z.id: z.nazev for z in config.get().zdroje}, dnes)
    out = []
    for rows in (a + c, b + d):
        videno, cele = set(), []
        for r in sorted(rows, key=lambda r: (r["den"], r["nazev"])):
            klic = (r["den"], r["co"], " ".join(r["nazev"].lower().split()))
            if klic not in videno:
                videno.add(klic)
                cele.append({**r, "za": za(r["den"], dnes), "brzy": (r["den"] - dnes).days <= 7})
        out.append(cele)
    return out[0], out[1]


def nejblizsi(obvod: ObvodFilter, kolik: int = 3) -> list[dict]:
    """The next deadlines for the front page; none when they can't be read."""
    try:
        return terminy(obvod)[0][:kolik]
    except Exception:
        log.exception("terminy")
        return []


# --- calendar ---------------------------------------------------------------------------------

def _radek(s: str) -> str:
    """One content line of iCalendar, folded at 75 bytes (RFC 5545, 3.1)."""
    out, cast = [], b""
    for ch in s:
        b = ch.encode()
        if len(cast) + len(b) > (75 if not out else 74):
            out.append(cast.decode())
            cast = b""
        cast += b
    return "\r\n ".join([*out, cast.decode()])


def _text(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def ics(rows: list[dict], nazev: str, base: str, ted: dt.datetime | None = None) -> str:
    """All-day events; a deadline reminds three days ahead at nine in the morning."""
    host = base.split("//")[-1].split("/")[0]
    razitko = f"{(ted or cas.ted()).astimezone(dt.UTC):%Y%m%dT%H%M%SZ}"
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{_text(host)}//terminy//CS", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           f"X-WR-CALNAME:{_text(nazev)}"]
    for r in rows:
        url = base + r["url"] if r["url"].startswith("/") else r["url"]
        popis = "\n".join(x for x in (r["nazev"], r.get("jak"), f"Podrobnosti: {url}", "Závazné je vždy úřední znění.") if x)
        lhuta = "jak" in r
        out += ["BEGIN:VEVENT", f"UID:{r['id']}@{host}", f"DTSTAMP:{razitko}", f"DTSTART;VALUE=DATE:{r['den']:%Y%m%d}",
                f"DTEND;VALUE=DATE:{r['den'] + dt.timedelta(days=1):%Y%m%d}",
                "SUMMARY:" + _text(f"Poslední den: {r['co']}" if lhuta else f"{r['nazev']} ({r['co']})"),
                "DESCRIPTION:" + _text(popis), f"URL:{url}", "TRANSP:TRANSPARENT"]
        if r.get("kde"):
            out.append("LOCATION:" + _text(r["kde"]))
        if lhuta:
            out += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + _text(f"Za 3 dny: {r['co']}"), "TRIGGER:-P2DT15H", "END:VALARM"]
        out.append("END:VEVENT")
    return "\r\n".join(_radek(x) for x in [*out, "END:VCALENDAR"]) + "\r\n"


def _ics(rows: list[dict], name: str) -> Response:
    from .web.render import tpl
    g = tpl.env.globals
    return Response(ics(rows, f"{config.get().portal.nazev}: termíny", g["PUBLIC_URL"]), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'inline; filename="{name}.ics"'})


# --- pages ------------------------------------------------------------------------------------

@pages.get("/radnice/terminy", response_class=HTMLResponse)
def terminy_page(request: Request, obvod: ObvodParam):
    from .uredni_deska import queries as q
    from .web.render import tpl
    try:
        (stihnout, deje), karty, chyba = terminy(obvod), q.has_cards(), False
    except Exception:          # no database: say so instead of an error page
        log.exception("terminy")
        stihnout, deje, karty, chyba = [], [], True, True
    return tpl.TemplateResponse(request, "terminy.html", {"stihnout": stihnout, "deje": deje, "obvod_filtr": obvod, "karty": karty,
                                                          "chyba": chyba, "vyhled": VYHLED})


@pages.get("/radnice/terminy.ics")
def terminy_ics(obvod: ObvodParam):
    """The deadlines as a calendar to subscribe to; it keeps itself up to date."""
    return _ics(terminy(obvod)[0], "terminy")


@pages.get("/radnice/terminy/{tid}.ics")
def termin_ics(tid: str):
    from .obvody import WHOLE_TOWN
    rows = [r for skupina in terminy(WHOLE_TOWN) for r in skupina if r["id"] == tid]
    if not rows:
        raise HTTPException(404)
    return _ics(rows[:1], f"termin-{rows[0]['den']:%Y-%m-%d}")
