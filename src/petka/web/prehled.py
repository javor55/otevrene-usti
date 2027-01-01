"""/admin: what waits for the administrator, how the portal is and what it did in a week
(docs/ZLEPSENI.md, 33–36), with the readers' reports and the message on the web.

Every finding says what happened and has a button to where it is dealt with; when nothing waits, the
page says so. A check that fails itself (no database) is skipped: the others are the more needed."""

import contextlib
import datetime as dt
import logging
import shutil

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, ohlasy, oznameni
from ..spolecne import cas
from ..spolecne.slova import plural
from . import admin
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
NO_STORE = {"Cache-Control": "no-store"}
ZALOHA_STARA = dt.timedelta(days=3)
DISK_MALO = 2 * 10**9            # bytes


@contextlib.contextmanager
def _zkus(co: str):
    try:
        yield
    except Exception:
        log.exception("přehled: %s", co)


def _uk(uroven: str, nadpis: str, text: str, kam: str, tlacitko: str) -> dict:
    return {"uroven": uroven, "nadpis": nadpis, "text": text, "kam": kam, "tlacitko": tlacitko}


def nalezy(rows: list[dict], planovac: dt.datetime | None, model: dict, *, karty: int | None, hlaseni: list[dict], odlozene: list,
           zdroje: list[tuple[str, str]], zaloha: dt.datetime | None, volno: int | None, nepouzita: bool, ted: dt.datetime,
           zaloha_po: dt.timedelta | None = ZALOHA_STARA) -> list[dict]:
    """What waits, the worst first: „chyba“ (something doesn't work), „ukol“ (somebody has to decide)."""
    out = []
    if planovac is None or ted - planovac > dt.timedelta(minutes=20):
        out.append(_uk("chyba", "Plánovač neběží", "Úlohy se samy nespouštějí a data na webu stárnou. " + (
            f"Naposledy se ozval {admin._hm(planovac)}." if planovac else "Po prvním spuštění portálu chvíli počkejte."), "/admin/ulohy", "Ukázat úlohy"))
    if model.get("vypadek"):
        out.append(_uk("chyba", "Jazykový model neodpovídá", f"Od {model['vypadek']['od']}: {model['vypadek']['duvod']}. "
                       "Úlohy to zkoušejí samy každou hodinu a navážou.", "/admin/ulohy#model", "Podrobnosti"))
    osobni = sum(h["druh"] == "osobni" for h in hlaseni)
    if osobni:
        out.append(_uk("chyba", "Čtenář hlásí osobní údaje na webu", "Podívejte se na to co nejdřív.", "/admin/ohlasy", "Otevřít hlášení"))
    spadle = [r for r in rows if not r["druh"] and r["beh"] and not r["beh"]["ok"] and not r["bezi"] and not r["id"].startswith("zdroj-")]
    for r in spadle[:4]:
        out.append(_uk("chyba", f"Úloha selhala: {r['popis']}", (r["beh"].get("souhrn") or "Důvod je v záznamu běhu.")[:240], f"/admin/ulohy/{r['id']}", "Otevřít záznam"))
    if len(spadle) > 4:
        out.append(_uk("chyba", f"A další selhané úlohy: {len(spadle) - 4}", "", "/admin/ulohy", "Ukázat úlohy"))
    pozde = [r["popis"] for r in rows if r["pozde"] and not r["bezi"] and r not in spadle]
    if pozde:
        out.append(_uk("chyba", "Úlohy, které měly dávno proběhnout", ", ".join(pozde[:5]) + ".", "/admin/ulohy", "Ukázat úlohy"))
    if zdroje:
        out.append(_uk("chyba", f"{len(zdroje)} {plural(len(zdroje), 'zdroj se nepodařilo', 'zdroje se nepodařilo', 'zdrojů se nepodařilo')} stáhnout",
                       " ".join(f"{n}: {ch}" for n, ch in zdroje[:3]) + (" …" if len(zdroje) > 3 else "") + " Portál to zkusí znovu podle rozvrhu.",
                       "/zdroje", "Ukázat zdroje"))
    if volno is not None and volno < DISK_MALO:
        out.append(_uk("chyba", "Na disku dochází místo", f"Zbývá {volno / 10**9:.1f} GB.".replace(".", ",", 1), "/admin/zalohy", "Ukázat zálohy"))
    if zaloha_po is not None and (zaloha is None or ted - zaloha > zaloha_po):       # None: switched off on purpose
        out.append(_uk("chyba" if zaloha else "ukol", "Chybí čerstvá záloha" if zaloha else "Zatím není žádná záloha",
                       f"Poslední je z {admin._hm(zaloha)}." if zaloha else "Portál ji udělá sám podle rozvrhu, nebo ji spusťte teď.", "/admin/zalohy", "Otevřít zálohy"))
    if nepouzita:
        out.append(_uk("ukol", "Uložená konfigurace se ještě nepoužívá", "Web běží se starší verzí.", "/admin/konfigurace", "Použít změny"))
    if karty:
        out.append(_uk("ukol", f"{karty} {plural(karty, 'karta čeká', 'karty čekají', 'karet čeká')} na vydání",
                       "Automatická kontrola je sama nepustila ven.", "/admin/deska", "Projít karty"))
    if n := len(hlaseni) - osobni:
        out.append(_uk("ukol", f"{n} {plural(n, 'nové hlášení', 'nová hlášení', 'nových hlášení')} od čtenářů", "", "/admin/ohlasy", "Otevřít hlášení"))
    if odlozene:
        n = len(odlozene)
        out.append(_uk("ukol", f"{n} {plural(n, 'odložený dokument', 'odložené dokumenty', 'odložených dokumentů')} usnesení",
                       "Zpracování opakovaně selhalo, samo se už nezkouší.", "/admin/ulohy#odlozene", "Ukázat dokumenty"))
    return out


