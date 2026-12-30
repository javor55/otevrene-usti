"""Reading a source's document: the items in it (`polozky`) and a field of an item (a path),
for each format of petka.zdroje.model.Format. Then the mapping of an item to a record.

No I/O here: `items(body, zdroj)` gets the downloaded bytes, so tests and the admin's
"Vyzkoušet" run on any document.
"""

import csv
import datetime as dt
import email.utils
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any
from urllib.parse import urljoin, urlsplit

from lxml import etree

from ..spolecne import cas
from .model import DO_KALENDARE, Zdroj


class FormatError(ValueError):
    """The document isn't what the configuration says (not JSON, no items where expected)."""


# --- paths ------------------------------------------------------------------------------------

_STEP = re.compile(r"([^.\[\]]+)|\[(\*|-?\d+)\]")


def _steps(path: str) -> list[str | int]:
    """`a.b[0].c[*]` -> ["a", "b", 0, "c", "*"]."""
    out: list[str | int] = []
    for name, index in _STEP.findall(path.removeprefix("$").lstrip(".")):
        out.append(name if name else ("*" if index == "*" else int(index)))
    return out


def json_get(value: Any, path: str) -> list[Any]:
    """Every value at a JSON path (`*` fans out over a list)."""
    cur = [value]
    for step in _steps(path):
        nxt = []
        for v in cur:
            if step == "*":
                nxt += v if isinstance(v, list) else list(v.values()) if isinstance(v, dict) else []
            elif isinstance(step, int):
                if isinstance(v, list) and -len(v) <= step < len(v):
                    nxt.append(v[step])
            elif isinstance(v, dict) and step in v:
                nxt.append(v[step])
        cur = nxt
    return cur


def _xml_get(el: ET.Element, path: str) -> list[Any]:
    if path.startswith("@"):
        v = el.get(path[1:])
        return [v] if v is not None else []
    if "/@" in path:
        sub, attr = path.rsplit("/@", 1)
        return [e.get(attr) for e in el.findall(sub) if e.get(attr) is not None]
    return [(e.text or "").strip() for e in el.findall(path)]


SABLONA = re.compile(r"{([^{}]*[^{}\d,][^{}]*)}")          # {path}; not the braces of a regular expression, \d{1,2}
VYRAZ = " =~ "


def _text(el) -> str:
    return " ".join(el.text_content().split())


@lru_cache(maxsize=512)
def _inside(sel: str):
    """XPath of a CSS selector among the item's descendants only. lxml's `el.cssselect` also
    matches the item itself (descendant-or-self), so `div:nth-child(2)` on a board row that is
    itself the 2nd <div> of its list would give the whole row instead of its second column."""
    from cssselect import HTMLTranslator
    return etree.XPath(HTMLTranslator().css_to_xpath(sel, prefix="descendant::"))


_BARE_AMP = re.compile(rb"&(?!(?:[A-Za-z][A-Za-z0-9]*|#[0-9]+|#x[0-9A-Fa-f]+);)")


def _xml_root(body: bytes) -> ET.Element:
    """The parsed document; a bare `&` (an unescaped link such as `?set=a.1&type=3`, the common
    fault of hand-made feeds, e.g. ÚMO Střekov) is escaped and parsing tried once more."""
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        fixed = _BARE_AMP.sub(b"&amp;", body)
        if fixed == body:
            raise
        return ET.fromstring(fixed)


def _html_get(el, path: str) -> list[Any]:
    """A CSS selector inside an HTML item: its text, `sel@attr`, `@attr` of the item, `.` itself; `^ sel` in the whole page."""
    if path.startswith("^"):
        el, path = el.getroottree().getroot(), path[1:]
    sel, _, attr = path.partition("@")
    sel = sel.strip()
    found = [el] if sel in ("", ".") else _inside(sel)(el)
    if attr:
        return [e.get(attr).strip() for e in found if e.get(attr)]
    return [_text(e) for e in found]


