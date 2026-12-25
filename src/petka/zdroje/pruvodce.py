"""„Přidat zdroj“ (/admin/zdroj, docs/ZLEPSENI.md, 37): from a pasted address to a source in the
configuration without knowing YAML.

`navrhni(url)` downloads the address, recognises the format and guesses where the title, link and date
are; the page shows the records it would store, the person corrects the guess and `pridej` writes the
source into the text of the configuration (comments and everything else stay). Nothing here is known
about any town: a feed is found by its link in the page, a list on a page by its repeated items with
links. When the guess is no good, the person sees it in the preview and nothing is written."""

import collections
import csv
import datetime as dt
import io
import json
import re
from urllib.parse import urlsplit

import httpx
import yaml
from pydantic import ValidationError

from .. import config
from ..usneseni.text import fold, slug
from . import formaty, jobs
from .model import Zdroj

ROZVRHY = [("{m} 6-22 * * *", "Každou hodinu od 6 do 22 h"), ("{m} 7,13,19 * * *", "Třikrát denně"),
           ("{m} 5 * * *", "Jednou denně"), ("{m} 5 * * 1", "Jednou týdně")]
DRUHY = [("zprava", "Zprávy a aktuality"), ("oznameni", "Oznámení"), ("akce", "Kulturní a jiné akce"), ("zakazka", "Zakázky a výběrová řízení"),
         ("misto", "Místa (hřiště, sběrné dvory…)")]
MAX = 15 * 10**6                 # bytes: a page or a feed, not an archive
NAZVY = {"titulek": ("titulek", "nadpis", "nazev", "title", "name", "headline", "predmet"),
         "text": ("text", "popis", "perex", "description", "summary", "obsah", "content", "anotace"),
         "url": ("url", "odkaz", "link", "href", "web"),
         "zverejneno": ("zverejneno", "vyveseni", "vyveseno", "datum", "date", "published", "publikovano", "created", "vytvoreno", "pubdate"),
         "od": ("platnost_od", "plati_od", "od", "zacatek", "start", "date_from", "datum_od"),
         "do": ("platnost_do", "plati_do", "do", "konec", "end", "date_to", "datum_do", "termin", "lhuta"),
         "adresa": ("adresa", "address", "misto", "ulice", "place", "location"),
         "lat": ("lat", "latitude", "sirka"), "lon": ("lon", "lng", "longitude", "delka"), "klic": ("id", "guid", "klic", "iri", "kod")}
_DATUM = re.compile(r"\b\d{1,2}\.\s?\d{1,2}\.\s?20\d\d\b")


class Nejde(ValueError):
    """Why no source can be proposed, for the person who pasted the address."""


def adresa(url: str) -> str:
    url = url.strip()
    if url and "://" not in url:
        url = "https://" + url
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname:
        raise Nejde("Tohle není adresa webu. Vložte ji celou, třeba https://www.mesto.cz/aktuality.")
    if p.username or p.password:
        raise Nejde("Adresa obsahuje heslo a konfigurace je vidět v historii verzí. Tajné údaje patří do .env (docs/ZDROJE.md).")
    return url


def _stahni(url: str, client: httpx.Client | None = None) -> httpx.Response:
    own, client = client is None, client or httpx.Client(follow_redirects=True, timeout=30)
    try:
        with client.stream("GET", url, headers={"User-Agent": config.user_agent()}) as r:
            r.raise_for_status()
            body = b""
            for kus in r.iter_bytes():
                body += kus
                if len(body) > MAX:
                    raise Nejde("Soubor je větší než 15 MB, na zdroj portálu je moc velký.")
        return httpx.Response(r.status_code, content=body, request=r.request,
                              headers={k: v for k, v in r.headers.items() if k.lower() == "content-type"})
    except httpx.HTTPError as e:
        raise Nejde(jobs._lidsky(e)) from None
    finally:
        if own:
            client.close()


# --- what it is -------------------------------------------------------------------------------

