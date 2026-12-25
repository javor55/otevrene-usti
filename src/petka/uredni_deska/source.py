"""The official boards (úřední desky) the section shows, from the configuration.

A board is a source (`zdroje:` in the configuration, petka.zdroje) named in
`sekce.uredni-deska.zdroje`; its format is anything petka.zdroje reads. The open formal norm
(OFN) "Úřední deska" (`format: ofn-uredni-deska`, https://ofn.gov.cz/úřední-desky/2021-07-20/)
gives the richest notices: file number, department, agenda, attachments. A board on a web page
(`format: html`, CSS selectors) gives the title, link and dates.

The boards are fetched by `deska-update` into the `notices` table, not by the source's own
`zdroj-<id>` task (petka.beh.ulohy leaves them out), so a notice is never listed twice.

A board of a source whose `jednotky` hold the web's obvod concerns that obvod as a whole; on
the other boards (the city's) a notice concerns it when its texts name the obvod (`vzor`, from
the obvod's `parametry.deska_vzor` or its names) or one of its streets. A web about the whole
town takes every notice.

The feed is a snapshot of what is posted right now: a notice that disappears from it was
taken down (sejmuto). History is kept by the job, not by the source.
"""

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx

from .. import config, obvody
from ..spolecne import cas
from ..usneseni.text import fold
from ..zdroje.model import Zdroj


@dataclass(frozen=True)
class Board:
    id: str
    name: str
    url: str        # the machine-readable feed (or the page the notices are read from)
    page: str       # the board for people
    vlastni: bool   # everything on it concerns the web's own unit
    zdroj: Zdroj | None = None

    @property
    def obvod(self) -> obvody.TownObvod | None:
        """The obvod whose own board this is (its source's only unit), else None (the city's)."""
        units = [obvody.TOWN_BY_ID[j] for j in (self.zdroj.jednotky if self.zdroj else []) if j in obvody.TOWN_BY_ID]
        return units[0] if len(units) == 1 else None

    @property
    def short(self) -> str:
        """Who posted it, in a few words: „MO Pardubice V“, „ÚMO Střekov“, „magistrát“."""
        return self.obvod.abbr if self.obvod else "magistrát"

    @property
    def ofn(self) -> bool:
        return self.zdroj is not None and self.zdroj.stahovani.format == "ofn-uredni-deska"


def board(z: Zdroj, unit: obvody.Obvod | None = None) -> Board:
    """The board of source `z`, as seen from the web of `unit` (default: the first web)."""
    unit = unit or obvody.DEFAULT
    url = str(httpx.URL(z.stahovani.url, params=z.stahovani.parametry or None))
    return Board(z.id, z.nazev, url, z.stranka or z.stahovani.url, unit.whole_town or unit.id in z.jednotky, z)


def configured(cfg: config.Config | None = None) -> list[Board]:
    """The boards named in `sekce.uredni-deska.zdroje`, in that order."""
    cfg = cfg or config.get()
    s = cfg.sekce.get("uredni-deska")
    by_id = {z.id: z for z in cfg.zdroje}
    return [board(by_id[i]) for i in (s.zdroje if s else []) if i in by_id]


BOARDS = configured()
BY_ID = {b.id: b for b in BOARDS}
def own(board_id: str) -> bool:
    """Is it an obvod's own board (not the city's)? Its copy of a notice goes first."""
    b = BY_ID.get(board_id)
    return bool(b and b.obvod)


def hosts(boards: list[Board] | None = None) -> str:
    """The webs the boards are on, for a sentence: „usti.cz, mesto-ul.cz a strekov.cz“."""
    hs = list(dict.fromkeys(urlparse(b.page).hostname.removeprefix("www.") for b in (boards or BOARDS)
                            if urlparse(b.page).hostname))
    return " a ".join([", ".join(hs[:-1]), hs[-1]]) if len(hs) > 1 else (hs[0] if hs else "webu úřadu")


# where the boards' data are listed in the national catalogue (NKOD), if the section says so
NKOD = (getattr(config.get().sekce.get("uredni-deska"), "model_extra", None) or {}).get("katalog")
OFN = "https://ofn.gov.cz/úřední-desky/2021-07-20/"

