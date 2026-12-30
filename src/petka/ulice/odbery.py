"""Můj přehled by e-mail: one summary in the morning, only when there is something in it.

An address follows nothing until its owner confirms from the mailbox (`potvrd`): a request only waits (`ceka`), so whoever
types somebody else's address neither subscribes them nor changes what they follow. Every message carries the token of the
address: with it the choice changes or the whole row is deleted, no account and no password. What was already sent is
kept by the events' keys, as with notifications (petka.ulice.push)."""

import datetime as dt
import logging
import secrets
from typing import Callable

from .. import config, posta
from ..spolecne.slova import plural
from . import feed

log = logging.getLogger(__name__)
PLATI = dt.timedelta(hours=48)          # a confirmation link
ZNOVU = dt.timedelta(minutes=5)         # between two confirmations to one address
DENNE = 3                               # confirmations to one address a day
ODMITNUTI = 5                           # refused by the mail server so many times in a row: gone
MESTO_NEJVYS = 12                       # news of the whole town in one message


# --- subscribing ------------------------------------------------------------------------------------------------

def zadej(conn, email: str, obvod: str, streets: list[str], kinds: list[str], now: dt.datetime) -> str | None:
    """Keep the request until it is confirmed; the token for the link, or None when the address has had enough of them."""
    r = conn.execute("SELECT id, vyzvano FROM odbery WHERE email = %s FOR UPDATE", (email,)).fetchone()
    drive = [t for t in (r["vyzvano"] if r else []) if now - t < dt.timedelta(days=1)]
    if len(drive) >= DENNE or any(now - t < ZNOVU for t in drive):
        return None
    from psycopg.types.json import Jsonb
    token = secrets.token_urlsafe(24)        # of a new address also its lasting one: the link in the mail opens its settings later
    conn.execute("""INSERT INTO odbery (email, token, ceka, ceka_token, ceka_do, vyzvano) VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (email) DO UPDATE SET ceka = EXCLUDED.ceka, ceka_token = EXCLUDED.ceka_token, ceka_do = EXCLUDED.ceka_do, vyzvano = EXCLUDED.vyzvano,
                      token = CASE WHEN odbery.potvrzeno IS NULL THEN EXCLUDED.token ELSE odbery.token END""",
                 (email, token, Jsonb({"obvod": obvod, "streets": streets, "kinds": kinds}), token, now + PLATI, [*drive, now]))
    return token


def najdi(conn, token: str, now: dt.datetime) -> dict | None:
    """The row of a link; `k_potvrzeni`: the link of a request that still waits."""
    if not 20 <= len(token) <= 60:
        return None
    r = conn.execute("SELECT * FROM odbery WHERE token = %s AND potvrzeno IS NOT NULL OR ceka_token = %s AND ceka_do > %s", (token, token, now)).fetchone()
    return r and {**r, "k_potvrzeni": r["ceka_token"] == token}


def _vyber(r: dict, src: feed.Sources, jmena: dict[str, str]) -> list[tuple[str, str]]:
    return [(jmena[s], s) for s in r["streets"] if s in jmena]


def _oznac(conn, odber: int, klice: list[str]) -> None:
    if klice:
        conn.execute("INSERT INTO odbery_poslane (odber, key) SELECT %s, unnest(%s::text[]) ON CONFLICT DO NOTHING", (odber, klice))


def nastav(conn, odber: int, obvod: str, streets: list[tuple[str, str]], kinds: list[str], src: feed.Sources, now: dt.datetime) -> None:
    """The choice of a confirmed address; what is there now counts as known."""
    conn.execute("""UPDATE odbery SET obvod = %s, streets = %s, kinds = %s, potvrzeno = coalesce(potvrzeno, %s), ceka = NULL, ceka_token = NULL, ceka_do = NULL
                    WHERE id = %s""", (obvod, [s for _, s in streets], kinds, now, odber))
    _oznac(conn, odber, feed.klice(feed.events(streets, src, now, set(kinds), pripominky=True, limit=None)))


def zrus(conn, token: str) -> bool:
    """Delete the address with everything kept about it."""
    return conn.execute("DELETE FROM odbery WHERE token = %s OR ceka_token = %s AND potvrzeno IS NULL", (token, token)).rowcount > 0


def zrus_adresu(conn, email: str) -> bool:
    """The same for the administrator, when somebody writes to them."""
    return conn.execute("DELETE FROM odbery WHERE email = %s", (email,)).rowcount > 0