def _pole(klice: list[str]) -> dict[str, str]:
    """Fields of the record by the names of the source's fields, whole names before parts of them."""
    out, ciste = {}, {k: slug(k.rsplit(".", 1)[-1]).replace("-", "_") for k in klice}
    for pole, jmena in NAZVY.items():
        for shoda in (lambda c, j: c == j, lambda c, j: len(j) > 3 and c.startswith(j)):
            if pole not in out and (hit := next((k for j in jmena for k, c in ciste.items() if shoda(c, j) and k not in out.values()), None)):
                out[pole] = hit
    return out


def _seznam(doc, cesta: str = "", hloubka: int = 0) -> tuple[int, str, list] | None:
    """The longest list of objects in a JSON document: (length, path, list)."""
    if isinstance(doc, list) and doc and all(isinstance(x, dict) for x in doc[:20]):
        return len(doc), f"{cesta}[*]", doc
    if isinstance(doc, dict) and hloubka < 4:
        nalezy = [n for k, v in doc.items() if re.fullmatch(r"[^.\[\]]+", k) and (n := _seznam(v, f"{cesta}.{k}" if cesta else k, hloubka + 1))]
        return max(nalezy, key=lambda n: n[0], default=None)
    return None


def _listy(x: dict, pred: str = "") -> list[str]:
    out = []
    for k, v in x.items():
        if not re.fullmatch(r"[^.\[\]]+", k):
            continue
        out += _listy(v, f"{pred}{k}.") if isinstance(v, dict) and "cs" not in v else [] if isinstance(v, list) else [pred + k]
    return out


def _json(doc) -> tuple[str, dict]:
    if isinstance(doc, dict) and isinstance(doc.get("informace"), list):
        return "ofn-uredni-deska", {}
    if isinstance(doc, dict) and doc.get("type") == "FeatureCollection":
        prvky = [f for f in doc.get("features") or [] if isinstance(f, dict)]
        return "geojson", _pole([f"properties.{k}" for f in prvky[:20] for k in f.get("properties") or {}])
    n = _seznam(doc)
    if not n:
        raise Nejde("Je to JSON, ale není v něm žádný seznam položek.")
    m = _pole(list(dict.fromkeys(k for x in n[2][:20] for k in _listy(x))))
    return "json", {**({} if n[1] == "[*]" else {"polozky": n[1]}), **m}


def _csv(body: bytes) -> tuple[dict, dict] | None:
    for kod in ("utf-8-sig", "cp1250"):
        try:
            text = body.decode(kod)
            break
        except UnicodeDecodeError:
            continue
    else:
        return None
    hlavicka = text.splitlines()[0] if text.strip() else ""
    odd = max(",;\t|", key=hlavicka.count)
    if hlavicka.count(odd) < 1 or "<" in hlavicka:
        return None
    m = _pole(next(csv.reader(io.StringIO(hlavicka), delimiter=odd)))
    return {**({"oddelovac": odd} if odd != "," else {}), **({"kodovani": kod} if kod != "utf-8-sig" else {})}, m


# --- a list on a web page ---------------------------------------------------------------------

_MIMO = {"nav", "header", "footer", "form", "aside", "script", "style"}
_CISLO = re.compile(r"\d{2,}|^(.|odd|even|lichy|sudy|first|last|active|clearfix)$")


def _trida(el) -> str:
    """`tag.class` with the first class that looks lasting (no numbers, no odd/even)."""
    t = next((c for c in (el.get("class") or "").split() if re.fullmatch(r"-?[_a-zA-Z][\w-]*", c) and not _CISLO.search(c)), None)
    return f"{el.tag}.{t}" if t else el.tag


def _poradi(el) -> str:
    return f"{el.tag}:nth-child({1 + sum(isinstance(x.tag, str) for x in el.itersiblings(preceding=True))})"


def _cesta(el, koren) -> str:
    """A short selector whose first match inside the item `koren` is `el` (formaty.get reads the first
    one): by classes, else by its place among its siblings."""
    if el is koren:
        return "."
    for krok in (_trida, _poradi):
        kusy, x = [], el
        while x is not None and x is not koren:
            kusy.insert(0, krok(x))
            sel = " > ".join(kusy)
            if ("." in kusy[0] or krok is _poradi) and (hit := formaty._inside(sel)(koren)) and hit[0] is el:
                return sel
            x = x.getparent()
        if (hit := formaty._inside(sel)(koren)) and hit[0] is el:
            return sel
    return sel


