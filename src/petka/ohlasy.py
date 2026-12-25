"""What readers tell the administrator (docs/ZLEPSENI.md, 34 a 35).

- `/nahlasit?stranka=/radnice/uredni-deska/…` – „Něco je tu špatně“: what kind of mistake and, if they
  want, a few words. No name, no address; the page works without JavaScript.
- `nenaslo(q)` – words the portal's search found nothing for: the word, the day and a count. What looks
  like a contact or a number of a person is not kept, and the administrator sees only words searched
  for more than once, so that one reader's one-off query (perhaps a name) stays unread.

Both are kept for `DNU` days (reports from the day they were dealt with) and then deleted (`uklid`, run
by the watchdog). The limit on reports counts addresses in memory only, like the sign-in's.
"""

import logging
import re

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import db
from .web.relace import Pokusy

log = logging.getLogger(__name__)
pages = APIRouter(include_in_schema=False)

DNU = 90
DELKA = 1000                     # characters of a report
SLOV_DENNE = 500                 # different words a day: a flood of nonsense must not fill the table
DRUHY = {"chyba": "Text neodpovídá skutečnosti", "termin": "Špatné datum, čas nebo místo",
         "osobni": "Jsou tu osobní údaje, které tu být nemají", "jine": "Něco jiného"}
_STRANKA = re.compile(r"/[\w/.%~-]{0,300}")
limit = Pokusy(na_adresu=5, celkem=100, okno=60 * 60)


# --- reports ----------------------------------------------------------------------------------

def _nazev(stranka: str) -> str | None:
    """What the page reported is about: the card's or the notice's title, a resolution's title."""
    kus = stranka.rstrip("/").rsplit("/", 1)
    with db.pool().connection() as conn:
        if kus[0] == "/radnice/uredni-deska":
            r = conn.execute("""SELECT coalesce(d.data->>'headline', n.title) AS t FROM notices n
                                LEFT JOIN notice_digests d ON d.notice_id = n.id AND d.status = 'published'
                                WHERE n.id = %s AND n.kind <> 'doruceni'""", (kus[1],)).fetchone()
        elif kus[0] == "/radnice/usneseni":
            r = conn.execute("SELECT coalesce(title, uid) AS t FROM resolutions WHERE uid = %s", (kus[1],)).fetchone()
        else:
            r = None
    return r["t"][:300] if r and r["t"] else None


def nahlas(stranka: str, druh: str, text: str = "") -> int:
    with db.pool().connection() as conn:
        return conn.execute("INSERT INTO hlaseni (stranka, nazev, druh, text) VALUES (%s, %s, %s, %s) RETURNING id",
                            (stranka, _nazev(stranka), druh, text.strip()[:DELKA] or None)).fetchone()["id"]


def cekaji() -> list[dict]:
    """Reports nobody has dealt with; those about personal data first."""
    with db.pool().connection() as conn:
        return conn.execute("SELECT * FROM hlaseni WHERE vyrizeno IS NULL ORDER BY druh = 'osobni' DESC, vytvoreno DESC").fetchall()


def vyrizene(kolik: int = 20) -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute("SELECT * FROM hlaseni WHERE vyrizeno IS NOT NULL ORDER BY vyrizeno DESC LIMIT %s", (kolik,)).fetchall()


def vyrid(hid: int, kdo: str) -> bool:
    with db.pool().connection() as conn:
        return conn.execute("UPDATE hlaseni SET vyrizeno = now(), vyridil = %s WHERE id = %s AND vyrizeno IS NULL", (kdo, hid)).rowcount > 0


# --- words not found --------------------------------------------------------------------------

def slovo(q: str) -> str | None:
    """A query as it may be kept, or None: a contact, a number of a person or a file, a whole sentence."""
    q = " ".join(q.lower().split())
    if not 2 < len(q) <= 60 or len(q.split()) > 5 or "@" in q or sum(c.isdigit() for c in q) > 4 or not re.search(r"[^\W\d_]{3}", q):
        return None
    return q


def nenaslo(q: str) -> None:
    """Count a search without a result; it must never spoil the page."""
    if not (s := slovo(q)):
        return
    try:
        with db.pool().connection() as conn:
            conn.execute("""INSERT INTO nenalezeno (slovo, den) SELECT %(s)s, current_date
                            WHERE (SELECT count(*) FROM nenalezeno WHERE den = current_date) < %(n)s
                               OR EXISTS (SELECT 1 FROM nenalezeno WHERE den = current_date AND slovo = %(s)s)
                            ON CONFLICT (slovo, den) DO UPDATE SET pocet = nenalezeno.pocet + 1""", {"s": s, "n": SLOV_DENNE})
    except Exception:
        log.exception("nenalezené hledání")


def nenalezena(kolik: int = 50) -> list[dict]:
    """Words searched for at least twice without a result, the most wanted first."""
    with db.pool().connection() as conn:
        return conn.execute("""SELECT slovo, sum(pocet)::int AS pocet, max(den) AS naposledy FROM nenalezeno
                               GROUP BY slovo HAVING sum(pocet) > 1 ORDER BY sum(pocet) DESC, max(den) DESC LIMIT %s""", (kolik,)).fetchall()


def uklid(conn) -> None:
    conn.execute("DELETE FROM hlaseni WHERE vyrizeno < now() - make_interval(days => %s)", (DNU,))
    conn.execute("DELETE FROM nenalezeno WHERE den < current_date - %s::int", (DNU,))


# --- the reader's page ------------------------------------------------------------------------

def _stranka(s: str) -> str:
    s = s.split("?")[0]
    return s if _STRANKA.fullmatch(s) and not s.startswith(("//", "/admin")) else "/"


def _page(request: Request, stranka: str, status: int = 200, headers: dict | None = None, **ctx):
    from .web.render import tpl
    stranka = _stranka(stranka)
    try:
        nazev = _nazev(stranka)
    except Exception:
        nazev = None
    return tpl.TemplateResponse(request, "nahlasit.html", {
        "stranka": stranka, "nazev": nazev, "DRUHY": DRUHY, "DELKA": DELKA, "druh": "chyba", "text": "", "chyba": None, "hotovo": False, **ctx},
        status_code=status, headers={"X-Robots-Tag": "noindex", "Cache-Control": "no-store", **(headers or {})})


@pages.get("/nahlasit", response_class=HTMLResponse)
def nahlasit(request: Request, stranka: str = "/"):
    return _page(request, stranka)


@pages.post("/nahlasit", response_class=HTMLResponse)
def nahlasit_odeslat(request: Request, stranka: str = Form("/"), druh: str = Form(""), text: str = Form(""), web: str = Form("")):
    from .web.admin import _own_origin
    _own_origin(request)
    if druh not in DRUHY:
        raise HTTPException(422, "Neznámý druh hlášení.")
    if web:                                      # a field people don't see: a robot filled it in
        return _page(request, stranka, hotovo=True)
    if wait := limit.zkus(request.client.host if request.client else None):
        return _page(request, stranka, 429, {"Retry-After": str(wait)}, druh=druh, text=text[:DELKA],
                     chyba=f"Teď přišlo příliš mnoho hlášení. Zkuste to prosím za {-(-wait // 60)} min.")
    try:
        nahlas(_stranka(stranka), druh, text)
    except Exception:
        log.exception("hlášení")
        return _page(request, stranka, 503, druh=druh, text=text[:DELKA], chyba="Hlášení se nepodařilo uložit. Zkuste to prosím za chvíli.")
    return _page(request, stranka, hotovo=True)