TIMEOUT = httpx.Timeout(30, connect=10)
HEADERS = {"User-Agent": config.user_agent(),
           "Accept": "application/ld+json, application/json"}


@dataclass
class Fetched:
    status: int                  # 200, or 304 when the conditional request says unchanged
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    encoding: str | None = None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


def _zdroj(board: Board) -> Zdroj:
    return board.zdroj or Zdroj(id=board.id, nazev=board.name, druh="oznameni",
                                stahovani={"url": board.url, "format": "ofn-uredni-deska"})


def otisk(board: Board) -> str:
    """The fingerprint of the board's configuration (petka.zdroje.jobs.otisk)."""
    from ..zdroje.jobs import otisk as z_otisk
    return z_otisk(_zdroj(board))


def fetch(board: Board, etag: str | None = None, last_modified: str | None = None,
          client: httpx.Client | None = None) -> Fetched:
    """Download one board (its source's URL, parameters and headers); raises on network errors
    and non-2xx answers."""
    from ..zdroje.jobs import download
    z = _zdroj(board)
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=True)
    try:
        r = download(z, client, etag, last_modified)
        if r.status_code == 304:
            return Fetched(304, etag=etag, last_modified=last_modified)
        return Fetched(r.status_code, r.content, r.headers.get("etag"), r.headers.get("last-modified"), r.encoding)
    finally:
        if own:
            client.close()


# --- parsing --------------------------------------------------------------------------------

def _text(v) -> str | None:
    """OFN multilingual text {"cs": …} (or a plain string some publishers send)."""
    if isinstance(v, dict):
        v = v.get("cs") or next((x for x in v.values() if isinstance(x, str)), None)
    if not isinstance(v, str):
        return None
    v = re.sub(r"\s+", " ", v).strip()
    return v or None


def _date(v) -> dt.date | None:
    """The local day of an OFN time instant {"datum": "2026-10-22"} or {"datum_a_čas":
    "2026-10-22T08:00:00+02:00"}; {"nespecifikovaný": true} (no end date) gives None."""
    if not isinstance(v, dict):
        return None
    s = v.get("datum") or v.get("datum_a_čas")
    if not isinstance(s, str):
        return None
    try:
        if len(s) > 10:                  # „…T22:30:00Z“ is already the next day here
            return cas.mistni(dt.datetime.fromisoformat(s)).date()
    except ValueError:
        pass
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        return None


def notice_id(board: str, url: str) -> str:
    """Stable id from the notice's URL: `mo5-15531` for …/obvody?id=15531."""
    q = parse_qs(urlparse(url).query).get("id")
    if q and q[0].isdigit():
        return f"{board}-{q[0]}"
    return f"{board}-{hashlib.sha1(url.encode()).hexdigest()[:12]}"


def vzor(unit: obvody.Obvod | None = None) -> re.Pattern | None:
    """How texts name the obvod of a web (accents and case folded): its `parametry.deska_vzor`
    (a regular expression; MO Pardubice V: „MO Pardubice V“, „ÚMO 5“, „OE UMO5/…“, never
    „Pardubice VII“), else its full name and abbreviation as whole words. None for the whole town."""
    unit = unit or obvody.DEFAULT
    if unit.whole_town:
        return None
    if unit.params.get("deska_vzor"):
        return re.compile(unit.params["deska_vzor"])
    names = sorted({fold(n) for n in (unit.name, unit.abbr) if n}, key=len, reverse=True)
    return re.compile("|".join(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])" for n in names))


def mentions(unit: obvody.Obvod | None, *texts: str | None) -> bool:
    """Do these texts name the obvod of `unit` (default: the first web's)? Always for the whole town."""
    rx = vzor(unit)
    return rx is None or bool(rx.search(fold(" ".join(t for t in texts if t))))


def _spans(t: str, name: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(rf"(?<![a-z0-9]){re.escape(fold(name))}(?![a-z0-9])", t)]