def _kodovani(body: bytes) -> str | None:
    """utf-8 for a page that doesn't say its encoding (lxml would read it as latin-1), else None."""
    if re.search(rb"<meta[^>]+charset", body[:4000], re.I) or body.startswith(b"\xef\xbb\xbf"):
        return None
    try:
        return None if body.isascii() else body.decode("utf-8") and "utf-8"
    except UnicodeDecodeError:
        return None


def _html(body: bytes, url: str) -> tuple[list[tuple[str, str]], list[dict]]:
    """(feeds the page offers [(title, address)], mappings of the lists it may hold, the best first)."""
    import lxml.html
    kod = _kodovani(body)
    doc = lxml.html.document_fromstring(body.decode(kod) if kod else body)
    doc.make_links_absolute(url, resolve_base_href=True)
    kanaly = [(a.get("title") or "Kanál RSS", a.get("href")) for a in doc.cssselect("link[rel=alternate]")
              if re.search(r"rss|atom", a.get("type") or "") and a.get("href")]
    kanaly += [(" ".join(a.text_content().split()) or "Kanál RSS", a.get("href")) for a in doc.cssselect("a[href]")
               if re.search(r"rss|/feed/?$|\.atom", a.get("href"), re.I)]
    kanaly = list(dict((h, (t, h)) for t, h in reversed(kanaly) if h.startswith("http")).values())[::-1]
    skupiny = collections.defaultdict(list)
    for el in doc.iter():
        if isinstance(el.tag, str) and el.tag not in ("a", "html", "body", "head", "span", "td") and el.getparent() is not None \
                and not any(p.tag in _MIMO for p in [el, *el.iterancestors()]):
            skupiny[(el.getparent(), _trida(el))].append(el)
    navrhy = []
    for (rodic, sel), prvky in skupiny.items():
        s_odkazem = [(el, max(a, key=lambda x: len(x.text_content().strip()))) for el in prvky if (a := el.cssselect("a[href]"))]
        nadpisy = [" ".join(a.text_content().split()) for _, a in s_odkazem]
        ruzne = {t for t in nadpisy if len(t) >= 8}
        if len(ruzne) < 3 or len(ruzne) < 0.6 * len(prvky):
            continue
        el, a = s_odkazem[0]
        cesty = collections.Counter(_cesta(x, e) for e, x in s_odkazem)
        cesta = cesty.most_common(1)[0][0]
        m = {"polozky": f"{_trida(rodic)} > {sel}" if rodic.tag not in ("body", "html") else sel, "titulek": cesta, "url": f"{cesta}@href"}
        # the place where most items have a date: some may have another one inside their title
        data = collections.Counter(_cesta(d, e) for e, _ in s_odkazem for d in e.iter()
                                   if isinstance(d.tag, str) and not len(d) and len(t := (d.text or "").strip()) < 25 and _DATUM.search(t))
        if data and data.most_common(1)[0][1] >= 0.6 * len(s_odkazem):
            m["zverejneno"] = data.most_common(1)[0][0]
        delka = sum(map(len, ruzne)) / len(ruzne)
        navrhy.append((len(ruzne) * min(delka, 60) * (3 if "zverejneno" in m else 1), m))
    return kanaly, [m for _, m in sorted(navrhy, key=lambda x: -x[0])][:5]


# --- the proposal -----------------------------------------------------------------------------

def _id(nazev: str, obsazena: set[str]) -> str:
    zaklad = re.sub(r"^[^a-z]+", "", slug(nazev))[:40].strip("-") or "zdroj"
    n, i = zaklad, 2
    while n in obsazena:
        n, i = f"{zaklad}-{i}", i + 1
    return n


def rozvrh(n: int, zid: str) -> str:
    """The n-th schedule at a minute of its own, so that all sources don't download at once."""
    return ROZVRHY[n][0].format(m=5 + sum(zid.encode()) % 50)


