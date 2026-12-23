"""The budget from Monitor státní pokladny: the state's files read right, stored once, shown for a town.

tests/data/rozpocet has the state's own files cut to the rows of Ústí nad Labem (and three others): December
2024 and 2025 in the old format, October 2026 in the new one. EXPECTED is what the Monitor shows for them
(https://monitor.statnipokladna.gov.cz/api/rozpocet?obdobi=2412&ic=00081531, 23. 12. 2026)."""

import datetime as dt
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx
import pytest

from petka import config
from petka.rozpocet import monitor, section

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data" / "rozpocet"
USTI = "00081531"
EXPECTED = {   # (příjmy, výdaje) schválený, po změnách, skutečnost
    "2024_12": ((2648041000.0, 3232747756.69, 3241648654.44), (3409845650.0, 4085967703.69, 3254641515.71)),
    "2025_12": ((2925621500.0, 3480590142.1, 3539487942.95), (3555769100.0, 4428714302.1, 3539584121.12)),
    "2026_10": ((3303546200.0, 3784853635.0, 3338328445.78), (4347004265.0, 5086230510.0, 3363703610.88)),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_totals_match_the_monitor(name):
    d = monitor.parse(DATA / f"{name}.zip", USTI)
    for kind, want in zip(("prijmy", "vydaje"), EXPECTED[name]):
        assert d["totals"][kind] == pytest.approx(want, abs=0.01)
        lines = [x for x in d["lines"] if (x["pol"] < "5") == (kind == "prijmy")]
        assert sum(x["actual"] for x in lines) == pytest.approx(want[2], abs=0.01)
    assert d["totals"]["konsolidace"][2] > d["totals"]["vydaje"][2]              # what it would add without the filter
    assert not {x["pol"] for x in d["lines"]} & monitor.KONSOLIDACE and not any(x["pol"][0] == "8" for x in d["lines"])
    assert len({(x["par"], x["pol"]) for x in d["lines"]}) == len(d["lines"]) > 500


def test_a_town_not_in_the_file_is_none():
    assert monitor.parse(DATA / "2025_12.zip", "99999999") is None


def test_a_changed_format_or_wrong_sum_is_an_error(tmp_path):
    with zipfile.ZipFile(DATA / "2025_12.zip") as z:
        files = {n: z.read(n).decode() for n in z.namelist()}
    a, b = sorted(files)

    def pack(**change):
        with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
            for n, text in {**files, **change}.items():
                z.writestr(n, text)
        return tmp_path / "x.zip"
    with pytest.raises(RuntimeError, match="chybí sloupce ZU_ROZKZ"):
        monitor.parse(pack(**{a: files[a].replace("ZU_ROZKZ", "ZU_JINY")}), USTI)
    with pytest.raises(RuntimeError, match="nesedí s rekapitulací"):
        monitor.parse(pack(**{b: files[b].replace("3539584121.12", "4539584121.12")}), USTI)


def test_the_axis_of_a_big_town_is_readable():
    from petka.rozpocet import queries as q
    for top in (40_000, 61_000, 990_000, 5_000_000, 90_000_000):
        _, axis = q.group({"2212": (top, 0, "Silnice")}, {"2212": (top / 2, 0, "Silnice")}, "zmena")
        assert 3 <= len(axis["ticks"]) <= 8, top


def test_amounts_and_addresses():
    assert [monitor._amount(x) for x in ("353000000.00 ", "96178.17-", "")] == [353000000.0, -96178.17, 0.0]
    assert monitor.file_url(2025, 12).endswith("/FinM/2025_12_Data_CSUIS_FINM.zip")
    assert monitor.file_url(2026, 3).endswith("/FinM2026/2026_03_Data_CSUIS_FINM2026.zip")
    assert monitor.month_end(2024, 2) == dt.date(2024, 2, 29) and monitor.month_end(2025, 12) == dt.date(2025, 12, 31)


def test_which_years_are_looked_at():
    today = dt.date(2026, 12, 23)
    done = {y: {"as_of": dt.date(y, 12, 31), "checked": dt.date(2026, 12, 22)} for y in range(2019, 2026)}
    assert monitor.due(today, {}) == list(range(2019, 2027))                      # the default: eight years
    assert monitor.due(today, done) == [2026]
    assert monitor.due(today, done | {2025: {"as_of": dt.date(2025, 11, 30), "checked": today}}) == [2025, 2026]
    assert monitor.due(dt.date(2026, 5, 1), done | {2025: {"as_of": dt.date(2025, 12, 31), "checked": dt.date(2026, 4, 1)}}) == [2025, 2026]


def test_the_newest_published_file():
    out = {(2026, 9): "a", (2026, 10): "b", (2026, 6): "c"}

    def head(r):
        y, m = map(int, re.search(r"/(\d{4})_(\d\d)_", str(r.url)).groups())
        return httpx.Response(200, headers={"etag": out[y, m]}) if (y, m) in out else httpx.Response(404)
    with httpx.Client(transport=httpx.MockTransport(head)) as c:
        assert monitor.newest(c, 2026, dt.date(2026, 12, 23)) == [(10, "b"), (9, "a"), (6, "c")]
        assert monitor.newest(c, 2027, dt.date(2027, 1, 5)) == []


def test_adapter_from_the_configuration():
    base = config.get()
    with_ = lambda **s: base.model_copy(update={"sekce": {**base.sekce, "rozpocet": config.Sekce(**s)}})
    assert section.adapter(base) == "gordic" and section.problems(base) == []
    assert section.adapter(with_()) == "monitor" and section.problems(with_()) == []
    usti = config.load(ROOT / "config" / "priklady" / "usti.yaml")
    assert section.adapter(usti) == "monitor" and section.problems(usti) == []
    assert "Pardubic" in section.problems(usti.model_copy(update={"sekce": {"rozpocet": config.Sekce(adapter="gordic")}}))[0]
    obec = usti.uzemi.obec.model_copy(update={"ico": None})
    without = usti.model_copy(update={"uzemi": usti.uzemi.model_copy(update={"obec": obec})})
    assert "IČO" in section.problems(without)[0]
    from petka.sections import config_errors
    assert config_errors(with_(adapter="excel"))[0][0] == "sekce.rozpocet.adapter"


PAGES = """
import datetime as dt, json, re, sys
from pathlib import Path
import httpx, psycopg
from petka import db
try:
    psycopg.connect(db.URL, connect_timeout=2).close()
except psycopg.OperationalError:
    print("null"); raise SystemExit
db.migrate()
with db.connect() as c:
    c.execute("DELETE FROM budget_years WHERE unit = 'obec'"); c.execute("DELETE FROM budget_lines WHERE unit = 'obec'"); c.commit()
from fastapi.testclient import TestClient
from petka.rozpocet import monitor
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
empty = t.get("/finance/rozpocet")
data, calls = Path(sys.argv[1]), []
def serve(r):
    name = re.search(r"/(\\d{4}_\\d\\d)_", str(r.url))[1]
    f = data / f"{name}.zip"
    calls.append((r.method, name))
    return httpx.Response(200, headers={"etag": name}, content=f.read_bytes() if r.method == "GET" else b"") if f.exists() else httpx.Response(404)
http = lambda **kw: httpx.Client(transport=httpx.MockTransport(serve))
run = lambda: monitor.update([2024, 2025, 2026], today=dt.date(2026, 12, 23), http=http)
first, n = run(), sum(m == "GET" for m, _ in calls)
second = run()
pages = {u: (r.status_code, r.text) for u in ["", "?rok=2024", "/vydaje", "/vydaje?rok=2025&pohled=zmena", "/vydaje?pohled=vyvoj&mira=podil",
         "/prijmy", "/prijmy?rok=2025&pohled=zmena", "/vydaje/3412?rok=2025", "/vydaje/9999", "/nahled/x"] for r in [t.get("/finance/rozpocet" + u)]}
api = t.get("/api/v1/rozpocet?rok=2025").json()
print(json.dumps({"empty": [empty.status_code, empty.text], "first": first, "second": second, "gets": [n, sum(m == "GET" for m, _ in calls)],
                  "pages": pages, "api": api, "api_missing": t.get("/api/v1/rozpocet?rok=1999").status_code,
                  "sitemap": t.get("/sitemap.xml").text.count("/finance/rozpocet/vydaje/")}))
db.close()
"""


def test_pages_of_a_town():
    env = {**os.environ, "PETKA_CONFIG": str(ROOT / "config" / "priklady" / "usti.yaml"), "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", PAGES, str(DATA)], env=env, capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert out.returncode == 0, out.stderr[-3000:]
    r = json.loads(out.stdout.strip().splitlines()[-1])
    if r is None:
        pytest.skip("no local database")
    assert r["empty"][0] == 200 and "ještě nestáhl" in r["empty"][1]
    assert r["first"]["failures"] == [] and [y["as_of"] for y in r["first"]["obec"].values()] == ["2024-12-31", "2025-12-31", "2026-10-31"]
    assert not any(y["changed"] for y in r["second"]["obec"].values()) and r["gets"] == [3, 3]       # unchanged: no download
    pages = {u: (s, text.replace("\u00a0", " ")) for u, (s, text) in r["pages"].items()}
    assert {u: s for u, (s, _) in pages.items() if s != 200} == {"/vydaje/9999": 404, "/nahled/x": 404}
    for u, (_status, text) in pages.items():
        main = re.sub(r"<[^>]+>", " ", text)
        assert not re.search(r"Pardubic|Pětk|GORDIC|ekonomického odboru|kapitol", main), u
    assert "3 363,7" in pages[""][1] and "Stav ke dni 31. 10. 2026" in pages[""][1]
    assert "3 254,6" in pages["?rok=2024"][1] and "je uzavřený" in pages["?rok=2024"][1]
    assert "Sportoviště" in pages["/vydaje/3412?rok=2025"][1] and "Příspěvky spolkům" in pages["/vydaje/3412?rok=2025"][1]
    api = r["api"]
    assert api["vydaje"]["skutecnost"] == 3539584121.12 and api["stav_ke_dni"] == "2025-12-31"
    assert round(sum(x["skutecnost"] for x in api["polozky"] if x["druh"] == "prijem"), 2) == api["prijmy"]["skutecnost"] == 3539487942.95
    assert r["api_missing"] == 404 and r["sitemap"] > 100