def uklid(conn, now: dt.datetime) -> None:
    conn.execute("DELETE FROM odbery WHERE potvrzeno IS NULL AND ceka_do < %s", (now,))
    conn.execute("UPDATE odbery SET ceka = NULL, ceka_token = NULL, ceka_do = NULL WHERE ceka_do < %s", (now,))
    conn.execute("DELETE FROM odbery_poslane WHERE at < %s", (now - dt.timedelta(days=feed.WINDOW + 7),))


# --- the messages -----------------------------------------------------------------------------------------------

def odkazy(base: str, token: str) -> dict[str, str]:
    return {"sprava": f"{base}/muj-prehled/e/{token}", "zrusit": f"{base}/muj-prehled/e/{token}/zrusit"}


def _kdo() -> str:
    p = config.get().portal
    return f"Posílá {p.nazev}" + (f", správce {p.spravce}" if p.spravce else "") + (f", {p.kontakt}" if p.kontakt else "") + "."


def potvrzeni(base: str, token: str, ulice: list[str], druhy: list[str]) -> tuple[str, str, str]:
    """(subject, text, HTML) of the request to confirm."""
    p, url = config.get().portal, f"{base}/muj-prehled/e/{token}"
    co = [f"Ulice: {', '.join(ulice)}"] if ulice else []
    co.append("Co: " + ", ".join(druhy))
    proc = "Někdo, nejspíš vy, zadal tuhle adresu na portálu. Když jste to nebyli vy, nic nedělejte: bez potvrzení nic posílat nebudeme a adresu do dvou dnů smažeme."
    text = f"Potvrďte ranní souhrn\n\n{chr(10).join(co)}\n\nPotvrdit: {url}\n\n{proc}\n\n{_kdo()}\n"
    telo = "".join(f'<p style="margin:0 0 4px">{posta._e(x)}</p>' for x in co) + posta.tlacitko(url, "Potvrdit odběr") + \
        '<p style="margin:0">Souhrn chodí nejvýš jednou denně ráno, a jen když je v něm co číst.</p>'
    return f"Potvrďte ranní souhrn z portálu {p.nazev}", text, posta.ramec("Potvrďte ranní souhrn", "Zbývá jedno klepnutí.", telo, f"{posta._e(proc)}<br><br>{posta._e(_kdo())}")


def _nazev(e: feed.Event) -> str:
    """The event under its street's heading, so without the street."""
    s = e.sub.removeprefix(f"{e.street}, ") if e.street else e.title
    return s[:1].upper() + s[1:]


def _popis(e: feed.Event) -> str:
    if e.kind in ("zaznam", "mesto"):
        t = " ".join((e.text or "").split())
        return "" if t.startswith("Záznam ze zdroje") else t if len(t) <= 170 else t[:169].rsplit(" ", 1)[0] + "…"
    return e.text if e.kind in ("vypadek", "pripominka") else ""


def souhrn(new: list[feed.Event], base: str, token: str) -> tuple[str, str, str]:
    """(subject, text, HTML) of the morning summary."""
    p, od = config.get().portal, odkazy(base, token)
    new = feed.k_odeslani(new)
    hned = [e for e in new if e.kind == "pripominka" or e.kind == "vypadek" and e.now]
    zbytek = [e for e in new if e not in hned]
    casti = [("Dnes a zítra", hned)] if hned else []
    casti += [(u, [e for e in zbytek if e.street == u]) for u in dict.fromkeys(e.street for e in zbytek if e.street)]
    mesto = [e for e in zbytek if not e.street]
    if mesto:
        casti.append(("Celé město", mesto[:MESTO_NEJVYS]))
    n, prvni = len(new), (hned or new)[0]
    predmet = prvni.title if n == 1 else f"{prvni.title} a {n - 1} {plural(n - 1, 'další novinka', 'další novinky', 'dalších novinek')}" if hned else \
        f"{n} {plural(n, 'novinka', 'novinky', 'novinek')}: " + ", ".join(u for u, _ in casti)
    nadpis = "Co je nového ve vašich ulicích" if any(e.street for e in new) else "Co je nového ve městě"
    text, telo = [nadpis, ""], []
    for jmeno, evs in casti:
        text += [jmeno.upper(), ""]
        telo.append(f'<h2 style="margin:24px 0 4px;padding:0 0 6px;border-bottom:2px solid;font-size:18px">{posta._e(jmeno)}</h2>')
        for e in evs:
            url, nazev, popis = e.path if e.path.startswith("http") else base + e.path, e.title if jmeno == "Dnes a zítra" else _nazev(e), _popis(e)
            zdroj = f"zdroj: {e.source}" if e.source else f"{e.head}, {e.at.day}. {e.at.month}."
            text += [f"* {nazev}", *([f"  {popis}"] if popis else []), f"  {zdroj}", f"  {url}", ""]
            telo.append(f'<div style="padding:10px 0;border-bottom:1px solid #d6dbe0"><b>{posta.odkaz(url, nazev)}</b>'
                        + (f'<div style="margin:3px 0 0">{posta._e(popis)}</div>' if popis else "") + f'<div style="font-size:14px;color:#555555">{posta._e(zdroj)}</div></div>')
    if len(mesto) > MESTO_NEJVYS:
        text += [f"A dalších {len(mesto) - MESTO_NEJVYS}: {base}/novinky", ""]
        telo.append(f'<p>{posta.odkaz(base + "/novinky", f"A dalších {len(mesto) - MESTO_NEJVYS} v Novinkách")}</p>')
    pozn = "Závazné je vždy to, co uvádí původní zdroj." + (f" {feed.ATTRIBUTION}" if any(e.kind == "uzavirka" for e in new) else "")
    text += ["--", pozn, f"Změnit výběr: {od['sprava']}", f"Odhlásit: {od['zrusit']}", _kdo()]
    paticka = f"{posta._e(pozn)}<br><br>{posta.odkaz(od['sprava'], 'Změnit výběr')} &nbsp;·&nbsp; {posta.odkaz(od['zrusit'], 'Odhlásit')}<br><br>{posta._e(_kdo())}"
    return predmet, "\n".join(text) + "\n", posta.ramec(nadpis, f"{p.nazev}: {prvni.title}", "".join(telo), paticka)