def navrhni(url: str, obsazena: set[str], client: httpx.Client | None = None, kanal: bool = True) -> tuple[dict, str]:
    """(a source as the configuration would have it, a sentence on what was recognised); raises Nejde."""
    url = adresa(url)
    r = _stahni(url, client)
    body, host = r.content, (urlsplit(url).hostname or "").removeprefix("www.")
    zdroj = {"nazev": host, "druh": "zprava", "stranka": url}
    stahovani, m, co = {"url": url}, {}, ""
    zacatek = body.lstrip(b"\xef\xbb\xbf \r\n\t")[:300].lower()
    if body[:4] == b"PK\x03\x04":
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(body), read_only=True)
        except Exception:
            raise Nejde("Je to komprimovaný soubor, ale ne tabulka Excel.") from None
        ws, m = wb.worksheets[0], {}
        for i, row in enumerate(ws.iter_rows(max_row=15, values_only=True), 1):       # a title may stand above the header
            if m := _pole([str(h).strip() for h in row if h]):
                stahovani |= {"format": "xlsx", **({"radek_hlavicky": i} if i > 1 else {})}
                break
        co = "tabulka Excel"
    elif zacatek[:1] in (b"{", b"["):
        try:
            stahovani["format"], m = _json(json.loads(body))
        except ValueError as e:
            raise e if isinstance(e, Nejde) else Nejde("Vypadá to jako JSON, ale nejde přečíst.") from None
        co = {"ofn-uredni-deska": "úřední deska jako otevřená data", "geojson": "mapová data GeoJSON"}.get(stahovani["format"], "data JSON")
        if stahovani["format"] == "ofn-uredni-deska":
            zdroj["druh"] = "oznameni"
    elif re.search(rb"<(rss|feed|rdf:rdf)[\s>]", zacatek):
        stahovani["format"], atom = "rss", b"<feed" in zacatek
        m = {"klic": "id" if atom else "guid", "titulek": "title", "url": "link/@href" if atom else "link", "text": "summary" if atom else "description",
             "zverejneno": "updated" if atom else "pubDate"}
        if t := re.search(rb"<title[^>]*>(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?</title>", body, re.S):
            zdroj["nazev"] = " ".join(formaty.bez_html(t[1].decode("utf-8", "replace") or "").split())[:80] or host
        zdroj["po_zmizeni"] = "ponechat"         # a feed shows only the last few
        co = "kanál zpráv (RSS)"
    elif b"<html" in body[:5000].lower() or "html" in r.headers.get("content-type", ""):
        kanaly, seznamy = _html(body, url)
        for _, adr in kanaly[:4] if kanal else []:
            try:
                z, _ = navrhni(adr, obsazena, client, kanal=False)
            except Nejde:
                continue
            if z["stahovani"]["format"] == "rss":
                return {**z, "stranka": url}, "Stránka nabízí kanál zpráv (RSS), ten je spolehlivější než čtení stránky."
        if not seznamy:
            raise Nejde("Na stránce jsme nenašli seznam s odkazy. Zkuste adresu stránky, kde jsou zprávy vypsané pod sebou; "
                        "seznam, který se dotahuje až v prohlížeči, takhle číst nejde.")
        stahovani |= {"format": "html", **({"kodovani": k} if (k := _kodovani(body)) else {})}
        m, co = seznamy[0], "seznam na stránce"
        if t := re.search(rb"<title[^>]*>\s*(.*?)\s*</title>", body, re.S | re.I):
            import html
            zdroj["nazev"] = " ".join(html.unescape(t[1].decode("utf-8", "replace")).split())[:80] or host
    elif c := _csv(body):
        stahovani |= {"format": "csv", **c[0]}
        m, co = c[1], "tabulka CSV"
    else:
        raise Nejde("Formát téhle adresy portál neumí. Čte RSS, stránky se seznamem, JSON, GeoJSON, CSV a Excel.")
    if stahovani["format"] != "ofn-uredni-deska" and not (m.get("titulek") or m.get("text")):
        raise Nejde(f"Je to {co}, ale není poznat, kde je název položky. Přidejte zdroj ručně podle docs/ZDROJE.md.")
    zdroj["id"] = _id(zdroj["nazev"] if len(zdroj["nazev"]) < 45 else host, obsazena)
    zdroj |= {"stahovani": stahovani, "mapovani": m, "rozvrh": rozvrh(0, zdroj["id"])}
    return zdroj, f"Poznali jsme: {co}."