def names_street(title: str, streets: list[str], town: list[str] = ()) -> bool:
    """Does a magistrát title name one of these streets („… v ulici Čs. armády v Pardubicích“)?
    The magistrát never writes „MO V“ on its traffic orders, only the street; a whole name, accents
    and case ignored, so „Palacha“ alone or „Jana Palachova“ do not count. A match inside a longer
    street name of the town (`town`, all its streets) is that other street: MO V's „Svobody“ is not
    „Generála Svobody“ in Rosice."""
    t = fold(title)
    longer = [sp for name in town if name for sp in _spans(t, name)]
    for s in streets:
        if not s:
            continue
        for a, b in _spans(t, s):
            if not any(c <= a and b <= d and d - c > b - a for c, d in longer):
                return True
    return False


# What kind of notice it is, from its title (our label, not the city's). First match wins,
# so the specific kinds go before the broad ones ("Veřejná vyhláška – oznámení o uložení
# písemnosti" is a delivery, not a regulation).
KINDS = [
    ("doruceni", "Doručení písemnosti", r"pisemnost|vyzvednuti silnicniho vozidla"),
    ("jednani", "Zasedání a jednání", r"pozvank|zasedani|ustavujic|jednani zastupitelstva|vypis\w* z usneseni"),
    ("nalezy", "Ztráty a nálezy",
     r"nalez(eni|y|u|ni)\b|ztrat\w* a nalez|\bnalezen\w* vec"
     # a found thing is often posted just as „Oznámení - batoh“
     r"|^oznameni\s*-\s*(batoh|kabelk|task|klic|mobil|telefon|penezenk|sluchatk|bryl|doklad|hodink|kolobezk|jizdni kolo)"),
    ("volby", "Volby", r"\bvol(b|eb|ic)"),
    ("doprava", "Doprava a uzavírky",
     r"uprav\w* provozu|uzavirk|objizd|dopravni"
     # offices shorten it: místní/přechodná úprava (MÚ, PÚ, PÚP), dopravní značení (DZ), vyhrazené
     # parkování (VP). MÚ alone is also a town office and PÚ a land office, so only in pairs
     r"|\b(mu|pu)\s*-?\s*(dz|vp)\b|\bdz\s*-?\s*(mu|pu)\b|\b(mu|vv)\s*-\s*pu\b|\bpup\b"),
    ("energie", "Přerušení dodávek energií", r"preruseni dodav|odstavk\w* (elektr|plyn|vod)|^oznameni cez\b"),
    ("dotace", "Dotace", r"dotac|grant"),
    ("rozpocet", "Rozpočet a hospodaření", r"rozpoc(e)?t|zaverecn\w* uc(e)?t|hospodareni|\bro ?\d{6}\b"),
    ("poplatky", "Místní poplatky", r"poplat|predpisn\w* seznam|ohlasov\w* povinnost"),
    ("drazby", "Dražby a aukce", r"drazb|drazebni|aukc"),
    ("zakazky", "Zakázky", r"vyberov\w* rizeni|zakazk"),
    ("majetek", "Majetek a pronájmy",
     r"zamer\w* (o |na )?(prod|pronaj|smen|propacht|pacht|vypujc|darov|bezuplat)|prodej|pronaj|pacht|vypujc|nebytov|^zverejneni c"
     r"|zamer\w* .*\bsml(ouv\w*|\.)|\bsmlouv\w* o najmu"),
    ("prostredi", "Životní prostředí",
     r"\bozp\b|zivotni\w* prostredi|verejn\w* zelen|hydrogeolog|"
     r"nakladani s vodami|odpadni\w* vod|\blesu\b|lesni|stromov|kacen|drevin|odchyt|ochran\w* prirody"),
    ("stavby", "Stavby a řízení",
     # statements on a building project: jednotné environmentální (JES), koordinované závazné (KZS)
     r"\bjes\b|\bkzs\b|zavazn\w* stanovisk|stavb|stavebn|rizeni|uzemn|kolaudac|podklad\w* rozhodnuti|cyklostezk|chodnik"),
    ("predpisy", "Vyhlášky a předpisy", r"obecne zavazn|\bozv\b|pravni\w* predpis|narizeni|smernic"),
    ("informace", "Poskytnuté informace", r"106/1999|zadost|odpoved|sdeleni"),
]
KIND_LABEL = {k: label for k, label, _ in KINDS} | {"ostatni": "Ostatní"}


