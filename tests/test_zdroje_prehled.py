"""/zdroje: every source with its exact address, and never a key (petka.zdroje.prehled)."""

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from petka import config
from petka.spolecne import cas
from petka.usneseni import store
from petka.web.app import app
from petka.zdroje import prehled

ROOT = config.ROOT


@pytest.mark.parametrize("rozvrh, slovy", [
    ("7 6-22 * * *", "každou hodinu od 6 do 22 h"), ("7 * * * *", "každou hodinu"), ("*/10 * * * *", "každých 10 minut"),
    ("41 7,13,19 * * *", "3× denně"), ("15 6 * * *", "jednou denně"), ("13 5 * * 1", "jednou týdně"),
    ("47 3 2 * *", "jednou měsíčně"), (None, "")])
def test_a_schedule_in_words(rozvrh, slovy):
    assert prehled.jak_casto(rozvrh) == slovy


def test_an_address_with_a_key_is_never_shown(monkeypatch):
    monkeypatch.setenv("KLIC_ZDROJE", "tajne-1234")
    cfg = config.parse((ROOT / "config/priklady/usti.yaml").read_text(encoding="utf-8").replace(
        "https://usti.munipolis.cz/rss", "https://usti.munipolis.cz/rss?key=${KLIC_ZDROJE}"))
    monkeypatch.setattr(prehled, "_stav", lambda cfg: {})
    rows = {r.nazev: r for g in prehled.skupiny(cfg) for r in g["radky"]}
    assert "tajne-1234" not in repr(rows)
    assert rows["Munipolis města"].stranka and rows["Munipolis města"].adresy == []
    assert rows["Aktuality ÚMO Střekov"].adresy == ["https://www.strekov.cz/cz/rss-kanal.html"]
    assert rows["Rada městského obvodu Ústí nad Labem-Střekov"].stranka.startswith("https://www.strekov.cz/")
    assert prehled.verejna("https://jmeno:heslo@ex.org/x") is None


def test_a_source_that_does_not_answer_is_said(monkeypatch):
    cfg = config.parse((ROOT / "config/priklady/usti.yaml").read_text(encoding="utf-8"))
    now = cas.ted()
    monkeypatch.setattr(prehled, "_stav", lambda cfg: {"zdroje": {"zpravy-mesto": now - dt.timedelta(days=2),
                                                                 "zpravy-strekov": now - dt.timedelta(minutes=30)}})
    rows = {r.nazev: r for g in prehled.skupiny(cfg, now) for r in g["radky"]}
    assert rows["Aktuality města"].pozde and not rows["Aktuality ÚMO Střekov"].pozde
    assert not rows["Aktuality ÚMO Neštěmice"].pozde                     # never downloaded: nothing is claimed


def test_the_page_is_linked_from_the_footer_and_works_without_a_database(monkeypatch):
    c = TestClient(app)
    assert '<a href="/zdroje">Odkud jsou data</a>' in c.get("/soukromi").text.split("<footer>")[1]
    monkeypatch.setattr(prehled.db, "pool", lambda: (_ for _ in ()).throw(RuntimeError("no database")))
    r = c.get("/zdroje")
    assert r.status_code == 200 and "Usnesení rady a zastupitelstva" in r.text


def test_an_organ_remembers_its_last_good_download(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA", tmp_path)
    assert store.stazeno() == {}
    store.zapis_stazeno("zm")
    store.zapis_stazeno("rm")
    assert set(store.stazeno()) == {"zm", "rm"} and store.stazeno()["zm"] <= dt.datetime.now(dt.UTC)


def test_the_front_page_leads_to_the_sources(monkeypatch):
    from petka.ulice import web
    cfg = config.parse((ROOT / "config/priklady/usti.yaml").read_text(encoding="utf-8"))
    monkeypatch.setattr(web.config, "get", lambda: cfg)
    for k in ("NDIC_URL", "NDIC_USER", "NDIC_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    links = dict(web._source_links())
    assert links["Zápisy z jednání"] == "/zdroje#usneseni" and links["Munipolis města"] == "https://usti.munipolis.cz/"
    assert "Dopravní informace" not in links and all(links.values())
    monkeypatch.setattr(prehled, "_stav", lambda cfg: {})
    ids = {g["id"] for g in prehled.skupiny(cfg)}
    assert {u.split("#")[1] for u in links.values() if u.startswith("/zdroje#")} <= ids
    for k in ("NDIC_URL", "NDIC_USER", "NDIC_PASSWORD"):
        monkeypatch.setenv(k, "x")
    assert "Dopravní informace" in dict(web._source_links())