def _tyden(conn) -> list[tuple[str, str]]:
    """What the portal did in the last seven days."""
    from ..sections import enabled
    r = conn.execute("""SELECT (SELECT count(*) FROM zaznamy WHERE prvni > now() - interval '7 days') AS zaznamy,
                               (SELECT count(*) FROM notices WHERE first_seen > now() - interval '7 days') AS oznameni,
                               (SELECT count(*) FROM notice_digests WHERE status = 'published' AND published_at > now() - interval '7 days') AS karty,
                               (SELECT count(*) FROM beh WHERE uloha <> 'hlidac' AND zacatek > now() - interval '7 days' AND konec IS NOT NULL) AS behy,
                               (SELECT count(*) FROM beh WHERE uloha <> 'hlidac' AND zacatek > now() - interval '7 days' AND ok = false) AS spatne,
                               (SELECT coalesce(sum(tokenu_vstup + tokenu_vystup), 0) FROM beh WHERE zacatek > now() - interval '7 days') AS tokeny""").fetchone()
    cislo = lambda n: f"{int(n):,}".replace(",", "\u00a0")
    out = [("Nové zprávy a záznamy ze zdrojů", cislo(r["zaznamy"]))]
    if enabled("uredni-deska"):
        out += [("Nová oznámení na úřední desce", cislo(r["oznameni"])), ("Vydané karty v běžné řeči", cislo(r["karty"]))]
    return [*out, ("Spuštěné úlohy", cislo(r["behy"]) + (f", z toho {r['spatne']} s chybou" if r["spatne"] else "")), ("Tokeny jazykového modelu", cislo(r["tokeny"]))]


def _zaloha_po(rows: list[dict]) -> dt.timedelta | None:
    """How old the last backup may be: two missed days more than its schedule leaves; None when backups are off."""
    from ..beh import cron
    u = next((r for r in rows if r["id"] == "zaloha"), None)
    if u is None:
        return ZALOHA_STARA
    return None if u["druh"] == "vypnuta" else max(ZALOHA_STARA, cron.parse(u["rozvrh"]).max_gap() + dt.timedelta(days=2))


def _nepouzita() -> bool:
    """Is there a saved configuration the web doesn't run yet? A change of the tasks alone is none: the scheduler
    has taken it over by itself and these pages read it from the file."""
    if not config.path().exists() or config.otisk() == config.otisk_behu():
        return False
    try:
        bez = {"ulohy": {}, "zalohy": config.Zalohy()}              # both are read by the next run itself
        return config.load().model_copy(update=bez) != config.get().model_copy(update=bez)
    except (config.ConfigError, OSError):
        return True


