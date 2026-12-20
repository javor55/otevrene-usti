"""Index of an organ's published minutes and resolutions, from the configuration
(`organy[].zapisy`, petka.config.Zapisy): pages with links to the documents, optionally one
level of sub-pages (years), the links picked by a CSS selector and their titles read by a
regular expression with the meeting's number and date.

MO Pardubice V (the original portal): the landing page links one page per year (irregular
slugs, `/zmo5-2026`, `/2019-548`), each lists `a.document-Card` links titled
"Usnesení z 20. řádného jednání ZMO Pardubice V ze dne 17.12.2025" (no `vzor`: `parse_title`).
Ústí nad Labem: one page per organ, links "25. ZM Usnesení 473/25Z/26-488/25Z/26 (31.8.2026)".
"""

import hashlib
import html
import datetime as dt
import re
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from .. import config

UA = f"otevrena-petka (+{config.get().portal.url})"

_YEAR = re.compile(r"\b(19|20)\d{2}\b")
# The number is optional: the constituent meeting is sometimes published without it
# ("Usnesení a zápis z ustavujícího jednání … ze dne 18.11.2026"); it is always no. 1 of the term.
_MEETING = re.compile(
    r"(?:(?P<num>\d+)\.\s*|\b)(?:(?P<kind>řádné|mimořádné|ustavující)\w*\s+)?(?:jednání|zasedání)"
    r".*?ze dne\s+(?P<d>\d{1,2})\.\s*(?P<m>\d{1,2})\.\s*(?P<y>\d{4})", re.I | re.S)


@dataclass
class Document:
    body: str          # zmo | rmo (an assembly | a council, petka.config.Organ.body)
    year: int | None   # year page it was listed on, else the meeting's year
    url: str
    title: str
    number: int | None = None
    kind: str | None = None   # radne | mimoradne | ustavujici
    date: dt.date | None = None
    is_attachment: bool = False

    @property
    def meeting_id(self) -> str | None:
        if self.number is None or self.date is None:
            return None
        return f"{self.body}-{self.date:%Y-%m-%d}-{self.number}"


def parse_title(title: str, vzor: str | None = None) -> dict | None:
    """Meeting number, kind and date from a document's title. With `vzor` (the configuration's
    regular expression) a title it doesn't fit is no meeting document: None."""
    out: dict = {"is_attachment": bool(re.match(r"\s*Příloh", title, re.I))}
    if vzor:
        m = re.search(vzor, title)
        if not m:
            return None
        kind = (m.groupdict().get("kind") or "").lower()
        out.update(number=int(m["num"]),
                   kind={"mimořádné": "mimoradne", "ustavující": "ustavujici"}.get(kind, "radne"),
                   date=dt.date(int(m["y"]), int(m["m"]), int(m["d"])))
        return out
    m = _MEETING.search(title)
    if m and (m["num"] or (m["kind"] or "").lower() == "ustavující"):
        kind = (m["kind"] or "").lower()
        out.update(number=int(m["num"] or 1),
                   kind={"řádné": "radne", "mimořádné": "mimoradne",
                         "ustavující": "ustavujici"}.get(kind),
                   date=dt.date(int(m["y"]), int(m["m"]), int(m["d"])))
    return out


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA}, timeout=60, follow_redirects=True)


def _text(el) -> str:
    return html.unescape(" ".join(el.text_content().split())).strip()


def _page(http: httpx.Client, url: str):
    import lxml.html
    r = http.get(url)
    r.raise_for_status()
    return lxml.html.document_fromstring(r.content)


def documents(page, base: str, z: config.Zapisy, body: str, year: int | None) -> list["Document"]:
    """The meeting documents linked from one page (an lxml document)."""
    out = []
    for a in page.cssselect(z.odkazy):
        href = a.get("href")
        if not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        t = a.cssselect(z.nazev) if z.nazev else [a]
        title = _text(t[0]) if t else ""
        if not title:
            continue
        info = parse_title(title, z.vzor)
        if info is None:
            continue
        y = year or (info["date"].year if info.get("date") else None)
        out.append(Document(body=body, year=y, url=urljoin(base, href), title=title, **info))
    return out


def index_organ(http: httpx.Client, organ: config.Organ) -> list["Document"]:
    z = organ.zapisy
    docs: list[Document] = []
    for url in z.stranky:
        page = _page(http, url)
        if not z.podstranky:
            docs += documents(page, url, z, organ.body, None)
            continue
        subs = [(a.get("href"), _text(a)) for a in page.cssselect(z.podstranky) if a.get("href")]
        if not subs:
            raise RuntimeError(f"{organ.id}: na {url} nejsou podstránky „{z.podstranky}“ – změnila se stránka?")
        for href, label in subs:
            y = _YEAR.search(label)
            sub = urljoin(url, href)
            docs += documents(_page(http, sub), sub, z, organ.body, int(y[0]) if y else None)
    if not docs:
        raise RuntimeError(f"{organ.id}: žádný dokument jednání na {', '.join(z.stranky)} – změnila se stránka?")
    return docs


def index(http: httpx.Client) -> list["Document"]:
    """Every configured organ's documents (`organy[].zapisy`)."""
    return [d for o in config.get().organy if o.zapisy for d in index_organ(http, o)]


def download(http: httpx.Client, url: str) -> tuple[bytes, str]:
    r = http.get(url)
    r.raise_for_status()
    return r.content, hashlib.sha256(r.content).hexdigest()