def get(item: Any, path: str | None) -> Any:
    """The first value at `path` in an item (dict for JSON/CSV, Element for XML, lxml element for
    HTML), or None. A Czech OFN text {"cs": …} gives its Czech text."""
    if not path:
        return None
    if SABLONA.search(path) and not isinstance(item, ET.Element):          # (in XML braces are a namespace)
        hodnoty = {p: get(item, p) for p in SABLONA.findall(path)}
        return None if None in hodnoty.values() else SABLONA.sub(lambda m: str(hodnoty[m[1]]), path)
    if VYRAZ in path:
        path, _, vyraz = path.partition(VYRAZ)
        m = re.search(vyraz.strip(), str(get(item, path.strip()) or ""), re.S)
        return (m[1] if m.re.groups else m[0]).strip() if m else None
    if isinstance(item, ET.Element):
        vals = _xml_get(item, path)
    elif hasattr(item, "cssselect"):
        vals = _html_get(item, path)
    else:
        vals = json_get(item, path)
    for v in vals:
        if isinstance(v, dict) and "cs" in v:
            v = v["cs"]
        if v not in (None, "", [], {}):
            return v
    return None


def cesty(path: str) -> list[str]:
    """The plain paths inside a mapped value: of a template, without the regular expressions."""
    return [p.partition(VYRAZ)[0].strip() for p in (SABLONA.findall(path) or [path])]


def vyrazy(path: str) -> list[str]:
    """The regular expressions of a mapped value."""
    return [p.partition(VYRAZ)[2].strip() for p in (SABLONA.findall(path) or [path]) if VYRAZ in p]


# --- documents --------------------------------------------------------------------------------

def _strip_ns(root: ET.Element) -> None:
    """RSS/Atom without namespaces in tags, so `title` finds `{http://www.w3.org/2005/Atom}title`."""
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = el.tag.split("}", 1)[1]


def _stranka(body: bytes, kodovani: str | None, encoding: str | None, url: str):
    """The parsed HTML page at `url`."""
    import lxml.html
    from lxml.etree import ParserError
    try:
        # the page says its encoding itself; when it doesn't, the server's answer does
        jen_server = encoding if not re.search(rb"<meta[^>]+charset|<\?xml[^>]+encoding", body[:4096], re.I) else None
        doc = (lxml.html.document_fromstring(body.decode(kodovani)) if kodovani
               else lxml.html.document_fromstring(body, parser=lxml.html.HTMLParser(encoding=jen_server)))
    except ParserError as e:
        raise ValueError(str(e)) from None
    doc.make_links_absolute(url, resolve_base_href=True)   # links work off the page
    return doc


def podrobnosti(body: bytes, z: Zdroj, url: str, encoding: str | None = None) -> dict:
    """What an item's own page adds (`podrobnosti`): {text, adresa, atributy}, only what is there."""
    try:
        doc = _stranka(body, None, encoding, url)
    except ValueError as e:
        raise FormatError(f"{z.id}: stránka položky není HTML: {e}") from None
    p = z.podrobnosti
    pole = {"text": bez_html(_str(get(doc, p.text))), "adresa": _str(get(doc, p.adresa))}
    atributy = {k: v for k, c in p.atributy.items() if k not in z.neukladat and (v := get(doc, c)) not in (None, "")}
    return {**{k: v for k, v in pole.items() if v}, **({"atributy": atributy} if atributy else {})}


