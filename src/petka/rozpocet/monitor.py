"""The budget of any Czech town from Monitor státní pokladny (Ministerstvo financí): the statement
FIN 2-12 M, which every town sends to the state, as open data for the whole country at once:

    https://monitor.statnipokladna.gov.cz/data/extrakty/csv/FinM/2025_12_Data_CSUIS_FINM.zip       (up to 2025)
    https://monitor.statnipokladna.gov.cz/data/extrakty/csv/FinM2026/2026_10_Data_CSUIS_FINM2026.zip  (since 2026)

One file has the state of the year at the end of a month; December is the whole year. About 24 MB
zipped, so a file is downloaded only when its ETag changed, and only the rows of the town's IČO are
kept. Configuration: `sekce.rozpocet: {adapter: monitor, od: 2018}`, the IČO is `uzemi.obec.ico`
(or `sekce.rozpocet.ico`).

A row is paragraf (what for) × položka (what kind) with the approved budget, the budget after changes
and the money really paid, in Kč. Two things to know, both checked against the totals the Monitor
itself shows (docs/rozpocet-reserse.md):

- Money moved between the town's own accounts, funds and městské obvody is in the rows twice, once
  out and once in, and is several times the real budget. KONSOLIDACE lists the položky the state
  leaves out; without them the sums match the Monitor to the crown.
- Since 2026 the same table has financing too (položky třídy 8), before it was a table of its own.
"""

import datetime as dt
import logging
import tempfile
import zipfile

import httpx

from .. import config, jobs as runner
from ..jobs import Unit
from ..spolecne import cas
from . import source

log = logging.getLogger(__name__)

SITE = "https://monitor.statnipokladna.gov.cz"
UNIT = "obec"                       # the `unit` of the budget tables: the whole town, its obvody included
YEARS_BACK = 7
KONSOLIDACE = frozenset({"4133", "4134", "4137", "4138", "4139", "4251",                      # in
                         "5342", "5344", "5345", "5347", "5348", "5349", "6362", "6363"})     # out
HEADERS = {"User-Agent": "mestsky-portal/1 (rozpocet obce)"}
TIMEOUT = httpx.Timeout(180, connect=15)
TOLERANCE = 0.001                   # against the statement's own summary, a share of the total


def _settings():
    return config.get().sekce.get("rozpocet") or config.Sekce()


def _extra() -> dict:
    return _settings().model_extra or {}


def ico() -> str | None:
    v = _extra().get("ico") or config.get().uzemi.obec.ico
    return str(v).zfill(8) if v else None


def first_year(today: dt.date) -> int:
    return int(_extra().get("od") or today.year - YEARS_BACK)


def page_url() -> str:
    return f"{SITE}/ucetni-jednotka/{ico()}/prehled"


def file_url(year: int, month: int) -> str:
    new = "2026" if year >= 2026 else ""
    return f"{SITE}/data/extrakty/csv/FinM{new}/{year}_{month:02}_Data_CSUIS_FINM{new}.zip"


def month_end(year: int, month: int) -> dt.date:
    return dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)


# --- the statement --------------------------------------------------------------------------

def _columns(header: str) -> dict[str, int]:
    """{technical name: position} of a header like `<Czech label>ZC_ICO:ZC_ICO;…`. The order and the
    labels change with the years, the part after the colon does not."""
    return {c.rsplit(":", 1)[-1].strip().strip('"'): i for i, c in enumerate(header.strip().split(";"))}


def _amount(s: str) -> float:
    """'761804650.00-' -> -761804650.0 (the minus sign comes last)"""
    s = s.strip()
    return -float(s[:-1]) if s.endswith("-") else float(s or 0)


