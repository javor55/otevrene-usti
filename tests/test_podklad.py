"""The base map (petka.web.podklad): the data volume before static/, broken files, Range, no file, the download."""

import shutil
import struct
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from petka import config
from petka.web import podklad
from petka.web.app import app

BOX = config.get().uzemi.mapa.max


def pmtiles(box=BOX, size=4096, zoom=15) -> bytes:
    head = b"PMTiles\x03" + struct.pack("<8Q", 127, 10, 137, 10, 147, 0, 147, 100) + bytes(28) + bytes([0, zoom]) + \
        struct.pack("<iiii", *(round(x * 1e7) for x in box))
    return head.ljust(127, b"\0") + bytes(size)


@pytest.fixture
def volume(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(config, "soubor", lambda cesta: tmp_path / "static" / "map" / Path(cesta).name)
    (tmp_path / "data" / "map").mkdir(parents=True)
    (tmp_path / "static" / "map").mkdir(parents=True)
    return tmp_path


def test_without_a_base_map_the_page_knows_and_validate_says_so(volume):
    assert podklad.url() == "" and TestClient(app).get(podklad.URL).status_code == 404
    [p] = podklad.stav()
    assert "chybí" in p and str(volume / "data") in p and str(volume / "static") in p


def test_a_file_put_in_the_volume_is_served_without_a_restart(volume):
    (volume / "static" / "map" / "pardubice.pmtiles").write_bytes(pmtiles(size=9000))
    old = podklad.url()
    f = volume / "data" / "map" / "pardubice.pmtiles"
    f.write_bytes(pmtiles())
    assert podklad.podklad().soubor == f and podklad.stav() == [] and podklad.url() not in ("", old)
    c = TestClient(app)
    r = c.get(podklad.url(), headers={"range": "bytes=0-6", "accept-encoding": "gzip"})
    assert r.status_code == 206 and r.content == b"PMTiles" and "content-encoding" not in r.headers
    assert "immutable" in r.headers["cache-control"]
    assert c.get(podklad.URL + "?v=jina").headers["cache-control"] == "no-cache"


def test_a_broken_file_is_skipped_and_named(volume, caplog):
    f = volume / "data" / "map" / "pardubice.pmtiles"
    good = volume / "static" / "map" / "pardubice.pmtiles"
    good.write_bytes(pmtiles())
    for bad, why in ((b"<html>404</html>", "není to soubor PMTiles"), (pmtiles()[:200], "není celý")):
        f.write_bytes(bad)
        assert podklad.podklad().soubor == good
        assert why in caplog.text and why in podklad.stav()[0]


def test_a_map_of_another_place_is_reported(volume):
    (volume / "data" / "map" / "pardubice.pmtiles").write_bytes(pmtiles(box=(13.9, 50.5, 14.2, 50.8)))
    assert "pokrývá jen" in podklad.stav()[0]


def tool(tmp_path, monkeypatch, body: str):
    p = tmp_path / "pmtiles"
    p.write_text("#!/bin/sh\necho \"$@\" > " + str(tmp_path / "args") + "\n" + body)
    p.chmod(0o755)
    monkeypatch.setattr(shutil, "which", lambda name: str(p))


def test_download_replaces_the_file_only_with_a_whole_one(volume, monkeypatch, capsys):
    f = volume / "data" / "map" / "pardubice.pmtiles"
    new = volume / "novy"
    new.write_bytes(pmtiles(size=8000))
    tool(volume, monkeypatch, f'cp {new} "$3"\n')
    run = types.SimpleNamespace(akce="stahnout", build="20261220", maxzoom=15)
    assert podklad.prikaz(run) == 0 and f.read_bytes() == new.read_bytes()
    args = (volume / "args").read_text()
    assert args.startswith("extract https://build.protomaps.com/20261220.pmtiles ")
    assert f"--bbox={','.join(map(str, BOX))} --maxzoom=15" in args
    for body in ('echo x > "$3"\n', "exit 1\n"):
        tool(volume, monkeypatch, body)
        with pytest.raises(SystemExit, match="osavadní podklad"):
            podklad.prikaz(run)
        assert f.read_bytes() == new.read_bytes() and [p.name for p in f.parent.iterdir()] == [f.name]


def test_the_newest_build_is_found(monkeypatch):
    import contextlib
    import datetime as dt
    want = podklad.BUILDS.format((dt.datetime.now(dt.UTC).date() - dt.timedelta(days=2)).strftime("%Y%m%d"))

    def head(req, timeout):
        assert "urllib" not in req.get_header("User-agent")       # answered with 403
        if req.full_url != want:
            raise OSError("404")
        return contextlib.nullcontext()
    monkeypatch.setattr(podklad.urllib.request, "urlopen", head)
    assert podklad._posledni_build() == want
    monkeypatch.setattr(podklad.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("zakázáno")))
    with pytest.raises(SystemExit, match="zakázáno"):
        podklad._posledni_build()
