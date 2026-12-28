"""Downloading configured sources and storing their records (petka.zdroje, ADR 0004).

`zkusit` downloads and maps without touching the database: what the admin's "Vyzkoušet" and
`petka zdroj vyzkouset` show. `stahnout` stores: upsert of every record, a record gone from the
source is marked `sejmuto` (or kept, `po_zmizeni`), and a download with fewer than `min_podil`
of the last count is refused as an outage (the last good records stay).
"""

import datetime as dt
import hashlib
import json
import logging
import re
from dataclasses import dataclass

import httpx

from .. import config
from ..spolecne import cas
from .formaty import FormatError, Zaznam, records
from .model import Zdroj

log = logging.getLogger(__name__)
REDACTED_TITLE = "Oznámení o doručení písemnosti (adresáta po sejmutí neuvádíme)"


def redact(conn, zid: str) -> int:
    """A delivery notice taken down keeps only that it existed: no name, no files, no numbers."""
    return conn.execute(
        """UPDATE zaznamy SET titulek = %s, text = NULL, url = NULL,
                  atributy = atributy - 'dokumenty' - 'cislo_jednaci' - 'spisova_znacka'
           WHERE zdroj = %s AND stav = 'sejmuto' AND atributy->>'typ' = 'doruceni' AND titulek <> %s""",
        (REDACTED_TITLE, zid, REDACTED_TITLE)).rowcount


class Vypadek(RuntimeError):
    """The source answered with much less than last time: not stored."""


@dataclass
class Vysledek:
    zdroj: str
    pocet: int
    nove: int = 0
    zmenene: int = 0
    sejmute: int = 0
    nezmeneno: bool = False      # 304: the source says nothing changed


def zdroje() -> list[Zdroj]:
    return list(config.get().zdroje)


def podle_id(zid: str) -> Zdroj:
    for z in zdroje():
        if z.id == zid:
            return z
    raise KeyError(f"neznámý zdroj {zid!r}; známé: {', '.join(z.id for z in zdroje()) or 'žádné'}")


# what doesn't change the records: names and terms for people, when it runs, how long to wait
_BEZ_VLIVU = {"nazev", "rozvrh", "citace", "licence", "stranka", "zapnuto", "min_podil"}


def otisk(z: Zdroj) -> str:
    """The fingerprint of how a source is downloaded and mapped. Only what differs from the defaults,
    so a new setting in the code changes nothing; secrets (${…}) by their name, never their value."""
    d = z.model_dump(mode="json", exclude_defaults=True, exclude=_BEZ_VLIVU)
    d["stahovani"].pop("timeout", None)
    popis = config.bez_hodnot(json.dumps(d, sort_keys=True, ensure_ascii=False))
    return hashlib.sha256(popis.encode()).hexdigest()


def s_datem(v: str) -> str:
    """A parameter with today's date in it: `{dnes}`, `{dnes:%d.%m.%Y}`."""
    return re.sub(r"{dnes(?::([^{}]+))?}", lambda m: cas.dnes().strftime(m[1] or "%Y-%m-%d"), v)


def download(z: Zdroj, client: httpx.Client | None = None, etag: str | None = None,
             last_modified: str | None = None) -> httpx.Response:
    headers = {"User-Agent": config.user_agent(), **z.stahovani.hlavicky}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=z.stahovani.timeout)
    try:
        r = client.get(z.stahovani.url, params={k: s_datem(v) for k, v in z.stahovani.parametry.items()} or None, headers=headers)
        if r.status_code != 304:
            r.raise_for_status()
        return r
    finally:
        if own:
            client.close()


def _lidsky(e: Exception) -> str:
    """What went wrong with a download, for the person who set the source up."""
    if isinstance(e, httpx.HTTPStatusError):
        kod, kde = e.response.status_code, e.request.url.host
        proc = {401: "vyžaduje přihlášení", 403: "odmítl přístup", 404: "tuhle adresu nezná", 410: "tuhle stránku zrušil",
                429: "hlásí příliš mnoho dotazů, zkuste to později"}.get(
                    kod, "má teď výpadek, zkuste to později" if kod >= 500 else "požadavek odmítl")
        return f"Server {kde} {proc} (HTTP {kod})."
    if isinstance(e, httpx.TimeoutException):
        return "Server neodpověděl včas. Zkuste to později."
    if isinstance(e, httpx.ConnectError):
        return f"K serveru se nejde připojit; zkontrolujte adresu ({e})."
    return str(e)


def zkusit(z: Zdroj, client: httpx.Client | None = None, limit: int = 20) -> dict:
    """Download and map, store nothing: {"pocet", "zaznamy" (the first `limit`), "chyba"}."""
    try:
        r = download(z, client)
        recs = records(r.content, z, r.encoding)
    except (httpx.HTTPError, FormatError) as e:
        return {"zdroj": z.id, "pocet": 0, "zaznamy": [], "chyba": _lidsky(e)}
    return {"zdroj": z.id, "pocet": len(recs), "zaznamy": [x.json() for x in recs[:limit]], "chyba": None}


