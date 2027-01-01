"""/admin/ulohy: every scheduled task with its last run, runs asked for by a person, documents put
aside. The takeover of a new configuration by the running processes: tests/test_prevzeti.py."""

import json
import re
from datetime import timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from petka import db
from petka.beh import pozadavky, scheduler
from petka.spolecne import cas
from petka.web import relace
from petka.web.app import app

TOKEN = "tajne-heslo-pro-testy"


@pytest.fixture
def c(monkeypatch):
    try:
        with db.pool().connection(timeout=5) as conn:
            conn.execute("DELETE FROM beh_pozadavky")
            conn.execute("DELETE FROM beh WHERE uloha IN ('doprava', 'hlidac', 'deska')")
    except psycopg.OperationalError:
        pytest.skip("no local database")
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(relace, "pokusy", relace.Pokusy())
    c = TestClient(app)
    assert c.post("/admin/prihlaseni", data={"heslo": TOKEN, "jmeno": "Jana"}, follow_redirects=False).status_code == 303
    return c


def beh(uloha, pred=timedelta(minutes=5), ok=True, **kw):
    t = cas.ted() - pred
    with db.pool().connection() as conn:
        conn.execute("INSERT INTO beh (uloha, zacatek, konec, ok, souhrn, polozky, chyby) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (uloha, t, t + timedelta(seconds=9), ok, kw.get("souhrn", ""), json.dumps(kw.get("polozky", [])),
                      json.dumps(kw.get("chyby", []))))


def claim(names):
    with db.connect() as conn:
        return pozadavky.prevzit(conn, names)


def test_every_scheduled_task_is_on_the_page(c):
    beh("doprava", ok=False, souhrn="selhalo", chyby=["zdroj <b>neodpověděl</b>"], polozky=[{"text": "podívej se", "url": "/x"}])
    page = c.get("/admin/ulohy").text
    assert set(re.findall(r'<tr id="([^"]+)"', page)) == {i.name for i in scheduler.plan(hlidac=False)}      # trials too
    row = page.split('<tr id="doprava"')[1].split("</tr>")[0]
    assert "Chyba" in row and "zdroj &lt;b&gt;neodpověděl" in row and '<a href="/x">podívej se</a>' in row and "9 s" in row
    assert "Plánovač se ještě neozval" in page
    beh("hlidac")
    assert "Plánovač se" not in c.get("/admin/ulohy").text


