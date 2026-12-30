"""/admin/vzhled: the portal's look – colours, typeface, shape, the town's own logo (`portal.znacka`).

The text of the configuration stays the only place of truth (petka.web.formular); an uploaded logo goes to the folder
`znacka` next to it under a name with its fingerprint, so an older version of the configuration still finds its own."""

import hashlib
import io
import logging
import re

import yaml
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from lxml import etree
from PIL import Image, ImageChops, ImageStat

from .. import config
from . import admin, formular, vzor
from .formular import NejdeUpravit
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
BARVY = {"barva": ("Hlavní barva", "Hlavička, záhlaví stránek a ikony."), "barva_odkazu": ("Barva odkazů", "A pruh pod hlavičkou. Prázdné = tmavší odstín hlavní."),
         "barva_textu": ("Barva textu", "Text a tmavá tlačítka. Prázdné = skoro černá."), "barva_ploch": ("Barva světlých ploch", "Rámečky a pruhy. Prázdné = světle šedá.")}
PISMA = {"bricolage": "Bricolage Grotesque", "roboto": "Roboto"}
TVARY = {"rovny": "Rovný", "seriznuty": "Seříznutý roh, patička v hlavní barvě"}
SOUBORY = {"logo": "Logo na tmavém pozadí", "favicon": "Logo na bílém pozadí", "telefon": "Ikona do telefonu"}
NEJVIC, NEJVIC_BODU, SLOZKA = 8_000_000, 80_000_000, "znacka"
TEXTOVE = (*BARVY, "podtitul", "pismo", "tvar")


class Chyba(ValueError):
    """What is wrong with the form, for the person who filled it in."""


# --- the text of the configuration ------------------------------------------------------------------------------

def _jako_blok(text: str) -> str:
    """The text with `portal.znacka` as a mapping one key a line, so the changes stay readable."""
    koren = yaml.compose(text, Loader=yaml.SafeLoader)
    portal = formular._dite(koren, "portal")[1]
    hit = formular._dite(portal, "znacka")
    if portal.flow_style or hit and isinstance(hit[1], yaml.MappingNode) and not hit[1].flow_style:
        return text
    pad = " " * (portal.start_mark.column + 2)
    if hit is None:
        i = portal.value[0][0].start_mark.index
        return text[:i] + f'znacka:\n{pad}barva: "{config.Znacka().barva}"\n{" " * portal.start_mark.column}' + text[i:]
    k, node = hit
    if not isinstance(node, yaml.MappingNode) or any(a in text[node.start_mark.index:node.end_mark.index] for a in "&*#\n") and "\n" in text[node.start_mark.index:node.end_mark.index]:
        return text
    radky = "".join(f"\n{pad}{text[a.start_mark.index:b.end_mark.index]}" for a, b in node.value)
    return text[:k.end_mark.index] + ":" + radky + text[node.end_mark.index:]


def zapis(text: str, zmeny: dict[str, object]) -> str:
    """The text with the changed keys of `portal.znacka` („barva“, „kalendar.akce“); raises NejdeUpravit."""
    novy = _jako_blok(text)
    for klic, v in zmeny.items():
        novy = formular.hodnota(novy, ["portal", "znacka", *klic.split(".")], v)
    return novy


def ze_vzoru(muj: dict, vzorova: dict) -> dict[str, object]:
    """What the example of the town sets otherwise, without the pictures (it has none)."""
    out = {}
    for k, v in vzorova.items():
        if k == "kalendar":
            out |= {f"kalendar.{d}": b for d, b in v.items() if (muj.get("kalendar") or {}).get(d) != b}
        elif k not in ("logo", "favicon", "ikony") and muj.get(k) != v:
            out[k] = v
    return out


# --- the pictures -----------------------------------------------------------------------------------------------

def svg_v_poradku(data: bytes) -> bool:
    """An SVG that is only a drawing: no script, no handler, nothing from elsewhere."""
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data and b"[" in data.split(b"<!DOCTYPE", 1)[1][:200].split(b">")[0]:
        return False
    try:
        root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    except (etree.XMLSyntaxError, ValueError):
        return False
    if etree.QName(root).localname != "svg":
        return False
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if etree.QName(el).localname.lower() in ("script", "foreignobject", "iframe", "object", "embed", "audio", "video"):
            return False
        for k, v in el.attrib.items():
            k = etree.QName(k).localname.lower()
            if k.startswith("on") or k in ("href", "src") and not v.startswith(("#", "data:image/")) or re.search(r"url\(\s*['\"]?(?!#)", v):
                return False
        if etree.QName(el).localname == "style" and re.search(r"@import|url\(\s*['\"]?(?!#)", el.text or ""):
            return False
    return True