def items(body: bytes, z: Zdroj, encoding: str | None = None) -> list[Any]:
    """The items of a document of source `z`."""
    fmt, where = z.stahovani.format, z.mapovani.polozky
    try:
        if fmt in ("json", "geojson", "ofn-uredni-deska"):
            doc = json.loads(body)
            default = {"geojson": "features[*]", "ofn-uredni-deska": "informace[*]"}.get(fmt)
            path = where or default
            if path:
                found = json_get(doc, path)
            else:
                found = doc if isinstance(doc, list) else [doc]
            return [x for x in found if isinstance(x, dict)]
        if fmt == "csv":
            text = body.decode(z.stahovani.kodovani or encoding or "utf-8-sig")
            return list(csv.DictReader(io.StringIO(text), delimiter=z.stahovani.oddelovac))
        if fmt == "xlsx":
            return _xlsx(body, z)
        if fmt in ("xml", "rss"):
            root = _xml_root(body)
            if fmt == "rss":
                _strip_ns(root)
            path = where or (".//item" if fmt == "rss" and root.find(".//item") is not None else
                             ".//entry" if fmt == "rss" else "./*")
            return root.findall(path)
        if fmt == "html":
            doc = _stranka(body, z.stahovani.kodovani, encoding, z.stahovani.url)
            found = doc.cssselect(where)
            if not found:
                raise FormatError(f"{z.id}: selektor položek „{where}“ na stránce nic nenašel "
                                  "(změnila se stránka?)")
            return found
    except (ValueError, ET.ParseError, UnicodeDecodeError) as e:
        raise FormatError(f"{z.id}: dokument není platný {fmt}: {e}") from None
    raise FormatError(f"{z.id}: neznámý formát {fmt}")


def _xlsx(body: bytes, z: Zdroj) -> list[dict]:
    """Rows of a sheet under its header row as {column header: value}; empty rows skipped."""
    import zipfile

    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        raise ValueError(f"není to sešit XLSX ({e})") from None
    if z.stahovani.list and z.stahovani.list not in wb.sheetnames:
        raise FormatError(f"{z.id}: v sešitu není list „{z.stahovani.list}“ (jsou: {', '.join(wb.sheetnames)})")
    ws = wb[z.stahovani.list] if z.stahovani.list else wb.worksheets[0]
    rows = ws.iter_rows(min_row=z.stahovani.radek_hlavicky, values_only=True)
    header = [str(h).strip() if h is not None else f"sloupec{i + 1}" for i, h in enumerate(next(rows, ()))]
    out = []
    for row in rows:
        if all(v in (None, "") for v in row):
            continue
        out.append({h: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for h, v in zip(header, row)})
    wb.close()
    return out


# --- records ----------------------------------------------------------------------------------

@dataclass
class Zaznam:
    """One record of a source (petka.zdroje, ADR 0004)."""
    zdroj: str
    klic: str
    druh: str
    titulek: str
    text: str | None = None
    url: str | None = None
    zverejneno: dt.datetime | None = None
    plati_od: dt.datetime | None = None
    plati_do: dt.datetime | None = None
    lat: float | None = None
    lon: float | None = None
    adresa: str | None = None
    jednotky: list[str] = field(default_factory=list)
    atributy: dict[str, Any] = field(default_factory=dict)

    def json(self) -> dict:
        d = dict(self.__dict__)
        for k in ("zverejneno", "plati_od", "plati_do"):
            d[k] = d[k].isoformat() if d[k] else None
        return d


_CZ_DATE = re.compile(r"^\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})(?:\s+(\d{1,2}):(\d{2}))?")


def when(value: Any) -> dt.datetime | None:
    """A date or time from a source: ISO 8601, RFC 822 (RSS), Czech `1. 2. 2026 [10:00]`, OFN
    `{"datum": …}` / `{"datum_a_čas": …}`. Always with a zone: a time without one is local
    (`portal.casove_pasmo`), a time with one stays as it is."""
    if value is None or value == "":
        return None
    if isinstance(value, dict):
        return when(value.get("datum_a_čas") or value.get("datum") or value.get("datum_a_cas"))
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(value / 1000 if value > 1e11 else value, dt.UTC)
    s = str(value).strip()
    try:
        return _zoned(dt.datetime.fromisoformat(s.replace("Z", "+00:00")))
    except ValueError:
        pass
    m = _CZ_DATE.match(s)
    try:
        if m:
            d, mo, y, h, mi = m.groups()
            return _zoned(dt.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0)))
        t = email.utils.parsedate_to_datetime(s)
        # RFC 822 „-0000“ is UTC, but Python gives it without a zone
        return t.replace(tzinfo=dt.UTC) if t.tzinfo is None and s.endswith("-0000") else _zoned(t)
    except (TypeError, ValueError):      # also a day that doesn't exist (31. 2.)
        return None


