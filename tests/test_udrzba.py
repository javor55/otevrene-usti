"""Things that keep a deployment running: the schema's migrations, the embedding model's size, how the
jobs introduce themselves, the pages of a portal that has no data yet or shows one obvod of a town."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from petka import config, db

ROOT = Path(__file__).resolve().parents[1]
GONE = ("citizen_reports", "citizen_report_obvody", "citizen_report_photos", "citizen_report_statuses",
        "cleaning_dates", "cleaning_places", "cleaning_sources", "parkovani_builds", "parkovani_history",
        "parkovani_lots", "parkovani_now", "parkovani_state")


@pytest.fixture
def schema(request):
    """An empty schema of its own beside the tests'; its address for DATABASE_URL."""
    name = "petka_" + re.sub(r"\W", "_", request.node.name)[:40]
    try:
        conn = psycopg.connect(db.URL, autocommit=True, connect_timeout=2)
    except psycopg.OperationalError:
        pytest.skip("no local database")
    with conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {name} CASCADE")
        conn.execute(f"CREATE SCHEMA {name}")
        yield db.URL.replace("petka_test", name)
        conn.execute(f"DROP SCHEMA {name} CASCADE")


def _tables(url: str) -> set[str]:
    with psycopg.connect(url) as c:
        return {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")}


def test_two_processes_migrate_at_once(schema):
    """The web and a job started together after an update: both succeed, everything is applied once."""
    run = [subprocess.Popen([sys.executable, "-c", "from petka import db; db.migrate()"], cwd=ROOT, text=True,
                            env={**os.environ, "DATABASE_URL": schema}, stderr=subprocess.PIPE) for _ in range(3)]
    for p in run:
        _, err = p.communicate(timeout=60)
        assert p.returncode == 0, err[-2000:]
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == len(list(db.MIGRATIONS.glob("*.sql")))
    assert not _tables(schema) & set(GONE)


def test_tables_of_removed_sections_go_only_when_empty(schema, monkeypatch, caplog):
    monkeypatch.setattr(db, "URL", schema)
    db.migrate()
    with psycopg.connect(schema, autocommit=True) as c:         # as before migration 033, with one place in it
        for f in ("009_podnety", "010_podnety_notes", "013_podnety_text", "016_podnety_obvody", "017_podnety_photos",
                  "011_cisteni", "021_parkovani"):
            c.execute((db.MIGRATIONS / f"{f}.sql").read_text())
        assert set(GONE) <= _tables(schema)
        c.execute("INSERT INTO cleaning_places (key, texts, pattern, status) VALUES ('a', '{A}', 'street', 'auto')")
        c.execute("INSERT INTO cleaning_dates (place_key, date, source_row) VALUES ('a', '2026-01-01', 1)")
        c.execute("DELETE FROM schema_migrations WHERE name LIKE '033%'")
    caplog.clear()
    db.migrate()
    assert _tables(schema) & set(GONE) == {"cleaning_places", "cleaning_dates"}
    assert sum("obsahuje data, zůstává" in r.message for r in caplog.records) == 2


def test_embeddings_of_another_size_are_refused_and_search_goes_on(monkeypatch):
    from petka.usneseni import embed
    size = 768

    def post(url, json, timeout):
        return embed.httpx.Response(200, request=embed.httpx.Request("POST", url),
                                    json={"data": [{"index": i, "embedding": [0.1] * size} for i, _ in enumerate(json["input"])]})
    monkeypatch.setattr(embed, "URL", "http://embed")
    monkeypatch.setattr(embed, "MODEL", "jiny-model")
    monkeypatch.setattr(embed.httpx, "post", post)
    embed._query_vector.cache_clear()
    with pytest.raises(embed.WrongModel, match="jiny-model vrací vektory o 768 rozměrech, databáze je má o 1024"):
        embed.embed_documents(["text"])
    assert embed.embed_query("chodník") is None          # search answers from full text
    size = 1024
    assert len(embed.embed_query("chodník")) == 1024
    embed._query_vector.cache_clear()


def test_every_job_introduces_itself_the_same_way():
    from petka.mista import osm
    from petka.rozpocet import monitor, source as gordic
    from petka.uredni_deska import source as deska
    from petka.usneseni import scrape
    ua = config.user_agent()
    assert ua == f"otevrene-mesto/1 (+{config.get().portal.url})"
    assert {scrape.UA, osm.USER_AGENT, monitor.HEADERS["User-Agent"], gordic.HEADERS["User-Agent"], deska.HEADERS["User-Agent"]} == {ua}
    assert "config.user_agent()" in (ROOT / "src/petka/zdroje/jobs.py").read_text(encoding="utf-8")


def test_the_command_and_its_older_names():
    import tomllib
    s = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert set(s) == {"otevrene-mesto", "petka", "usneseni"} and set(s.values()) == {"petka.cli:main"}


PORTAL = """
import atexit, json, re, sys
from pathlib import Path
from petka import config, db
db.migrate(); atexit.register(db.close)
from fastapi.testclient import TestClient
from petka.usneseni import store
from petka.web.app import app
t = TestClient(app, raise_server_exceptions=False)
out = {}
page = t.get("/data").text
links = sorted({u.split("#")[0] for u in re.findall(r'href="(/[^"]*)"', page)} - {""})
out["empty"] = {"links": len(links), "bad": {u: r.status_code for u in links for r in [t.get(u)] if r.status_code >= 400}, "page": page,
                "home": t.get("/radnice/usneseni").text, "uzavirky": t.get("/verejny-prostor/uzavirky").text, "prehled": t.get("/prehled").text, "deska": t.get("/radnice/uredni-deska").text}
with db.connect() as c:
    for i, (organ, body, date) in enumerate([("zm", "zmo", "2015-03-02"), ("zmo-strekov", "zmo", "2022-11-01"), ("rmo-strekov", "rmo", "2026-05-04")]):
        c.execute("INSERT INTO meetings (id, body, organ, term, number, kind, date, source_url, source_title, status) "
                  "VALUES (%s, %s, %s, '2022', 1, 'radne', %s, 'u', 't', 'ok')", (f"m{i}", body, organ, date))
        c.execute("INSERT INTO resolutions (uid, number, meeting_id, body, organ, date, seq, text, status, title) "
                  "VALUES (%s, %s, %s, %s, %s, %s, 1, 'Schvaluje opravu chodníku', 'prijato', %s)",
                  (f"r{i}", f"{i}/26", f"m{i}", body, organ, date, f"Chodník {organ}"))
    from petka.usneseni.jobs import _tsv_sql
    c.execute(f"UPDATE resolutions SET tsv = {_tsv_sql()}")
    c.commit()
d = store.DATA / "opendata"; d.mkdir(parents=True)
(d / "resolutions.csv").write_text("x" * 2500); (d / "votes.csv").write_text("uid"); (d / "datapackage.json").write_text("{}")
out["data"] = t.get("/data").text
get = lambda u: t.get("/radnice/usneseni" + u).text
out["pages"] = {u: get(u) for u in ("", "?organ=vse", "?q=chodník", "?q=chodník&organ=vse", "?organ=zm", "?organ=rmo", "/jednani", "/jednani?organ=vse")}
out["api"] = t.get("/api/v1/usneseni/resolutions").json()
out["errors"] = [[r.status_code, r.headers["content-type"], r.text] for r in (t.get("/novinky?obvod=xx"), t.get("/api/v1/mista?obvod=xx"), t.get("/radnice/usneseni?rezim=x"))]
print(json.dumps(out))
"""


@pytest.fixture
def portal(schema, tmp_path):
    def run(change=lambda s: s) -> dict:
        p = tmp_path / "portal.yaml"
        p.write_text(change((ROOT / "config/priklady/usti.yaml").read_text(encoding="utf-8")), encoding="utf-8")
        out = subprocess.run([sys.executable, "-c", PORTAL], capture_output=True, text=True, cwd=ROOT, timeout=120,
                             env={**os.environ, "PETKA_CONFIG": str(p), "DATABASE_URL": schema, "DATA_DIR": str(tmp_path / "data"), "PYTHONUTF8": "1"})
        assert out.returncode == 0, out.stderr[-3000:]
        return json.loads(out.stdout.strip().splitlines()[-1])
    return run


def _found(page: str) -> set[str]:
    return set(re.findall(r"Chodník ([a-z-]+)", re.sub(r"</?mark>", "", page)))


def _years(page: str) -> list[str]:
    return re.findall(r'<option value="(\d{4})"', page)


def test_portal_of_a_town_without_data_and_after(portal):
    r = portal()
    e = r["empty"]
    assert e["bad"] == {} and e["links"] > 5
    assert "Data připravujeme" in e["page"] and not re.search(r"(?<!-)None", re.sub(r"<[^>]+>", " ", e["page"]))
    assert len(_years(e["home"])) == 1 and "Zatím tu není žádné usnesení" in e["home"]
    assert "hlasoval" not in re.sub(r"<[^>]+>", " ", e["home"].split("<main", 1)[1])     # this town publishes no votes
    # data that never came are not „nothing goes on“
    assert "se ještě nestáhla" in e["uzavirky"] and "žádná uzavírka neplatí" not in e["uzavirky"]
    assert "První zápisy se teprve zpracovávají" in e["prehled"] and "0 usnesení" not in e["prehled"]
    # no model, no cards: no view of them is offered
    assert "Polidštěné" not in e["deska"] and "přepis do běžné řeči zatím žádné nemá" in e["deska"]
    # an export: only the files there are, with size; no votes, so no votes table although its file exists
    assert 'data/resolutions.csv">CSV</a> <span class="muted">2 kB</span>' in r["data"]
    assert "resolutions.json" not in r["data"] and "votes.csv" not in r["data"]
    # the whole town: every organ, no offer of more; years from the first meeting to the last
    p = r["pages"]
    assert _found(p[""]) == {"zm", "zmo-strekov", "rmo-strekov"} and "organ=vse" not in p[""]
    assert _years(p[""]) == [str(y) for y in range(2026, 2014, -1)]
    page, api, wrong = r["errors"]
    assert page[0] == 422 and page[1].startswith("text/html") and "Neznámý obvod: xx" in page[2]
    assert api[0] == 422 and api[1] == "application/json"
    assert wrong[0] in (200, 422) and wrong[1].startswith("text/html")


def test_web_of_one_obvod_starts_with_its_own_resolutions(portal):
    r = portal(lambda s: s.replace("- {jednotka: usti, domeny", "- {jednotka: strekov, domeny"))
    p = r["pages"]
    own = {"zmo-strekov", "rmo-strekov"}
    assert _found(p[""]) == _found(p["?q=chodník"]) == own
    assert 'organ=vse">Hledat i v usneseních města a ostatních obvodů</a>' in p[""] and "q=chodn%C3%ADk&organ=vse" in p["?q=chodník"].replace("&amp;", "&")
    assert _found(p["?organ=vse"]) == _found(p["?q=chodník&organ=vse"]) == own | {"zm"}
    assert _found(p["?organ=zm"]) == {"zm"} and _found(p["?organ=rmo"]) == {"rmo-strekov"}
    assert p["/jednani"].count("/jednani/m") == 2 and p["/jednani?organ=vse"].count("/jednani/m") == 3
    assert len(r["api"]["results"]) == 3                       # the API has no default restriction