def kind(title: str, published: dt.date | None = None, valid_until: dt.date | None = None) -> str:
    t = fold(title)
    k = next((k for k, _, rx in KINDS if re.search(rx, t)), "ostatni")
    # answers to requests under the Act 106/1999 stay posted for ten years and their titles
    # are just the subject ("Průměrné platy")
    if k == "ostatni" and published and valid_until and (valid_until - published).days > 9 * 365:
        k = "informace"
    return k


def parse(doc: dict, board: Board) -> list[dict]:
    """Rows for the `notices` table from one board's OFN document. Items without a URL or a
    title are skipped (the OFN requires both); a link that isn't http(s) is left out."""
    from ..zdroje.formaty import bezpecna_url
    out, seen = [], set()
    for item in doc.get("informace") or []:
        if not isinstance(item, dict):
            continue
        url = item.get("url") or item.get("iri")
        title = _text(item.get("název"))
        if not url or not title:
            continue
        nid = notice_id(board.id, url)
        if nid in seen:
            continue
        seen.add(nid)
        department = _text(item.get("odbor")) or _text((item.get("zveřejnil") or {}).get("název")
                                                       if isinstance(item.get("zveřejnil"), dict) else None)
        reference = _text(item.get("číslo_jednací"))
        if reference and re.fullmatch(r"[xX]+", reference):   # the city's placeholder "xxx"
            reference = None
        agenda = [a for a in (_text(x.get("název")) if isinstance(x, dict) else _text(x)
                              for x in (item.get("agenda") or [])) if a]
        attachments = [{"title": _text(d.get("název")) or "Dokument", "url": u}
                       for d in item.get("dokument") or []
                       if isinstance(d, dict) and (u := bezpecna_url(d.get("url"), board.url))]
        published, valid_until = _date(item.get("vyvěšení")), _date(item.get("relevantní_do"))
        out.append({
            "id": nid, "board": board.id, "url": bezpecna_url(url, board.url) or "", "title": title,
            "published": published, "valid_until": valid_until,
            "agenda": agenda, "kind": kind(title, published, valid_until), "reference": reference,
            "file_mark": _text(item.get("spisová_značka")), "department": department,
            "attachments": attachments,
            "vlastni": board.vlastni or mentions(None, title, department, reference, *agenda),
        })
    return out


# „č.j.: MMUL/ODM/SÚ/501794/2026/GuKa“, „č.j. MeUVM 139437/2026“ (a code, then the number)
_CJ = re.compile(r"\bč\.\s*j\.\s*:?\s*([^\s,;]*\d[^\s,;]*|[A-Za-zÚú]{2,8}\s+\d[^\s,;]*)", re.I)


def from_records(recs, board: Board) -> list[dict]:
    """Rows for the `notices` table from the records of a board in any other format (petka.zdroje):
    title, link and dates; the file number („č. j.: MMUL/ODM/…“) from the title or text. The text
    itself is not stored (as with the OFN `popis`): it only helps to tell whom a notice concerns."""
    out, seen = [], set()
    for r in recs:
        url = r.url or ""
        nid = notice_id(board.id, url) if url else f"{board.id}-{r.klic[:20]}"
        if nid in seen or not r.titulek:
            continue
        seen.add(nid)
        published = cas.mistni(r.zverejneno).date() if r.zverejneno else None
        valid_until = cas.mistni(r.plati_do).date() if r.plati_do else None
        ref = r.atributy.get("cislo_jednaci") or next(
            (m.group(1) for t in (r.titulek, r.text) if t for m in [_CJ.search(t)] if m), None)
        out.append({
            "id": nid, "board": board.id, "url": url, "title": r.titulek,
            "published": published, "valid_until": valid_until, "agenda": [],
            "kind": kind(r.titulek, published, valid_until), "reference": ref,
            "file_mark": r.atributy.get("spisova_znacka"), "department": r.atributy.get("odbor"),
            "attachments": [], "vlastni": board.vlastni or mentions(None, r.titulek, r.text, ref),
        })
    return out


def rows(f: Fetched, board: Board) -> list[dict]:
    """The notices of one downloaded board: OFN read in full, any other format through the
    board source's mapping."""
    if board.zdroj is None or board.ofn:
        import json
        return parse(json.loads(f.body), board)
    from ..zdroje.formaty import records
    return from_records(records(f.body, board.zdroj, f.encoding), board)
