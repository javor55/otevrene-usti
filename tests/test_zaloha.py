"""`petka zaloha` and /admin/zalohy: what is in a backup, what is not, who gets it."""

import datetime as dt
import shutil
import tarfile

import pytest

from petka import config, zaloha


@pytest.fixture
def data(tmp_path, monkeypatch):
    d = tmp_path / "data"
    for p in ("uredni_deska/digests/a/digest.json", "usneseni/extracted/x.json", "usneseni/pdf/x.pdf", "map/m.pmtiles",
              "behy/deska/1.log", "zalohy/zaloha-20260101-000000.tar.gz"):
        (d / p).parent.mkdir(parents=True, exist_ok=True)
        (d / p).write_text("x")
    cfg = tmp_path / "konfigurace" / "portal.yaml"
    (cfg.parent / "historie").mkdir(parents=True)
    cfg.write_text("portal: {}")
    (cfg.parent / "historie" / "20260101-000000.yaml").write_text("x")
    monkeypatch.setattr(zaloha, "DATA", d)
    monkeypatch.setattr(zaloha, "SLOZKA", d / "zalohy")
    monkeypatch.setattr(config, "path", lambda: cfg)
    monkeypatch.delenv("CONFIG_HISTORY", raising=False)
    monkeypatch.setattr(zaloha, "_dump", lambda cil: cil.write_text("-- sql"))
    return d


def test_a_backup_has_what_would_cost_again_and_not_what_downloads_itself(data):
    p = zaloha.vytvor(dt.datetime(2026, 12, 25, 2, 30))
    with tarfile.open(p) as t:
        files = {m.name for m in t.getmembers() if m.isfile()}
    assert files == {"db.sql", "data/uredni_deska/digests/a/digest.json", "data/usneseni/extracted/x.json",
                     "konfigurace/portal.yaml", "konfigurace/historie/20260101-000000.yaml"}
    assert p.stat().st_mode & 0o077 == 0 and p.name == "zaloha-20261225-023000.tar.gz"
    assert [f.name for f in data.joinpath("zalohy").iterdir() if f.name.startswith(".")] == []


def test_only_the_last_ones_stay(data):
    for i in range(1, 10):
        zaloha.vytvor(dt.datetime(2026, 12, i))
    assert [z["kdy"].day for z in zaloha.seznam()] == [9, 8, 7, 6, 5, 4, 3]


def test_how_many_stay_is_configured(data, monkeypatch):
    cfg = config.get().model_copy(update={"zalohy": config.Zalohy(nechat=2)})
    monkeypatch.setattr(zaloha.config, "get", lambda: cfg)
    for i in range(1, 5):
        zaloha.vytvor(dt.datetime(2026, 12, i))
    assert [z["kdy"].day for z in zaloha.seznam()] == [4, 3]
    with pytest.raises(ValueError):
        config.Zalohy(nechat=0)


def test_only_backups_can_be_deleted(data):
    (data / "zalohy" / "jine.txt").write_text("x")
    assert zaloha.smaz(["../usneseni/extracted/x.json", "jine.txt", "zaloha-20990101-000000.tar.gz", "zaloha-20260101-000000.tar.gz"]) == 1
    assert zaloha.seznam() == [] and (data / "zalohy" / "jine.txt").exists() and (data / "usneseni" / "extracted" / "x.json").exists()


def test_what_takes_the_room(data):
    (data / "usneseni" / "pdf" / "x.pdf").write_bytes(b"x" * 5000)
    m = zaloha.misto()
    casti = dict(m["casti"])
    assert casti["Stažená PDF zápisů"] == 5000 and casti["Zálohy"] == 1 and casti["Ostatní data portálu"] == 3 and 0 < m["volno"] <= m["celkem"]


def test_a_failed_backup_leaves_nothing_and_says_why(data, monkeypatch):
    def spatne(cil):
        raise zaloha.Chyba("pg_dump: connection refused")
    monkeypatch.setattr(zaloha, "_dump", spatne)
    before = zaloha.seznam()
    assert zaloha.main() == 1 and zaloha.seznam() == before
    monkeypatch.setattr(shutil, "disk_usage", lambda p: type("U", (), {"free": 0})())
    with pytest.raises(zaloha.Chyba, match="málo místa"):
        zaloha.vytvor()


def test_only_a_backup_can_be_downloaded(data):
    assert zaloha.soubor("zaloha-20260101-000000.tar.gz") and not zaloha.soubor("../usneseni/extracted/x.json")