def _bez_pozadi(im: Image.Image) -> Image.Image:
    """A drawing on one flat colour without that colour: every point as see-through as it is close to it. A picture
    that is see-through already, or has no such ground (a photograph), stays."""
    if im.getchannel("A").getextrema()[0] < 250:
        return im
    w, h = im.size
    rohy = [im.getpixel(x)[:3] for x in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    if any(abs(a - b) > 6 for r in rohy[1:] for a, b in zip(r, rohy[0])):
        return im
    pozadi = Image.new("RGB", im.size, rohy[0])
    rozdil = ImageChops.difference(im.convert("RGB"), pozadi)
    sila = ImageChops.lighter(ImageChops.lighter(*rozdil.split()[:2]), rozdil.split()[2])
    nejvic = sila.getextrema()[1]
    if nejvic < 40:
        return im
    # the drawing's own colour everywhere, only its edge see-through: no rim of the old ground is left
    kresba = im.convert("RGB").copy()
    plna = sila.point(lambda v: 255 if v > .9 * nejvic else 0)
    barva = ImageStat.Stat(kresba, plna).median
    jedna = max(ImageStat.Stat(kresba, plna).stddev) < 12
    vysledek = Image.new("RGB", im.size, tuple(barva)) if jedna else kresba
    vysledek = vysledek.convert("RGBA")
    vysledek.putalpha(sila.point(lambda v: min(255, round(255 * v / nejvic)) if v > 6 else 0))
    return vysledek


def obrazek(co: str, data: bytes) -> tuple[str, bytes]:
    """(name of the file, its content) of an uploaded picture; raises Chyba. A logo comes out without its ground
    and margins and not larger than a page needs, so the file a designer exports can be used as it is."""
    nazev = SOUBORY[co]
    if len(data) > NEJVIC:
        raise Chyba(f"{nazev}: soubor má přes {NEJVIC // 1_000_000} MB, zmenšete ho.")
    otisk = hashlib.sha256(data).hexdigest()[:8]
    if co != "telefon" and svg_v_poradku(data):
        return f"{co}-{otisk}.svg", data
    try:
        im = Image.open(io.BytesIO(data), formats=("PNG", "WEBP", "JPEG"))
    except Exception:
        raise Chyba(f"{nazev}: tohle není {'PNG, WebP ani JPG' if co == 'telefon' else 'SVG, PNG, WebP ani JPG; SVG nesmí obsahovat skripty ani odkazy na jiné soubory'}.") from None
    sirka, vyska = im.size
    if sirka * vyska > NEJVIC_BODU:
        raise Chyba(f"{nazev}: obrázek má {sirka} × {vyska} bodů. Zmenšete ho třeba na 2000 × {max(1, round(2000 * vyska / sirka))}.")
    if co == "telefon" and (abs(sirka - vyska) > .01 * sirka or min(sirka, vyska) < 512):
        raise Chyba(f"{nazev}: potřebuje čtverec aspoň 512 × 512 bodů, tenhle má {sirka} × {vyska}.")
    try:
        im.thumbnail((2400, 2400), Image.LANCZOS)                     # first: the rest works on a small copy
        im = im.convert("RGBA")
    except Exception:
        raise Chyba(f"{nazev}: soubor je poškozený, uložte ho znovu.") from None
    buf = io.BytesIO()
    if co == "telefon":
        im.resize((512, 512), Image.LANCZOS).save(buf, "PNG", optimize=True)
        return f"{otisk}/icon-512.png", buf.getvalue()
    im = _bez_pozadi(im)
    if not (okraj := im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()):
        raise Chyba(f"{nazev}: na obrázku nic není vidět.")
    im = im.crop(okraj)
    im.thumbnail((1200, 400), Image.LANCZOS)
    im.save(buf, "PNG", optimize=True)
    return f"{co}-{otisk}.png", buf.getvalue()


# --- the page --------------------------------------------------------------------------------------------------

def _znacka(text: str) -> dict:
    return ((formular._nacti(text) or {}).get("portal") or {}).get("znacka") or {}


def _vzorova() -> dict:
    try:
        t = vzor._texty()
        return _znacka(t[1]) if t else {}
    except Exception:
        log.exception("vzhled ze vzoru")
        return {}


def _page(request: Request, f: dict | None = None, chyba: str | None = None, status: int = 200) -> HTMLResponse:
    data = config.path().read_bytes()
    cfg = config.parse(data.decode("utf-8"))
    z = cfg.portal.znacka
    ted = {k: getattr(z, k) or "" for k in TEXTOVE}
    rozdil = ze_vzoru(_znacka(data.decode("utf-8")), _vzorova())
    return tpl.TemplateResponse(request, "admin/vzhled.html", {
        "f": f or ted, "z": z, "BARVY": BARVY, "PISMA": PISMA, "TVARY": TVARY, "SOUBORY": SOUBORY, "chyba": chyba, "vzor": bool(rozdil), "nazev": cfg.portal.nazev,
        "oficialni": cfg.portal.oficialni, "vlastni": {"logo": z.logo != "auto", "favicon": z.favicon != "auto", "telefon": z.ikony != "auto"}, "otisk": config.otisk_dat(data)},
        status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/vzhled", response_class=HTMLResponse)
def vzhled_page(request: Request):
    admin.prihlaseny(request)
    return _page(request)


async def _form(request: Request):
    form = await request.form(max_files=3)
    soubory = {k: await form[k].read(NEJVIC + 1) for k in SOUBORY if hasattr(form.get(k), "read") and form[k].filename}
    return {k: v for k, v in form.items() if isinstance(v, str)}, soubory


@router.post("/vzhled", response_class=HTMLResponse)
def vzhled_uloz(request: Request, form=Depends(_form)):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    pole, soubory = form
    f = {k: " ".join(pole.get(k, "").split())[:80] for k in TEXTOVE}
    data = config.path().read_bytes()
    text = data.decode("utf-8")
    if pole.get("otisk") != config.otisk_dat(data):
        return _page(request, f, "Konfiguraci mezitím někdo změnil. Zkontrolujte hodnoty a uložte znovu.", 409)
    slozka = config.path().parent / SLOZKA
    try:
        if pole.get("co") == "vzor":
            zmeny, nahrat = ze_vzoru(_znacka(text), _vzorova()), {}
        else:
            z = config.parse(text).portal.znacka
            zmeny = {k: v or (None if k.startswith("barva_") else "") for k, v in f.items() if v != (getattr(z, k) or "")}
            nahrat = {}
            for co in SOUBORY:
                klic = "ikony" if co == "telefon" else co
                if co in soubory:
                    nazev, obsah = obrazek(co, soubory[co])
                    nahrat[nazev] = obsah
                    zmeny[klic] = f"{SLOZKA}/{nazev.rpartition('/')[0]}" if co == "telefon" else f"{SLOZKA}/{nazev}"
                elif pole.get(f"zrusit_{co}"):
                    zmeny[klic] = "auto"
        if not zmeny:
            return _page(request, f, "Nic se nezměnilo.", 422)
        novy = zapis(text, zmeny)
        admin.validate(novy)
        for nazev, obsah in nahrat.items():
            (slozka / nazev).parent.mkdir(parents=True, exist_ok=True)
            (slozka / nazev).write_bytes(obsah)
        admin.save(novy, config.otisk_dat(data))
    except (Chyba, NejdeUpravit) as e:
        return _page(request, f, str(e), 422)
    except config.ConfigError as e:
        return _page(request, f, "; ".join(x.removeprefix("Value error, ") for _, x in e.errors), 422)
    except admin.Zmeneno:
        return _page(request, f, "Konfiguraci mezitím někdo změnil, zkuste to znovu.", 409)
    except OSError as e:
        return _page(request, f, f"Do složky s konfigurací nejde zapsat: {e}", 500)
    log.info("administrace: %s změnil(a) vzhled: %s", kdo, ", ".join(zmeny))
    return RedirectResponse("/admin/konfigurace?stav=vzhled", status_code=303)
