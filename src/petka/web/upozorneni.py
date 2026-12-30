"""/admin/upozorneni: how Můj přehled reaches people – notifications in browsers (a button makes the keys) and the morning
e-mail (`portal.posta`; the password goes to petka.tajne, never to the configuration). Who follows what is not shown to
anybody, only how many; an address can be deleted when its owner writes to the administrator."""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db, posta, tajne
from ..ulice import odbery, push
from . import admin, formular
from .relace import Pokusy
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
SIFROVANI = {"starttls": "STARTTLS (port 587)", "tls": "TLS (port 465)", "bez": "Bez šifrování, jen server ve vlastní síti"}
POLE = ("server", "port", "sifrovani", "uzivatel", "odesilatel")
zkousky = Pokusy(na_adresu=10, celkem=20, okno=60 * 60)
HOTOVO = {"zapnuto": "Upozornění jsou zapnutá. Na stránce Můj přehled se teď nabízejí všem.", "vypnuto": "Upozornění jsou vypnutá. Kdo je má zapnutá, tomu teď nic nepřijde; po zapnutí zase ano.",
          "smazano": "Adresa a všechno k ní je smazané.", "neni": "Tahle adresa souhrn neodebírá."}


def _z_konfigurace(p) -> dict:
    return {**{k: str(getattr(p.posta, k)) for k in POLE}, "zapnuto": p.posta.zapnuto, "kdo": p.soukromi.posta}