def _upsert(conn, recs: list[Zaznam], now: dt.datetime) -> tuple[int, int]:
    nove = zmenene = 0
    for r in recs:
        row = conn.execute(
            """INSERT INTO zaznamy (zdroj, klic, druh, titulek, text, url, zverejneno, plati_od, plati_do, lat, lon, adresa,
                                    jednotky, atributy, stav, prvni, zmeneno, videno)
               VALUES (%(zdroj)s, %(klic)s, %(druh)s, %(titulek)s, %(text)s, %(url)s, %(zverejneno)s, %(plati_od)s,
                       %(plati_do)s, %(lat)s, %(lon)s, %(adresa)s, %(jednotky)s, %(atributy)s, 'aktivni', %(now)s,
                       %(now)s, %(now)s)
               ON CONFLICT (zdroj, klic) DO UPDATE SET
                 druh = EXCLUDED.druh, titulek = EXCLUDED.titulek, text = EXCLUDED.text, url = EXCLUDED.url,
                 zverejneno = EXCLUDED.zverejneno, plati_od = EXCLUDED.plati_od, plati_do = EXCLUDED.plati_do, lat = EXCLUDED.lat,
                 lon = EXCLUDED.lon, adresa = EXCLUDED.adresa, jednotky = EXCLUDED.jednotky,
                 atributy = EXCLUDED.atributy, stav = 'aktivni', videno = EXCLUDED.videno,
                 zmeneno = CASE WHEN (zaznamy.titulek, zaznamy.text, zaznamy.url, zaznamy.plati_od, zaznamy.plati_do,
                                      zaznamy.atributy, zaznamy.stav)
                                     IS DISTINCT FROM (EXCLUDED.titulek, EXCLUDED.text, EXCLUDED.url, EXCLUDED.plati_od,
                                                       EXCLUDED.plati_do, EXCLUDED.atributy, 'aktivni')
                                THEN EXCLUDED.zmeneno ELSE zaznamy.zmeneno END
               RETURNING (xmax = 0) AS inserted, zmeneno = %(now)s AS changed""",
            {**r.__dict__, "atributy": json.dumps(r.atributy, ensure_ascii=False, default=str), "now": now},
        ).fetchone()
        if row["inserted"]:
            nove += 1
        elif row["changed"]:
            zmenene += 1
    return nove, zmenene


def stahnout(z: Zdroj, conn, client: httpx.Client | None = None, force: bool = False,
             now: dt.datetime | None = None) -> Vysledek:
    """Download source `z` and store its records in one transaction; the run goes to zdroje_behy.
    Asks only for a change (ETag), unless the source's configuration changed since the last run."""
    now = now or dt.datetime.now(dt.UTC)
    last = conn.execute("""SELECT etag, last_modified, pocet, otisk FROM zdroje_behy
                           WHERE zdroj = %s AND ok ORDER BY zacatek DESC LIMIT 1""", (z.id,)).fetchone() or {}
    ot = otisk(z)
    stejny = last.get("otisk") == ot
    zmena = bool(last.get("otisk")) and not stejny      # None: a run from before fingerprints, unknown
    run = conn.execute("INSERT INTO zdroje_behy (zdroj, zacatek, otisk) VALUES (%s, %s, %s) RETURNING id",
                       (z.id, now, ot)).fetchone()["id"]
    conn.commit()
    try:
        podminene = stejny and not force
        r = download(z, client, last.get("etag") if podminene else None, last.get("last_modified") if podminene else None)
        if r.status_code == 304:
            res = Vysledek(z.id, last.get("pocet") or 0, nezmeneno=True)
        else:
            recs = records(r.content, z, r.encoding)
            before = last.get("pocet") or 0
            # a new mapping may rightly give fewer records, but hardly none at all
            malo = (not recs and z.min_podil > 0) if zmena else len(recs) < z.min_podil * before
            if not force and before >= 10 and malo:
                raise Vypadek(f"{z.id}: {len(recs)} záznamů proti {before} minule (pod {z.min_podil:.0%}), "
                              "neuloženo; po skutečném úbytku spusťte s --force")
            with conn.transaction():
                nove, zmenene = _upsert(conn, recs, now)
                sejmute = 0
                if z.po_zmizeni == "sejmout":
                    sejmute = conn.execute("""UPDATE zaznamy SET stav = 'sejmuto', zmeneno = %s
                                              WHERE zdroj = %s AND stav = 'aktivni' AND videno < %s""",
                                           (now, z.id, now)).rowcount
                redact(conn, z.id)
            res = Vysledek(z.id, len(recs), nove, zmenene, sejmute)
        conn.execute("""UPDATE zdroje_behy SET konec = now(), ok = true, pocet = %s, nove = %s, zmenene = %s,
                        sejmute = %s, etag = %s, last_modified = %s WHERE id = %s""",
                     (res.pocet, res.nove, res.zmenene, res.sejmute,
                      r.headers.get("etag") or (last.get("etag") if res.nezmeneno else None),
                      r.headers.get("last-modified") or (last.get("last_modified") if res.nezmeneno else None), run))
        conn.commit()
        return res
    except Exception as e:
        conn.rollback()
        conn.execute("UPDATE zdroje_behy SET konec = now(), ok = false, chyba = %s WHERE id = %s", (_lidsky(e)[:2000], run))
        conn.commit()
        raise