def vyzkousej(z: dict, client: httpx.Client | None = None) -> dict:
    """The preview: what the source would store ({pocet, zaznamy, chyba})."""
    try:
        zdroj = Zdroj(**z)
    except ValidationError as e:
        return {"pocet": 0, "zaznamy": [], "chyba": "; ".join(str(x["msg"]).removeprefix("Value error, ") for x in e.errors())}
    return jobs.zkusit(zdroj, client, limit=10)


def varovani(v: dict) -> list[str]:
    """What looks wrong about the preview."""
    if v["chyba"] or not v["zaznamy"]:
        return []
    rows, out = v["zaznamy"], []
    if not any(r["zverejneno"] or r["plati_od"] for r in rows):
        out.append("Žádná položka nemá datum: v novinkách budou podle dne, kdy je portál poprvé uvidí.")
    if not any(r["url"] for r in rows):
        out.append("Žádná položka nemá odkaz, lidé se nedostanou k podrobnostem.")
    if len({r["titulek"] for r in rows}) < 0.7 * len(rows):
        out.append("Názvy se opakují, nejspíš se čte jiné místo stránky, než chcete.")
    if len({fold(r["titulek"]) for r in rows if len(r["titulek"]) < 12}) > len(rows) / 2:
        out.append("Názvy jsou podezřele krátké, může to být nabídka webu místo zpráv.")
    dny = [d for r in rows if (d := formaty.when(r["zverejneno"]))]
    if dny and max(dny) < dt.datetime.now(dt.UTC) - dt.timedelta(days=365):
        out.append("Nejnovější položka je starší než rok, stránka se možná už nepoužívá.")
    return out


# --- into the configuration -------------------------------------------------------------------

def _yaml(z: dict) -> str:
    poradi = ("id", "nazev", "druh", "rozvrh", "jednotky", "stranka", "stahovani", "mapovani", "po_zmizeni")
    return yaml.safe_dump([{k: z[k] for k in poradi if z.get(k)}], allow_unicode=True, sort_keys=False, width=1000)


def pridej(text: str, z: dict) -> str:
    """The text of the configuration with the source at the end of `zdroje:`; raises Nejde."""
    from ..web import formular
    puvodni = formular._nacti(text) or {}
    ma_byt = {**puvodni, "zdroje": [*(puvodni.get("zdroje") or []), yaml.safe_load(_yaml(z))[0]]}
    hit = formular._dite(yaml.compose(text, Loader=yaml.SafeLoader), "zdroje")
    if hit is None:
        novy = text.rstrip("\n") + "\n\nzdroje:\n" + _odsad(_yaml(z), 2)
    else:
        klic, node = hit
        if isinstance(node, yaml.SequenceNode) and node.value and not node.flow_style:
            i = node.value[-1].end_mark.index                          # after the last item, its comment stays with it
            konec = len(text[:i].rstrip())
            nl = text.find("\n", konec)
            nl = len(text) if nl < 0 else nl
            novy = text[:nl] + "\n" + _odsad(_yaml(z), node.start_mark.column).rstrip("\n") + (text[nl:] or "\n")
        elif not getattr(node, "value", None):                         # `zdroje: []` or nothing after the colon
            konec = max(node.end_mark.index, klic.end_mark.index + 1)
            nl = text.find("\n", konec)
            nl = len(text) if nl < 0 else nl
            novy = text[:klic.end_mark.index] + ":" + text[konec:nl].rstrip() + "\n" + _odsad(_yaml(z), klic.start_mark.column + 2).rstrip("\n") + (text[nl:] or "\n")
        else:
            raise Nejde("Část zdroje: má v konfiguraci jiný tvar, přidejte zdroj v editoru.")
    try:
        if formular._nacti(novy) == ma_byt:
            return novy
    except yaml.YAMLError:
        pass
    raise Nejde("Zdroj nejde do vašeho souboru přidat tlačítkem, vložte ho do části zdroje: v editoru.")


def _odsad(text: str, n: int) -> str:
    return "".join(" " * n + line for line in text.splitlines(keepends=True))