def rozesli(conn, posli: Callable, sources: Callable[[str], feed.Sources], names: Callable[[str], dict[str, str]], base: str, now: dt.datetime,
            uloz: Callable[[], None] = lambda: None) -> dict:
    """The morning round: every confirmed address what is new for it. Those who waited longest go first, so that a daily
    limit of the mail server does not always leave out the same people."""
    out = {"odberu": 0, "poslano": 0, "smazano": 0, "neodeslo": 0}
    src, jmena, chyba = {}, {}, None
    uklid(conn, now)
    uloz()
    for r in conn.execute("SELECT * FROM odbery WHERE potvrzeno IS NOT NULL ORDER BY poslano NULLS FIRST, id").fetchall():
        out["odberu"] += 1
        o = r["obvod"]
        if o not in src:
            src[o], jmena[o] = sources(o), names(o)
        evs = feed.events(_vyber(r, src[o], jmena[o]), src[o], now, set(r["kinds"]), pripominky=True, limit=None)
        uz = {x["key"] for x in conn.execute("SELECT key FROM odbery_poslane WHERE odber = %s", (r["id"],))}
        if not (new := [e for e in evs if not uz & {e.key, *e.also}]):
            continue
        predmet, text, telo = souhrn(new, base, r["token"])
        try:
            posli(r["email"], predmet, text, telo, odkazy(base, r["token"])["zrusit"])
        except posta.Odmitnuto:
            if r["odmitnuto"] + 1 >= ODMITNUTI:
                conn.execute("DELETE FROM odbery WHERE id = %s", (r["id"],))
                out["smazano"] += 1
            else:
                conn.execute("UPDATE odbery SET odmitnuto = odmitnuto + 1 WHERE id = %s", (r["id"],))
                out["neodeslo"] += 1
            uloz()
            continue
        except posta.Chyba as e:
            out["neodeslo"] += 1
            chyba = str(e)
            if out["neodeslo"] >= 5 and not out["poslano"]:
                break                                                       # the server is down or refuses everything
            continue
        _oznac(conn, r["id"], feed.klice(new))
        conn.execute("UPDATE odbery SET poslano = %s, odmitnuto = 0 WHERE id = %s", (now, r["id"]))
        uloz()
        out["poslano"] += 1
    if chyba:
        from ..beh import current
        current().chyba(f"{out['neodeslo']} {plural(out['neodeslo'], 'e-mail neodešel', 'e-maily neodešly', 'e-mailů neodešlo')}: {chyba}. Novinky z nich přijdou příště.")
    return out


def stav() -> dict:
    """For the administration: how many follow, nothing about who."""
    from .. import db
    with db.pool().connection() as conn:
        return conn.execute("""SELECT (SELECT count(*) FROM push_subscriptions) AS push, (SELECT max(sent_at) FROM push_subscriptions) AS push_kdy,
                               count(*) FILTER (WHERE potvrzeno IS NOT NULL) AS email, count(*) FILTER (WHERE potvrzeno IS NULL) AS ceka,
                               max(poslano) AS email_kdy FROM odbery""").fetchone()