def test_a_request_is_started_once(c):
    r = c.post("/admin/ulohy/spustit", data={"uloha": "doprava"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/ulohy?stav=zadano"
    assert "stav=ceka" in c.post("/admin/ulohy/spustit", data={"uloha": "doprava"}, follow_redirects=False).headers["location"]
    assert "Čeká na plánovač" in c.get("/admin/ulohy").text
    assert claim(["deska"]) == []                                    # another scheduler's tasks
    assert claim(["deska", "doprava"]) == ["doprava"] and claim(["doprava"]) == []
    from petka.beh import zivot
    z = zivot.Zivot("doprava", cas.ted(), postup=lambda: {"i": 3, "z": 8, "co": "Hlavní <ulice>"})
    z.start()
    row = c.get("/admin/ulohy").text.split('<tr id="doprava"')[1].split("</tr>")[0]
    assert "Běží" in row and "3 z 8" in row and "Hlavní &lt;ulice&gt;" in row and "Zastavit" in row and "Spustit teď" not in row
    assert c.get("/admin/api/ulohy").json()["bezi"]["doprava"]["postup"] == "3 z 8"
    z.konec()
    assert "Zastavit" not in c.get("/admin/ulohy").text


def test_an_old_request_is_void(c):
    pozadavky.pridat("doprava")
    with db.pool().connection() as conn:
        conn.execute("UPDATE beh_pozadavky SET vytvoreno = now() - interval '2 hours'")
    assert claim(["doprava"]) == []
    assert pozadavky.pridat("doprava") and claim(["doprava"]) == ["doprava"]


def test_only_known_tasks_from_this_site_by_a_signed_in_person(c):
    assert c.post("/admin/ulohy/spustit", data={"uloha": "rm"}).status_code == 404
    assert c.post("/admin/ulohy/spustit", data={"uloha": "doprava"}, headers={"origin": "https://evil.example"}).status_code == 403
    other = TestClient(app)
    for path in ("spustit", "uvolnit", "zastavit", "prepnout"):
        r = other.post(f"/admin/ulohy/{path}", data={"uloha": "doprava", "klic": "x", "zapnout": "false"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/admin/prihlaseni?kam=/admin/ulohy"
    assert claim(["doprava"]) == []


def test_a_document_put_aside_can_be_released(c, tmp_path, monkeypatch):
    from petka.usneseni import jobs, store
    monkeypatch.setattr(store, "DATA", tmp_path)
    (tmp_path / "text").mkdir()
    (tmp_path / "text" / "zmo-1.txt").write_text("zápis")
    key = f"zmo-1:{store.text_sha('zmo-1')}"
    jobs._save_attempts({key: 2, "zmo-2:scan": 1, "zmo-1:starsi-verze": 2})
    assert [o["klic"] for o in jobs.odlozene()] == [key]              # not one with a try left, nor an old version
    page = c.get("/admin/ulohy").text
    assert key in page and "zmo-2" not in page
    r = c.post("/admin/ulohy/uvolnit", data={"klic": key}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy?stav=uvolneno" and jobs.odlozene() == []
    assert set(jobs._attempts()) == {"zmo-2:scan", "zmo-1:starsi-verze"}
    assert "stav=neni" in c.post("/admin/ulohy/uvolnit", data={"klic": key}, follow_redirects=False).headers["location"]


@pytest.fixture
def cfg_file(tmp_path, monkeypatch):
    from petka import config
    p = tmp_path / "portal.yaml"
    p.write_bytes(config.path().read_bytes())
    monkeypatch.setenv("PETKA_CONFIG", str(p))
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    return p


def test_a_task_is_paused_and_switched_on_again(c, cfg_file):
    from petka import config
    pozadavky.navazat("mista", timedelta(hours=1))
    assert "Naváže sama" in c.get("/admin/ulohy").text
    r = c.post("/admin/ulohy/prepnout", data={"uloha": "mista", "zapnout": "false"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy?stav=pozastaveno"
    assert config.load().ulohy["mista"].zapnuto is False and len(list((cfg_file.parent / "historie").glob("*.yaml"))) == 1
    page = c.get("/admin/ulohy").text
    row = page.split('<tr id="mista"')[1].split("</tr>")[0]
    assert "Pozastavená" in row and "Zapnout" in row and "Spustit teď" not in row and "Naváže sama" not in page
    assert c.post("/admin/ulohy/spustit", data={"uloha": "mista"}).status_code == 404
    c.post("/admin/ulohy/prepnout", data={"uloha": "mista", "zapnout": "true"})
    assert config.load().ulohy["mista"].zapnuto is True
    assert "Spustit teď" in c.get("/admin/ulohy").text.split('<tr id="mista"')[1].split("</tr>")[0]
    assert c.post("/admin/ulohy/prepnout", data={"uloha": "rm", "zapnout": "false"}).status_code == 404


def test_how_often_a_backup_is_made(c, cfg_file):
    from petka import config
    page = c.get("/admin/zalohy").text
    assert '<option value="30 2 * * *" selected>' in page and "Příští sama" in page
    r = c.post("/admin/zalohy/rozvrh", data={"jak": "30 2 * * 0"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/zalohy?stav=rozvrh" and config.load().ulohy["zaloha"].rozvrh == "30 2 * * 0"
    page = c.get("/admin/zalohy?stav=rozvrh").text
    assert '<option value="30 2 * * 0" selected>' in page and "platí do minuty" in page
    c.post("/admin/zalohy/rozvrh", data={"jak": "vypnuto"})
    page = c.get("/admin/zalohy").text
    assert config.load().ulohy["zaloha"].zapnuto is False and '<option value="vypnuto" selected>' in page and "Pravidelné zálohy jsou vypnuté" in page
    # by hand it still works
    assert "Zálohovat teď" in page and c.post("/admin/ulohy/spustit", data={"uloha": "zaloha", "odkud": "zalohy"}, follow_redirects=False).status_code == 303
    c.post("/admin/zalohy/rozvrh", data={"jak": "30 2 * * *"})
    u = config.load().ulohy["zaloha"]
    assert u.zapnuto and u.rozvrh == "30 2 * * *"
    assert c.post("/admin/zalohy/rozvrh", data={"jak": "* * * * *"}).status_code == 400
    assert c.post("/admin/zalohy/rozvrh", data={"jak": "vypnuto"}, headers={"Origin": "https://cizi.example"}).status_code == 403
    assert config.load().ulohy["zaloha"].zapnuto


def test_a_switched_off_backup_stays_in_the_scheduler_without_a_schedule(monkeypatch):
    from petka import config
    from petka.beh import scheduler, ulohy
    cfg = config.get().model_copy(update={"ulohy": {n: config.Uloha(zapnuto=False) for n in ("zaloha", "mista")}})
    monkeypatch.setattr(config, "get", lambda: cfg)
    monkeypatch.setattr(ulohy, "VYPNUTE_RUCNE", ulohy._rucne_i_vypnute())
    monkeypatch.setattr(ulohy, "ULOHY", ulohy._build())
    items = {i.name: i for i in scheduler.plan()}
    assert items["zaloha"].rozvrh is None and "mista" not in items


def test_when_a_task_runs_is_set_on_its_page(c, cfg_file):
    from petka import config
    page = c.get("/admin/ulohy/mista").text
    assert "Spouští se denně ve 4:40" in page and "Vrátit výchozí" not in page and "denně ve 4:40" in c.get("/admin/ulohy").text
    r = c.post("/admin/ulohy/rozvrh", data={"uloha": "mista", "jak": "tyden", "den_t": "3", "casy": "4:10", "cron": "nesmysl"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy/mista?stav=rozvrh" and config.load().ulohy["mista"].rozvrh == "10 4 * * 3"
    page = c.get("/admin/ulohy/mista?stav=rozvrh").text
    assert "každý týden ve středu ve 4:10" in page and "platí do minuty" in page and "Vrátit výchozí: denně ve 4:40" in page
    # the scheduler takes it over by itself: nobody is asked to restart the web, another change is another matter
    from petka.web import prehled
    assert config.otisk() != config.otisk_behu() and not prehled._nepouzita()
    puvodni = cfg_file.read_bytes()
    cfg_file.write_bytes(puvodni.replace(b"\nportal:\n", b"\nportal:\n  kontakt: a@b.cz\n", 1).replace(b'  kontakt: ""', b"", 1))
    zmeneno = prehled._nepouzita()
    cfg_file.write_bytes(puvodni)
    assert zmeneno
    # a mistake: nothing is saved, the form keeps what was written
    r = c.post("/admin/ulohy/rozvrh", data={"uloha": "mista", "jak": "den", "casy": "kolem poledne"})
    assert r.status_code == 400 and "není čas" in r.text and "kolem poledne" in r.text and config.load().ulohy["mista"].rozvrh == "10 4 * * 3"
    # saving switches a paused task on, „výchozí“ goes back
    c.post("/admin/ulohy/prepnout", data={"uloha": "mista", "zapnout": "false"})
    assert "se úloha zase zapne" in c.get("/admin/ulohy/mista").text
    c.post("/admin/ulohy/rozvrh", data={"uloha": "mista", "jak": "den", "casy": "x", "vychozi": "1"})
    u = config.load().ulohy["mista"]
    assert u.zapnuto and u.rozvrh == "40 4 * * *"
    assert c.post("/admin/ulohy/rozvrh", data={"uloha": "rm", "jak": "den"}).status_code == 404
    assert c.post("/admin/ulohy/rozvrh", data={"uloha": "model-zkouska", "jak": "den"}).status_code == 404       # only on request
    assert 'data-rozvrh' not in c.get("/admin/ulohy/model-zkouska").text


def test_the_schedule_of_a_source_is_changed_too(c, cfg_file):
    from petka import config
    zdroj = ('zdroje:\n  - {id: zpravy, nazev: Zprávy, druh: zprava, rozvrh: "5 * * * *", stahovani: {url: "https://mesto.cz/rss", format: rss}, '
             'mapovani: {klic: guid, titulek: title}}\n')
    cfg_file.write_text(cfg_file.read_text().replace("\nzdroje:\n", "\n" + zdroj, 1))
    assert "každou hodinu v :05" in c.get("/admin/ulohy").text
    c.post("/admin/ulohy/rozvrh", data={"uloha": "zdroj-zpravy", "jak": "hodina", "minuta": "20", "od": "6", "do": "22"})
    assert config.load().ulohy["zdroj-zpravy"].rozvrh == "20 6-22 * * *" and config.load().zdroje[0].rozvrh == "5 * * * *"      # the source keeps its own
    page = c.get("/admin/ulohy/zdroj-zpravy").text
    assert "od 6 do 22 h" in page and "Vrátit výchozí: každou hodinu v :05" in page


def test_the_log_of_a_run_and_stopping_it(c, monkeypatch):
    import logging

    from petka.beh import zivot
    monkeypatch.setattr(zivot, "TEP", 999)                   # the run is this very process: it must not stop itself
    logging.getLogger().setLevel(logging.INFO)
    assert "Zatím žádný" in c.get("/admin/ulohy/doprava").text
    z = zivot.Zivot("doprava", cas.ted())
    z.start()
    logging.getLogger("x").info("stahuji <b>uzavírky</b>")
    nazev = zivot.logy("doprava")[0]["nazev"]
    page = c.get("/admin/ulohy/doprava").text
    assert "stahuji &lt;b&gt;uzavírky" in page and "Zastavit" in page
    assert "stahuji" in c.get(f"/admin/api/ulohy?uloha=doprava&zaznam={nazev}").json()["text"]
    r = c.post("/admin/ulohy/zastavit", data={"uloha": "doprava", "odkud": "uloha"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/ulohy/doprava?stav=zastavuje" and "Zastavuje se" in c.get("/admin/ulohy/doprava").text
    z.konec()
    r = c.get(f"/admin/ulohy/doprava/zaznam/{nazev}")
    assert "stahuji" in r.text and "attachment" in r.headers["content-disposition"]
    assert c.get("/admin/ulohy/doprava/zaznam/stav.json").status_code == 404 and c.get("/admin/ulohy/neni").status_code == 404
    other = TestClient(app)
    assert other.get("/admin/api/ulohy").status_code == 401
    r = other.get(f"/admin/ulohy/doprava/zaznam/{nazev}", follow_redirects=False)
    assert r.status_code == 303 and "stahuji" not in r.text


def test_the_model_is_named_without_its_key_and_an_outage_is_said(c, monkeypatch):
    from petka.beh import zivot
    assert "Není nastavený" in c.get("/admin/ulohy").text or "ANTHROPIC_API_KEY" in __import__("os").environ
    for k, v in {"LLM_BACKEND": "gemini", "LLM_MODEL": "model-maly", "LLM_REVIEW_MODEL": "model-velky", "LLM_API_KEY": "tajny-klic-123"}.items():
        monkeypatch.setenv(k, v)
    zivot.model_nejede("došel kredit, nebo není nastavené placení")
    page = c.get("/admin/ulohy").text
    assert "model-maly" in page and "model-velky" in page and "došel kredit" in page and "tajny-klic" not in page
    zivot.model_jede()
    assert "došel kredit" not in c.get("/admin/ulohy").text


def test_backups_are_for_the_signed_in(c, tmp_path):
    from petka import zaloha
    zaloha.SLOZKA.mkdir(parents=True)
    (zaloha.SLOZKA / "zaloha-20261225-023000.tar.gz").write_bytes(b"zaloha")
    page = c.get("/admin/zalohy").text
    assert "25. 12. 02:30" in page and "Zálohovat teď" in page
    assert c.get("/admin/zalohy/zaloha-20261225-023000.tar.gz").content == b"zaloha"
    assert c.get("/admin/zalohy/portal.yaml").status_code == 404
    r = TestClient(app).get("/admin/zalohy/zaloha-20261225-023000.tar.gz", follow_redirects=False)
    assert r.status_code == 303 and r.content != b"zaloha"
    r = c.post("/admin/ulohy/spustit", data={"uloha": "zaloha", "odkud": "zalohy"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/zalohy?stav=zadano" and claim(["zaloha"]) == ["zaloha"]


def test_backups_are_deleted_after_a_question(c):
    from petka import zaloha
    zaloha.SLOZKA.mkdir(parents=True)
    nazvy = [f"zaloha-202612{d}-023000.tar.gz" for d in (25, 26, 27)]
    for n in nazvy:
        (zaloha.SLOZKA / n).write_bytes(b"z" * 2_500_000)
    je = lambda: sorted(f.name for f in zaloha.SLOZKA.iterdir())                                          # noqa: E731
    page = c.get("/admin/zalohy").text
    assert page.count('type="checkbox" name="nazev"') == 3 and "2,5 MB" in page and "Volné místo na disku" in page
    assert c.post("/admin/zalohy/smazat", follow_redirects=False).headers["location"] == "/admin/zalohy?stav=nic-nevybrano"
    page = c.post("/admin/zalohy/smazat", data={"nazev": nazvy[:2]}).text
    assert "Opravdu smazat 2 zálohy?" in page and "Uvolní se 5,0 MB" in page and "Zbude 1, nejnovější z 27. 12." in page and je() == nazvy          # only a question
    assert "Na serveru nezbude žádná záloha" in c.post("/admin/zalohy/smazat", data={"nazev": nazvy}).text
    assert c.post("/admin/zalohy/smazat", data={"nazev": nazvy[0], "potvrzeno": "1"}, headers={"Origin": "https://cizi.example"}).status_code == 403
    assert TestClient(app).post("/admin/zalohy/smazat", data={"nazev": nazvy[0], "potvrzeno": "1"}, follow_redirects=False).status_code == 303 and je() == nazvy
    r = c.post("/admin/zalohy/smazat", data={"nazev": [*nazvy[:2], "../../portal.yaml"], "potvrzeno": "1"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/zalohy?stav=smazano" and je() == nazvy[2:]


def test_how_many_backups_stay_is_chosen_on_the_page(c, tmp_path, monkeypatch):
    from petka import config
    cesta = tmp_path / "portal.yaml"
    cesta.write_bytes(config.path().read_bytes())
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    monkeypatch.setattr(config, "path", lambda: cesta)
    assert "posledních 7" in c.get("/admin/zalohy").text
    r = c.post("/admin/zalohy/nechat", data={"kolik": "3"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/zalohy?stav=nechat" and config.load(cesta).zalohy.nechat == 3 and "poslední 3" in c.get("/admin/zalohy").text
    assert c.post("/admin/zalohy/nechat", data={"kolik": "0"}).status_code == 400


def test_a_run_that_was_over_between_two_looks_is_noticed(c):
    otisk = lambda u="": c.get(f"/admin/api/ulohy?uloha={u}").json()["otisk"]       # noqa: E731
    prvni, jina = otisk(), otisk("deska")
    assert f'data-otisk="{prvni}"' in c.get("/admin/ulohy").text
    c.post("/admin/ulohy/spustit", data={"uloha": "mista"})
    druhy = otisk()
    claim(["mista"])
    beh("mista")
    assert len({prvni, druhy, otisk()}) == 3 and otisk("deska") == jina
    assert c.get("/admin/api/ulohy?uloha=neni").status_code == 404
