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
from .formaty import FormatError, Zaznam, podrobnosti, records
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


PODROBNE_NEJVIC, PODROBNE_ZNOVU = 40, dt.timedelta(hours=6)      # pages of items read in one run; an unchanged one again after


def _pridej(r: Zaznam, pole: dict) -> None:
    r.text, r.adresa = pole.get("text") or r.text, pole.get("adresa") or r.adresa
    r.atributy = {**r.atributy, **(pole.get("atributy") or {})}


def _otisk_polozky(r: Zaznam) -> str:
    return hashlib.sha256(json.dumps(r.json(), sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:24]


def dopln_podrobnosti(z: Zdroj, recs: list[Zaznam], ulozene: dict[str, dict], now: dt.datetime, client: httpx.Client | None = None,
                      nejvic: int = PODROBNE_NEJVIC) -> dict[str, dict]:
    """Adds to the records what only their own pages say; `ulozene` and the answer: {klic: {otisk, kdy, pole}}. A page is
    read when its item is new or changed, only on the source's own server. One that fails keeps what is known."""
    from urllib.parse import urlsplit
    if not z.podrobnosti:
        return {}
    server, out = urlsplit(z.stahovani.url).netloc, {}
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=min(z.stahovani.timeout, 30))
    try:
        for r in recs:
            ot, u = _otisk_polozky(r), ulozene.get(r.klic) or {}
            if u.get("otisk") == ot and dt.datetime.fromisoformat(u["kdy"]) > now - PODROBNE_ZNOVU:
                out[r.klic] = u
            elif r.url and urlsplit(r.url).netloc == server and nejvic > 0:
                nejvic -= 1
                try:
                    o = client.get(r.url, headers={"User-Agent": config.user_agent()})
                    o.raise_for_status()
                    out[r.klic] = {"otisk": ot, "kdy": now.isoformat(), "pole": podrobnosti(o.content, z, r.url, o.encoding)}
                except (httpx.HTTPError, FormatError) as e:
                    log.warning("%s: podrobnosti %s: %s", z.id, r.url, _lidsky(e))
                    if u:
                        out[r.klic] = {**u, "otisk": ""}            # what is known stays, the next run asks again
            if r.klic in out:
                _pridej(r, out[r.klic].get("pole") or {})
    finally:
        if own:
            client.close()
    return out


def zkusit(z: Zdroj, client: httpx.Client | None = None, limit: int = 20) -> dict:
    """Download and map, store nothing: {"pocet", "zaznamy" (the first `limit`), "chyba"}."""
    try:
        r = download(z, client)
        recs = records(r.content, z, r.encoding)
        dopln_podrobnosti(z, recs[:limit], {}, dt.datetime.now(dt.UTC), client, nejvic=10)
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
            ulozene = {x["klic"]: x["podrobnosti"] for x in conn.execute(
                "SELECT klic, podrobnosti FROM zaznamy WHERE zdroj = %s AND podrobnosti IS NOT NULL", (z.id,)).fetchall()} if z.podrobnosti and stejny else {}
            conn.commit()                    # no transaction stays open while pages are read
            podrobne = dopln_podrobnosti(z, recs, ulozene, now, client)
            with conn.transaction():
                nove, zmenene = _upsert(conn, recs, now)
                for klic, p in podrobne.items():
                    conn.execute("UPDATE zaznamy SET podrobnosti = %s WHERE zdroj = %s AND klic = %s", (json.dumps(p, ensure_ascii=False, default=str), z.id, klic))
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
