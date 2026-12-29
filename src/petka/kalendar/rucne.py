"""Own days of the calendar, added in the administration (/admin/kalendar)."""

import datetime as dt
import re

from .. import db
from .nastaveni import DRUHY

NAZEV, TEXT = 160, 1000


class Chyba(ValueError):
    """What is wrong with the form, for the person."""


def _den(s: str, co: str) -> dt.date:
    try:
        d = dt.date.fromisoformat(s.strip())
    except ValueError:
        raise Chyba(f"{co}: vyberte den.") from None
    if not 2000 <= d.year <= 2100:
        raise Chyba(f"{co}: zkontrolujte rok.")
    return d


def over(f: dict) -> dict:
    """The form's fields as a row; raises Chyba."""
    nazev, text = " ".join(f.get("nazev", "").split()), f.get("text", "").strip()
    if not nazev:
        raise Chyba("Napište název.")
    if len(nazev) > NAZEV or len(text) > TEXT:
        raise Chyba(f"Název smí mít {NAZEV} znaků a popis {TEXT}.")
    if f.get("druh") not in DRUHY:
        raise Chyba("Vyberte druh.")
    od = _den(f.get("od", ""), "Od")
    do = _den(f["do"], "Do") if f.get("do", "").strip() else None
    if do and do < od:
        raise Chyba("Konec je dřív než začátek.")
    if do and f.get("kazdy_rok") and (do - od).days > 300:
        raise Chyba("Událost, která se opakuje každý rok, musí být kratší než rok.")
    cas = f.get("cas", "").strip()
    if cas and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", cas):
        raise Chyba("Čas napište jako 17:30.")
    odkaz = f.get("odkaz", "").strip()
    if odkaz and not re.match(r"https?://[^\s/]+\.|/(?!/)", odkaz):
        raise Chyba("Odkaz začíná https://, nebo / pro stránku tohoto webu.")
    return {"druh": f["druh"], "nazev": nazev, "text": text or None, "odkaz": odkaz or None, "od": od, "do": do if do != od else None,
            "cas": cas.lstrip("0") if cas and not cas.startswith("0:") and not cas.startswith("00") else cas or None, "kazdy_rok": bool(f.get("kazdy_rok"))}


def uloz(f: dict, kdo: str | None, uid: int | None = None) -> None:
    r = {**over(f), "kdo": kdo, "id": uid}
    with db.pool().connection() as conn:
        if uid:
            conn.execute("""UPDATE kalendar_rucne SET druh = %(druh)s, nazev = %(nazev)s, text = %(text)s, odkaz = %(odkaz)s, od = %(od)s, "do" = %(do)s,
                            cas = %(cas)s, kazdy_rok = %(kazdy_rok)s, kdo = %(kdo)s, zmeneno = now() WHERE id = %(id)s""", r)
        else:
            conn.execute("""INSERT INTO kalendar_rucne (druh, nazev, text, odkaz, od, "do", cas, kazdy_rok, kdo)
                            VALUES (%(druh)s, %(nazev)s, %(text)s, %(odkaz)s, %(od)s, %(do)s, %(cas)s, %(kazdy_rok)s, %(kdo)s)""", r)


def smaz(uid: int) -> None:
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM kalendar_rucne WHERE id = %s", (uid,))


def vse() -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute('SELECT * FROM kalendar_rucne ORDER BY kazdy_rok, od DESC, id').fetchall()