def _zoned(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else cas.mistni(t)


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def bezpecna_url(value: Any, base: str) -> str | None:
    """A link from a source as it may go on a page: absolute (a relative one is completed from the
    source's address `base`) and http(s) only. Anything else – `javascript:`, `data:` – would run in
    the portal's own domain, so it gives None. Control characters go first, as browsers drop them
    („java\\tscript:“)."""
    s = _CONTROL.sub("", _str(value) or "").strip()
    if not s:
        return None
    try:
        url = urljoin(base, s)
        parts = urlsplit(url)
    except ValueError:                   # „http://[“
        return None
    return url if parts.scheme in ("http", "https") and parts.netloc else None


def _num(value: Any) -> float | None:
    """A number, also „50,66“ and a coordinate with its side „50.6641336N“."""
    try:
        s = str(value).strip().replace(",", ".")
        if m := re.fullmatch(r"([\d.]+)\s*°?\s*([NSEW])", s):
            return -float(m[1]) if m[2] in "SW" else float(m[1])
        return float(s) if value not in (None, "") else None
    except ValueError:
        return None


def _str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    s = str(value).strip()
    return s or None


_TAG = re.compile(r"</?[a-z][a-z0-9]*(\s[^<>]*)?/?>", re.I)
_BLOCK = {"p", "div", "br", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}


def bez_html(s: str | None) -> str | None:
    """A text a source gives as HTML (most RSS descriptions) as plain text, a paragraph a line;
    pictures and scripts are gone. Text without tags stays as it is („a < b“)."""
    if not s or not _TAG.search(s):
        return s
    import lxml.html
    root = lxml.html.fragment_fromstring(s, create_parent="div")
    out = []

    def walk(el):
        if not isinstance(el.tag, str) or el.tag in ("script", "style"):
            out.append(el.tail or "")
            return
        out.append(("\n" if el.tag in _BLOCK else "") + (el.text or ""))
        for child in el:
            walk(child)
        out.append(("\n" if el.tag in _BLOCK else "") + (el.tail or ""))
    walk(root)
    lines = (" ".join(line.split()) for line in "".join(out).splitlines())
    return "\n".join(line for line in lines if line) or None


def _ofn_board(item: dict, z: Zdroj) -> dict:
    """The OFN Úřední deska profile: fields of one `informace`. `typ` is the kind of notice
    (uredni_deska.source.kind): a delivery (`doruceni`) names its addressee, so once it is taken
    down jobs.stahnout drops the name (as the board section does). The OFN `popis` is never
    read: boards repeat the title in it and add dates of birth."""
    from ..uredni_deska.source import kind
    docs = [{"nazev": get(d, "název") or "Dokument", "url": d["url"]}
            for d in item.get("dokument") or [] if isinstance(d, dict) and d.get("url")]
    return {
        "klic": get(item, "iri") or get(item, "url"), "titulek": get(item, "název"), "url": get(item, "url"),
        "zverejneno": get(item, "vyvěšení"), "od": get(item, "vyvěšení"), "do": get(item, "relevantní_do"),
        "atributy": {"typ": kind(get(item, "název") or "", when(get(item, "vyvěšení")),
                             when(get(item, "relevantní_do"))),
                     "cislo_jednaci": get(item, "číslo_jednací"), "spisova_znacka": get(item, "spisová_značka"),
                     "agenda": [get(a, "název") or a for a in item.get("agenda") or []] or None,
                     "dokumenty": docs or None},
    }


def _odkaz(html: Any) -> str | None:
    """The first link to another web in a text given as HTML."""
    m = re.search(r"""<a\s[^>]*?href=["'](https?://[^"'\s]+)""", html, re.I) if isinstance(html, str) else None
    return m[1].replace("&amp;", "&") if m else None


def record(item: Any, z: Zdroj) -> Zaznam | None:
    """The record of one item, None when it has no title nor text (nothing to show)
    or the source leaves it out (`vynechat`)."""
    m = z.mapovani
    if z.stahovani.format == "ofn-uredni-deska":
        f = _ofn_board(item, z)
        f["atributy"].update({k: get(item, p) for k, p in m.atributy.items()})
    else:
        f = {k: get(item, getattr(m, k)) for k in ("klic", "titulek", "text", "url", "zverejneno", "od", "do",
                                                    "lat", "lon", "adresa")}
        f["atributy"] = {k: get(item, p) for k, p in m.atributy.items()}
        if z.stahovani.format == "geojson" and f["lat"] is None and isinstance(item.get("geometry"), dict):
            g = item["geometry"]
            if g.get("type") == "Point" and len(g.get("coordinates") or []) >= 2:
                f["lon"], f["lat"] = g["coordinates"][:2]
            elif g:
                f["atributy"]["geometrie"] = g
    for k, v in z.doplnit.items():
        kam, k = (f["atributy"], k.removeprefix("atributy.")) if k.startswith("atributy.") else (f, k)
        if kam.get(k) in (None, ""):
            kam[k] = v
    if any(not re.search(vyraz, _str(f.get(k, f["atributy"].get(k))) or "") for k, vyraz in z.jen.items()):
        return None
    if (z.druh in DO_KALENDARE or m.od and z.druh == "akce") and when(f.get("od")) is None:
        return None                            # an item of a calendar without a day is a heading, a menu
    if not f["atributy"].get("odkaz") and (u := _odkaz(f.get("text"))) and (u := bezpecna_url(u, z.stahovani.url)):
        f["atributy"]["odkaz"] = u             # „více zde“: the text is stored without its links
    titulek, text = _str(f.get("titulek")), bez_html(_str(f.get("text")))
    if not titulek and not text:
        return None
    if any(re.search(v, titulek or "", re.I) for v in z.vynechat):
        return None
    attrs = {k: v for k, v in f["atributy"].items() if v not in (None, "", []) and k not in z.neukladat}
    if isinstance(attrs.get("dokumenty"), list):
        docs = [{**d, "url": u} if isinstance(d, dict) else d for d in attrs["dokumenty"]
                if not isinstance(d, dict) or (u := bezpecna_url(d.get("url"), z.stahovani.url))]
        attrs = {**attrs, "dokumenty": docs}
    for nazev, hodnoty in z.kategorie.items():
        if {str(v) for v in attrs.values()} & set(hodnoty):
            attrs["kategorie"] = nazev
            break
    klic = _str(f.get("klic")) or hashlib.sha1(
        json.dumps([titulek, text, _str(f.get("url")), _str(f.get("od"))], ensure_ascii=False).encode()).hexdigest()[:20]
    return Zaznam(
        zdroj=z.id, klic=klic, druh=z.druh, titulek=titulek or (text or "")[:120], text=text,
        url=bezpecna_url(f.get("url"), z.stahovani.url), zverejneno=when(f.get("zverejneno")), plati_od=when(f.get("od")), plati_do=when(f.get("do")),
        lat=_num(f.get("lat")), lon=_num(f.get("lon")), adresa=_str(f.get("adresa")),
        jednotky=list(z.jednotky), atributy=attrs,
    )


def records(body: bytes, z: Zdroj, encoding: str | None = None) -> list[Zaznam]:
    """Every record of a document, each key once (the first wins)."""
    out, seen = [], set()
    for it in items(body, z, encoding):
        r = record(it, z)
        if r and r.klic not in seen:
            seen.add(r.klic)
            out.append(r)
    return out