def _stav() -> dict:
    from .. import db, zaloha
    from ..zdroje import queries
    ted, k = cas.ted(), {"rows": [], "planovac": None, "model": {}, "tyden": [], "db": False}
    with _zkus("úlohy"), db.pool().connection() as conn:
        k |= {"rows": admin.ulohy_stav(conn, ted), "planovac": admin._planovac(conn), "model": admin._model(conn), "db": True}
        k["tyden"] = _tyden(conn)
    karty, hlaseni, odlozene, spatne, zal, volno = None, [], [], [], None, None
    if k["db"]:
        with _zkus("karty"):
            karty = admin._cekajici_karty()
        with _zkus("hlášení"):
            hlaseni = ohlasy.cekaji()
        with _zkus("zdroje"):
            behy = queries.behy()
            spatne = [(z.nazev, b["chyba"] or "Neznámá chyba.") for z in config.get().zdroje
                      if z.zapnuto and (b := behy.get(z.id)) and b.get("ok") is False]
    with _zkus("odložené"):
        odlozene = admin._odlozene()
    with _zkus("zálohy"):
        zal = max((z["kdy"] for z in zaloha.seznam()), default=None)
    with _zkus("disk"):
        volno = shutil.disk_usage(zaloha.DATA).free
    nepouzita = _nepouzita()
    if k["db"]:
        k["ceka"] = nalezy(k["rows"], k["planovac"], k["model"], karty=karty, hlaseni=hlaseni, odlozene=odlozene, zdroje=spatne,
                           zaloha=zal, volno=volno, nepouzita=nepouzita, ted=ted, zaloha_po=_zaloha_po(k["rows"]))
    else:
        k["ceka"] = [_uk("chyba", "Databáze neodpovídá", "Stav úloh, karet a hlášení teď nejde zjistit. Na serveru: docker compose ps.", "/admin", "Zkusit znovu")]
    m = k["model"]
    k["stav"] = [
        ("Plánovač úloh", f"ozval se {admin._hm(k['planovac'])}" if k["planovac"] else "neozval se", "/admin/ulohy"),
        ("Jazykový model", "není nastavený" if m.get("chybi") else "neodpovídá" if m.get("vypadek") else " ".join(x for x in (m.get("sluzba"), m.get("deska") or m.get("hlavni")) if x) or "neznámý", "/admin/ulohy#model"),
        ("Poslední záloha", admin._hm(zal) if zal else "žádná", "/admin/zalohy"),
        ("Volné místo na disku", f"{volno / 10**9:.0f} GB" if volno is not None else "nejde zjistit", None)]
    return k


ZPRAVY = {"ulozeno": "Oznámení je na webu.", "smazano": "Oznámení je z webu pryč."}


def _stranka(request: Request, zprava: str | None = None, ozn: dict | None = None, chyba: str | None = None, status: int = 200):
    o = oznameni.aktualni()
    dnes = cas.dnes()
    return tpl.TemplateResponse(request, "admin/prehled.html", {
        **_stav(), "zprava": zprava, "oznameni": o, "ozn_chyba": chyba, "ozn_delka": oznameni.DELKA,
        "ozn": ozn or {"text": o["text"] if o else "", "odkaz": (o["odkaz"] or "") if o else "",
                       "do": (o["do"] if o else dnes + dt.timedelta(days=2)).isoformat()},
        "dnes": dnes.isoformat(), "nejdele": (dnes + dt.timedelta(days=oznameni.NEJDELE)).isoformat(),
    }, status_code=status, headers=NO_STORE)


@router.get("", response_class=HTMLResponse)
def prehled(request: Request, stav: str = ""):
    if not admin.token():
        raise HTTPException(404)
    if not admin.signed_in(request):
        return RedirectResponse("/admin/prihlaseni", status_code=303)
    return _stranka(request, ZPRAVY.get(stav))


@router.post("/oznameni")
def oznameni_ulozit(request: Request, text: str = Form(""), odkaz: str = Form(""), do: str = Form(""), akce: str = Form("ulozit")):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    if akce == "smazat":
        oznameni.smaz()
        return RedirectResponse("/admin?stav=smazano#oznameni", status_code=303)
    try:
        oznameni.uloz(text, odkaz, do, kdo)
    except oznameni.Chyba as e:
        return _stranka(request, ozn={"text": text, "odkaz": odkaz, "do": do}, chyba=str(e), status=422)
    return RedirectResponse("/admin?stav=ulozeno#oznameni", status_code=303)


@router.get("/ohlasy", response_class=HTMLResponse)
def ohlasy_page(request: Request, stav: str = ""):
    admin.prihlaseny(request)
    kdy = lambda rows: [{**h, "kdy": admin._hm(h["vytvoreno"]), "vyr": admin._hm(h["vyrizeno"]),
                         "karta": h["stranka"].rsplit("/", 1)[-1] if h["stranka"].startswith("/radnice/uredni-deska/") else None} for h in rows]
    return tpl.TemplateResponse(request, "admin/ohlasy.html", {
        "cekaji": kdy(ohlasy.cekaji()), "vyrizene": kdy(ohlasy.vyrizene()), "nenalezena": ohlasy.nenalezena(), "DRUHY": ohlasy.DRUHY,
        "DNU": ohlasy.DNU, "zprava": "Hlášení je vyřízené." if stav == "vyrizeno" else None}, headers=NO_STORE)


@router.post("/ohlasy/vyridit")
def ohlasy_vyridit(request: Request, hlaseni: int = Form()):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    ohlasy.vyrid(hlaseni, kdo)
    return RedirectResponse("/admin/ohlasy?stav=vyrizeno", status_code=303)