def _rows(z: zipfile.ZipFile, name: str, who: str) -> list[dict]:
    with z.open(name) as f:
        cols = _columns(next(f).decode("utf-8-sig"))
        missing = {"ZC_ICO", "ZU_ROZSCH", "ZU_ROZPZM", "ZU_ROZKZ"} - set(cols)
        if missing:
            raise RuntimeError(f"{name}: chybí sloupce {', '.join(sorted(missing))}, změnil se formát výkazu")
        mark, i = who.encode(), cols["ZC_ICO"]          # 120 MB: decode only the lines with the IČO in them
        lines = (raw.decode("utf-8").rstrip("\r\n").split(";") for raw in f if mark in raw)
        return [{k: p[j] for k, j in cols.items() if j < len(p)} for p in lines if len(p) > i and p[i] == who]


def parse(path, who: str) -> dict | None:
    """The town's budget from one file: {"lines": [{par, pol, approved, revised, actual}], "totals":
    {prijmy | vydaje | konsolidace: [approved, revised, actual]}} in Kč; None when the town is not in it
    (small towns send the statement only for a quarter)."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        table = next((n for n in names if n.startswith(("FINM201", "FINM01_UJ"))), None)
        if not table:
            raise RuntimeError(f"v souboru není tabulka s rozpočtem (FINM201, FINM01_UJ), jen {', '.join(names)}")
        rows = _rows(z, table, who)
        recap = next((n for n in names if n.startswith("FINM203")), None)
        summary = {r["ZC_POLVYK"]: _amount(r["ZU_ROZKZ"]) for r in _rows(z, recap, who)} if recap and rows else {}
    if not rows:
        return None
    by: dict = {}
    totals = {k: [0.0, 0.0, 0.0] for k in ("prijmy", "vydaje", "konsolidace")}
    for r in rows:
        pol, par = r["ZCMMT_ITM"], r["0FUNC_AREA"]
        if pol[:1] == "8":
            continue
        v = [_amount(r[k]) for k in ("ZU_ROZSCH", "ZU_ROZPZM", "ZU_ROZKZ")]
        kind = "prijmy" if pol[:1] in "1234" else "vydaje"
        if pol in KONSOLIDACE:
            if kind == "vydaje":
                totals["konsolidace"] = [a + b for a, b in zip(totals["konsolidace"], v)]
            continue
        totals[kind] = [a + b for a, b in zip(totals[kind], v)]
        # since 2026 a pair is split further by účelový znak and partner
        by[par, pol] = [a + b for a, b in zip(by.get((par, pol), [0.0] * 3), v)]
    for kind, row in (("prijmy", "4200"), ("vydaje", "4430")):       # „po konsolidaci“, as the town reported it
        if (want := summary.get(row)) and abs(totals[kind][2] - want) > TOLERANCE * abs(want):
            raise RuntimeError(f"{kind} {totals[kind][2]:.0f} Kč nesedí s rekapitulací výkazu {want:.0f} Kč")
    lines = [{"par": par if par.strip("0") else None, "pol": pol, "approved": v[0], "revised": v[1], "actual": v[2]}
             for (par, pol), v in sorted(by.items()) if any(v)]
    return {"lines": lines, "totals": totals}


# --- download and store ---------------------------------------------------------------------

def _etag(client, url: str) -> str | None:
    """The file's version, None when it isn't published."""
    r = client.head(url)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.headers.get("etag") or r.headers.get("content-length") or "?"


def newest(client, year: int, today: dt.date) -> list[tuple[int, str]]:
    """[(month, etag)] of the year's published files, the newest first: only as many as needed (a town
    missing in a month is in the last month of a quarter). A month is out some weeks after its end."""
    out = []
    for month in range(12 if year < today.year else today.month - 1, 0, -1):
        if tag := _etag(client, file_url(year, month)):
            out.append((month, tag))
            if len(out) == 3:
                break
    return out


def due(today: dt.date, known: dict[int, dict]) -> list[int]:
    """Years to look at: missing ones, the running one, and a past year until its December file has been
    seen after 30. 6. of the next year (towns correct their statements in spring)."""
    return [y for y in range(first_year(today), today.year + 1)
            if y not in known or y == today.year or known[y]["as_of"] != dt.date(y, 12, 31)
            or known[y]["checked"] <= dt.date(y + 1, 6, 30)]


def store(conn, year: int, as_of: dt.date, etag: str, data: dict) -> None:
    key = (UNIT, year)
    tis = lambda v: [round(x / 1000, 5) for x in v]
    t = data["totals"]
    saldo = [v - p for v, p in zip(t["vydaje"], t["prijmy"])]
    for table in ("budget_totals", "budget_lines"):
        conn.execute(f"DELETE FROM {table} WHERE unit = %s AND year = %s", key)
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO budget_totals VALUES (%s, %s, %s, %s, %s, %s)",
                        [(*key, kind, *tis(v)) for kind, v in (*t.items(), ("financovani", saldo))])
        cur.executemany(
            "INSERT INTO budget_lines VALUES (%s, %s, %s, NULL, %s, %s, %s, %s, %s, %s, %s)",
            [(*key, n, int(x["par"]) if x["par"] else None, source.official("paragraf", x["par"]) or "" if x["par"] else "",
              int(x["pol"]), source.official("polozka", x["pol"]) or "", *tis((x["approved"], x["revised"], x["actual"])))
             for n, x in enumerate(data["lines"], 1)])
    conn.execute(
        """INSERT INTO budget_years (unit, year, as_of, checked_at, changed_at, sha256, zdroj_etag)
           VALUES (%s, %s, %s, now(), now(), '', %s)
           ON CONFLICT (unit, year) DO UPDATE SET as_of = EXCLUDED.as_of, checked_at = now(),
             changed_at = now(), zdroj_etag = EXCLUDED.zdroj_etag""", (*key, as_of, etag))


def _download(client, url: str, f) -> None:
    with client.stream("GET", url) as r:
        r.raise_for_status()
        for chunk in r.iter_bytes(1 << 20):
            f.write(chunk)
    f.flush()


def _unit(year: int, who: str, today: dt.date) -> Unit:
    def run(conn, client) -> dict:
        files = newest(client, year, today)
        if not files:
            return {"changed": False, "stav": "zatím nezveřejněno"}
        etag = files[0][1]
        have = conn.execute("SELECT zdroj_etag FROM budget_years WHERE unit = %s AND year = %s", (UNIT, year)).fetchone()
        if have and have["zdroj_etag"] == etag:
            conn.execute("UPDATE budget_years SET checked_at = now() WHERE unit = %s AND year = %s", (UNIT, year))
            return {"changed": False}
        for month, _ in files:
            with tempfile.NamedTemporaryFile(suffix=".zip") as f:
                _download(client, file_url(year, month), f)
                data = parse(f.name, who)
            if data:
                store(conn, year, month_end(year, month), etag, data)
                return {"changed": True, "as_of": month_end(year, month).isoformat(), "lines": len(data["lines"])}
        if year == today.year:                  # the first quarter isn't out yet
            return {"changed": False, "stav": "obec zatím výkaz neposlala"}
        raise RuntimeError(f"IČO {who} ve výkazech za rok {year} není")
    return Unit((UNIT, year), f"rozpočet {year}", run)


def update(years: list[int] | None = None, today: dt.date | None = None, **fakes) -> dict:
    today, who = today or cas.dnes(), ico()
    if not who:
        raise RuntimeError("chybí IČO obce (uzemi.obec.ico v konfiguraci), rozpočet se podle něj hledá v Monitoru")

    def todo(conn, client):
        known = {r["year"]: r for r in conn.execute(
            "SELECT year, as_of, checked_at::date AS checked FROM budget_years WHERE unit = %s", (UNIT,))}
        for year in years or due(today, known):
            yield _unit(year, who, today)
    return runner.run("rozpocet-update", "rozpočet", todo, logger=log, **fakes,
                      client={"timeout": TIMEOUT, "follow_redirects": True, "headers": HEADERS})
