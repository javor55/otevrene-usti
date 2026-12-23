"""The configuration (ADR 0003): the example files are valid, mistakes are reported in words,
and the territory model covers a town with obvody, without them, and the original portal."""

import json
from pathlib import Path

import pytest

from petka import config, obvody

MAPA = "  mapa: {pmtiles: m.pmtiles, obec: [1, 1, 2, 2], uvod: [1, 1, 2, 2], max: [0, 0, 3, 3]}\n"
EXAMPLES = sorted((Path(__file__).resolve().parents[1] / "config" / "priklady").glob("*.yaml"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_are_valid(path):
    c = config.load(path)
    assert c.portal.nazev and c.uzemi.obec.ruian > 0


def test_suite_runs_with_the_original_portal():
    assert config.get().portal.nazev == "Otevřená Pětka"
    assert [o.id for o in obvody.TOWN] == [f"mo{i}" for i in range(1, 9)]


def test_errors_are_listed_with_their_place():
    text = """
portal: {nazev: X, zkratka: X, url: https://x}
uzemi:
  obec: {id: x, nazev: X, ruian: 1}
  obvody: [{id: a, nazev: A, zkratka: A, ruian_momc: "nope"}]
organy: [{id: zm, nazev: Z, jednotka: neznama, mandatu: 0}]
"""
    with pytest.raises(config.ConfigError) as e:
        config.parse(text)
    where = [loc for loc, _ in e.value.errors]
    assert "uzemi.obvody.0.ruian_momc" in where and "organy.0.mandatu" in where


def test_unknown_units_are_refused():
    base = "portal: {nazev: X, zkratka: X, url: https://x}\nuzemi:\n  obec: {id: x, nazev: X, ruian: 1}\n" + MAPA
    with pytest.raises(config.ConfigError, match="neznámá jednotka 'y'"):
        config.parse(base + "  weby: [{jednotka: y}]\n")
    with pytest.raises(config.ConfigError, match="orgán zm"):
        config.parse(base + "organy: [{id: zm, nazev: Z, jednotka: y, mandatu: 3}]\n")
    with pytest.raises(config.ConfigError, match="neplatný YAML"):
        config.parse("portal: [")


def test_environment_variables_are_expanded(monkeypatch):
    monkeypatch.setenv("PORTAL_URL", "https://example.org")
    c = config.parse("portal: {nazev: X, zkratka: X, url: '${PORTAL_URL}'}\nuzemi:\n  obec: {id: x, nazev: X, ruian: 1}\n" + MAPA)
    assert c.portal.url == "https://example.org"


def test_town_without_obvody():
    c = config.load(next(p for p in EXAMPLES if p.stem == "mesto-bez-obvodu"))
    town, served = obvody._build(c)
    assert town == [] and len(served) == 1
    web = served[0]
    assert web.whole_town and web.id == c.uzemi.obec.id and web.brand == c.portal.nazev


def test_usti_one_web_for_the_whole_town():
    c = config.load(next(p for p in EXAMPLES if p.stem == "usti"))
    town, served = obvody._build(c)
    assert [o.id for o in town] == ["mesto", "nestemice", "terasa", "strekov"]
    assert served[0].whole_town and "otevreneusti.cz" in served[0].hosts
    assert c.sekce_zapnuta("usneseni") and not set(c.sekce) & {"parkovani", "blokove-cisteni", "odpady", "podnety", "knihovna"}


def test_map_boxes_are_checked():
    with pytest.raises(config.ConfigError, match="obálka musí být"):
        config.parse("portal: {nazev: X, zkratka: X, url: https://x}\nuzemi:\n  obec: {id: x, nazev: X, ruian: 1}\n"
                      "  mapa: {pmtiles: m, obec: [2, 1, 1, 2], uvod: [1, 1, 2, 2], max: [0, 0, 3, 3]}\n")


def test_schema_describes_the_file():
    s = config.schema()
    assert set(s["required"]) == {"portal", "uzemi"}
    json.dumps(s)          # serialisable for the editor


def test_x_blocks_are_shared_through_anchors():
    """Top-level x- keys are the file's own (YAML anchors), as in docker-compose (usti.yaml)."""
    base = (Path(__file__).parent.parent / "config" / "priklady" / "usti.yaml").read_text(encoding="utf-8")
    c = config.parse(base)
    desky = [z for z in c.zdroje if z.id.startswith("deska-")]
    assert len(desky) >= 5 and len({z.mapovani.polozky for z in desky}) == 1      # one shared block
    assert "^x-" in config.schema()["patternProperties"]


def test_a_closed_pilot_is_not_indexed(monkeypatch):
    """`portal.indexovat: false`: robots.txt forbids everything (a pilot before the launch)."""
    from petka import config
    from petka.web import app as web_app
    cfg = config.get()
    assert cfg.portal.indexovat and "Disallow: /api/" in web_app.robots().body.decode()
    closed = cfg.model_copy(update={"portal": cfg.portal.model_copy(update={"indexovat": False})})
    monkeypatch.setattr(config, "get", lambda: closed)
    assert web_app.robots().body.decode() == "User-agent: *\nDisallow: /\n"


def test_a_key_twice_is_an_error():
    """YAML keeps the last of two equal keys; the configuration says so instead of losing a block."""
    import pytest

    from petka import config
    with pytest.raises(config.ConfigError) as e:
        config.parse("portal: {nazev: A}\nsekce:\n  usneseni: {od: 2022-10-01}\n  usneseni: {zapnuto: true}\n")
    assert "usneseni" in e.value.errors[0][1] and "dvakrát" in e.value.errors[0][1]
    # anchors with << may override keys on purpose
    data = yaml_ok = "x-a: &a {k: 1, m: 2}\nb:\n  <<: *a\n  k: 3\n"
    import yaml
    assert yaml.load(yaml_ok, Loader=config._Loader)["b"] == {"k": 3, "m": 2} and data


def _petka(*args, **env):
    import os
    import subprocess
    import sys
    e = {k: v for k, v in os.environ.items() if k != "PETKA_CONFIG"} | env
    return subprocess.run([sys.executable, "-m", "petka.cli", *args], env=e, capture_output=True, text=True, timeout=60)


def test_without_a_configuration_nothing_starts_and_says_what_to_do(tmp_path):
    nic = str(tmp_path / "neni.yaml")
    for args in (["serve"], ["scheduler", "--plan"], ["config", "validate"]):
        r = _petka(*args, PETKA_CONFIG=nic)
        assert r.returncode and "config/priklady/usti.yaml" in r.stderr and nic in r.stderr and "Traceback" not in r.stderr, args
    # what makes a configuration, or checks another one, works without one
    assert _petka("mesto", "--help", PETKA_CONFIG=nic).returncode == 0
    r = _petka("config", "validate", str(Path(__file__).resolve().parents[1] / "config" / "priklady" / "teplice.yaml"), PETKA_CONFIG=nic)
    assert r.returncode == 0 and "Otevřené Teplice" in r.stdout


def test_the_original_portal_is_nobodys_default(monkeypatch):
    monkeypatch.delenv("PETKA_CONFIG")
    assert config.path() == Path(__file__).resolve().parents[1] / "config" / "portal.yaml"


def test_an_unset_variable_is_named_with_its_place(monkeypatch):
    monkeypatch.delenv("CHYBI", raising=False)
    monkeypatch.setenv("JE", "tajne")
    text = """
x-spolecne: {a: "${CHYBI}"}
portal: {url: "https://${JE}"}
zdroje:
  - {id: a, stahovani: {hlavicky: {Authorization: "Bearer ${CHYBI}"}}}
  - {id: b, zapnuto: false, stahovani: {url: "${CHYBI}"}}
"""
    assert config.nenastavene(text) == [("zdroje.a.stahovani.hlavicky.Authorization", "CHYBI")]