def _page(request: Request, f: dict | None = None, zprava: str | None = None, chybne: list[str] = (), status: int = 200) -> HTMLResponse:
    import os
    data = config.path().read_bytes()
    p = config.parse(data.decode("utf-8")).portal
    try:
        stav = odbery.stav()
    except Exception:
        log.exception("odběry")
        stav = None
    return tpl.TemplateResponse(request, "admin/upozorneni.html", {
        "f": f or _z_konfigurace(p), "SIFROVANI": SIFROVANI, "stav": stav, "push": bool(push.keys()), "push_env": bool(os.environ.get("VAPID_PUBLIC_KEY")),
        "ma_heslo": bool(tajne.heslo(posta.HESLO)), "heslo_env": bool(os.environ.get("SMTP_HESLO")), "bezi": posta.zapnuto(), "chybi": [n for n, v in (("správce osobních údajů", p.spravce), ("kontaktní e-mail", p.kontakt)) if not v],
        "url": p.url, "zprava": zprava, "chybne": chybne, "otisk": config.otisk_dat(data)}, status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/upozorneni", response_class=HTMLResponse)
def upozorneni_page(request: Request, stav: str = ""):
    admin.prihlaseny(request)
    return _page(request, zprava=HOTOVO.get(stav))


async def _form(request: Request):
    return {k: v for k, v in (await request.form()).items() if isinstance(v, str)}


@router.post("/upozorneni", response_class=HTMLResponse)
def upozorneni_uloz(request: Request, form=Depends(_form)):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    co = form.get("co")
    zpet = lambda stav: RedirectResponse(f"/admin/upozorneni?stav={stav}", status_code=303)                # noqa: E731
    if co == "push-zapnout":
        if push.keys() is None:
            tajne.prepni("push", "zapnuto")
            if push.keys() is None:
                tajne.uloz_klice(push.nove_klice())
            log.info("administrace: %s zapnul(a) upozornění v prohlížeči", kdo)
        return zpet("zapnuto")
    if co == "push-vypnout":
        tajne.prepni("push", "vypnuto")
        log.info("administrace: %s vypnul(a) upozornění v prohlížeči", kdo)
        return zpet("vypnuto")
    if co == "smazat":
        with db.pool().connection() as conn:
            je = (a := posta.adresa(form.get("adresa", ""))) is not None and odbery.zrus_adresu(conn, a)
        return zpet("smazano" if je else "neni")
    return _posta(request, form, kdo, zkouska=co == "zkouska")


def _posta(request: Request, form: dict, kdo: str, zkouska: bool) -> HTMLResponse:
    data = config.path().read_bytes()
    text = data.decode("utf-8")
    p = config.parse(text).portal
    f = {**{k: " ".join(form.get(k, "")[:200].split()) for k in (*POLE, "kdo")}, "zapnuto": form.get("zapnuto") == "1", "komu": form.get("komu", "")[:254].strip()}
    try:
        nove = config.Posta(**{k: f[k] for k in POLE}, zapnuto=f["zapnuto"])
    except ValueError as e:
        return _page(request, f, chybne=[_chyba(x) for x in e.errors()], status=422)
    if form.get("heslo"):
        tajne.uloz_heslo(posta.HESLO, form["heslo"][:500], kdo)
    if zkouska:
        return _zkus(request, f, nove)
    if form.get("otisk") != config.otisk_dat(data):
        return _page(request, f, chybne=["Konfiguraci mezitím někdo změnil. Zkontrolujte údaje a uložte znovu."], status=409)
    if nove.zapnuto and not (p.spravce and p.kontakt):
        return _page(request, f, chybne=["Než začnete sbírat adresy, vyplňte v Konfiguraci správce osobních údajů a kontaktní e-mail. Lidé musí vědět, kdo jejich adresu má."], status=422)
    if nove.zapnuto and not f["kdo"]:
        return _page(request, f, chybne=["Doplňte, kdo e-maily rozesílá. Stránka Ochrana osobních údajů to musí lidem říct."], status=422)
    ted, novy = _z_konfigurace(p), text
    try:
        for k in (*POLE, "zapnuto"):
            if f[k] != ted[k]:
                novy = formular.hodnota(novy, ["portal", "posta", k], getattr(nove, k))
        if f["kdo"] != ted["kdo"]:
            novy = formular.hodnota(novy, ["portal", "soukromi", "posta"], f["kdo"])
        if novy == text:
            return _page(request, f, zprava="Heslo je uložené." if form.get("heslo") else None, chybne=[] if form.get("heslo") else ["Nic se nezměnilo."], status=200 if form.get("heslo") else 422)
        admin.save(novy, config.otisk_dat(data))
    except formular.NejdeUpravit as e:
        return _page(request, f, chybne=[str(e)], status=422)
    except config.ConfigError as e:
        return _page(request, f, chybne=[x for _, x in e.errors], status=422)
    except admin.Zmeneno:
        return _page(request, f, chybne=["Konfiguraci mezitím někdo změnil, zkuste to znovu."], status=409)
    except OSError as e:
        return _page(request, f, chybne=[f"Do konfigurace nejde zapsat: {e}"], status=500)
    log.info("administrace: %s změnil(a) nastavení pošty", kdo)
    return RedirectResponse("/admin/konfigurace?stav=posta", status_code=303)


def _chyba(e: dict) -> str:
    kde = {"port": "Port je číslo od 1 do 65535.", "sifrovani": "Neznámé šifrování."}.get(str(e["loc"][0])) if e["loc"] else None
    zprava = str(e["msg"]).removeprefix("Value error, ")
    return kde or zprava[:1].upper() + zprava[1:] + "."


def _zkus(request: Request, f: dict, nove) -> HTMLResponse:
    """A real message with made-up news, from what is in the form, saved or not."""
    if not (komu := posta.adresa(f["komu"])):
        return _page(request, f, chybne=["Napište adresu, na kterou má zkušební e-mail přijít."], status=422)
    if not (nove.server and nove.odesilatel):
        return _page(request, f, chybne=["Vyplňte server a adresu odesílatele."], status=422)
    if zkousky.zkus(request.client.host if request.client else None):
        return _page(request, f, chybne=["Moc pokusů za sebou, zkuste to za hodinu."], status=429)
    predmet, text, telo = odbery.souhrn(_ukazka(), config.get().portal.url.rstrip("/"), "ukazka-odkazy-tady-nefunguji")
    try:
        with posta.Schranka(nove) as s:
            s.posli(komu, f"Zkouška: {predmet}", "Zkušební zpráva s vymyšleným obsahem.\n\n" + text, telo.replace("<h1 ", "<p><b>Zkušební zpráva s vymyšleným obsahem.</b></p><h1 ", 1))
    except posta.Chyba as e:
        return _page(request, f, chybne=[f"Zkušební e-mail neodešel: {e}."], status=502)
    return _page(request, f, zprava=f"Zkušební e-mail odešel na {komu}. Podívejte se, jestli došel a jestli není ve spamu. Nastavení ještě uložte.")


def _ukazka() -> list:
    import datetime as dt

    from ..ulice import feed
    ulice, ted = config.get().portal.priklad_ulice, dt.datetime.now(feed.TZ)
    e = lambda **kw: feed.Event(**{"at": ted, "street": ulice, "text": "", "path": "/muj-prehled", **kw})   # noqa: E731
    return [e(key="pripominka-u", kind="pripominka", title=f"{ulice}: zítra nepůjde proud 8:00 – 12:00", text="Elektřina, plánovaná odstávka. Domy 12, 14 a 16.", head="Elektřina", source="Úřední deska"),
            e(key="deska-u", kind="deska", title=f"{ulice}: Oprava chodníku od pondělí", sub=f"{ulice}, Oprava chodníku od pondělí", head="Úřední deska"),
            e(key="mesto-u", kind="mesto", street="", title="Knihovna má novou otevírací dobu", text="Od ledna je otevřeno i v sobotu dopoledne.", head="Aktuality města")]


