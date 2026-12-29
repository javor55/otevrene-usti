"""/admin/konfigurace/vzor: parts of the town's example the portal's configuration doesn't have (petka.web.vzor)."""

import re

import pytest
import yaml
from fastapi.testclient import TestClient

from petka import config
from petka.web import formular, vzor
from petka.web.app import app

USTI = (vzor.VZORY / "usti.yaml").read_text(encoding="utf-8")
NOVE = ["organy.zm.clenove", "sekce.okoli", "zdroje.akce-mesto"]


def bez(text: str, *ids: str) -> str:
    """The example without some parts, as an older portal has it: cut out by lines."""
    for c in vzor.chybi(_prazdna(text), text):
        if c.id in ids:
            blok = [r.rstrip() for r in c.text.split("\n")]
            radky = text.split("\n")
            i = next(i for i in range(len(radky)) if [r.strip() for r in radky[i:i + len(blok)]] == [b.strip() for b in blok])
            text = "\n".join(radky[:i] + radky[i + len(blok):])
    return text


def _prazdna(text: str) -> str:
    d = yaml.load(text, Loader=config._Loader)
    return yaml.safe_dump({"organy": [{"id": o["id"]} for o in d["organy"]]}, allow_unicode=True)


def test_nothing_is_missing_in_the_example_itself():
    assert vzor.chybi(USTI, USTI) == [] and vzor.soubor(config.parse(USTI)).name == "usti.yaml"


def test_new_parts_are_added_and_the_rest_stays():
    stara = bez(USTI, *NOVE).replace("nazev: Otevřené Ústí", "nazev: Můj portál   # můj komentář", 1)
    casti = vzor.chybi(stara, USTI)
    assert [c.id for c in casti] == NOVE
    assert casti[0].popis.startswith("Stránka Zastupitelé:") and "docs/" not in casti[0].popis and casti[2].text.startswith("# Akce:")
    nova = vzor.dopln(stara, USTI, NOVE)
    assert not [r for r in stara.split("\n") if r.strip() and r not in nova.split("\n")] and "# můj komentář" in nova          # not a line is lost
    a, b = formular._nacti(nova), formular._nacti(USTI)
    assert a["portal"].pop("nazev") == "Můj portál" and b["portal"].pop("nazev")
    podle = lambda d: {z["id"]: z for z in d.pop("zdroje")}                     # noqa: E731
    assert podle(a) == podle(b) and a == b
    config.parse(nova)
    assert vzor.chybi(nova, USTI) == [] and vzor.dopln(nova, USTI, NOVE) == nova


def test_a_source_that_differs_is_offered_with_the_difference():
    """An update may have repaired it: replaced whole when chosen, everything around it stays."""
    jina = USTI.replace("?detail=true&id={id}", "?id={id}").replace('rozvrh: "35 5,13 * * *"', 'rozvrh: "1 1 * * *"   # moje')
    assert vzor.chybi(jina, USTI) == [] and vzor.zmenene(USTI, USTI) == []
    [c] = vzor.zmenene(jina, USTI)
    assert c.id == "zdroje.akce-mesto" and [(k, a) for k, a, _ in c.rozdily] == [("rozvrh", "1 1 * * *"), ("mapovani.url", "https://www.usti.cz/cz/volny-cas/kultura/informace-akci.html?id={id}")]
    assert formular._nacti(vzor.dopln(jina, USTI, [c.id])) == formular._nacti(USTI) and vzor.dopln(jina, USTI, []) == jina
    vypnuty = USTI.replace("  - id: hriste\n", "  - id: hriste\n    zapnuto: false\n")
    assert vzor.zmenene(vypnuty, USTI) == []                     # switched off is a decision


def test_only_what_was_chosen():
    stara = bez(USTI, *NOVE)
    assert [c.id for c in vzor.chybi(vzor.dopln(stara, USTI, ["sekce.okoli"]), USTI)] == ["organy.zm.clenove", "zdroje.akce-mesto"]


def test_shared_blocks_come_along():
    """The sources use blocks shared through anchors; a configuration without them gets them too, at the top."""
    stara = USTI[:USTI.index("\nx-deska:")]
    nova = vzor.dopln(stara, USTI, ["zdroje.zpravy-mesto"])
    d = formular._nacti(nova)
    assert d["x-zpravy"] and [z["id"] for z in d["zdroje"]] == ["zpravy-mesto"] and "x-deska" not in d
    assert nova.index("x-zpravy:") < nova.index("zdroje:")


@pytest.mark.parametrize("konec", ["zdroje: []\n", "zdroje:\n", ""])
def test_an_empty_list_of_sources(konec):
    z = yaml.safe_dump({k: v for k, v in formular._nacti(USTI).items() if k in ("portal", "uzemi")}, allow_unicode=True) + konec
    assert [x["id"] for x in formular._nacti(vzor.dopln(z, USTI, ["zdroje.zastavky-mhd"]))["zdroje"]] == ["zastavky-mhd"]


def test_an_organ_left_out_is_not_offered_and_another_shape_is_refused():
    d = formular._nacti(USTI)
    d["organy"] = [{"id": "zm", "nazev": "ZM", "jednotka": "usti", "mandatu": 37}]
    jina = yaml.safe_dump(d, allow_unicode=True, default_flow_style=False).replace("organy:", "organy:", 1)
    assert [c.id for c in vzor.chybi(jina, USTI)] == ["organy.zm.zapisy", "organy.zm.clenove"]
    radek = re.sub(r"organy:\n(?:- .*\n(?:  .*\n)*)", "organy: [{id: zm, nazev: ZM, jednotka: usti, mandatu: 37}]\n", jina)
    with pytest.raises(formular.NejdeUpravit, match="v editoru"):
        vzor.dopln(radek, USTI, ["organy.zm.clenove"])


# --- the page -------------------------------------------------------------------------------------------------

@pytest.fixture
def c(monkeypatch, tmp_path):
    from petka.web import admin
    monkeypatch.setattr(admin, "prihlaseny", lambda r, *a, **kw: "Test")
    monkeypatch.setattr(admin, "_own_origin", lambda r: None)
    p = tmp_path / "portal.yaml"
    p.write_text(bez(USTI, *NOVE), encoding="utf-8")
    monkeypatch.setenv("PETKA_CONFIG", str(p))
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    return TestClient(app), p


def test_the_page_adds_them(c):
    web, p = c
    assert "má 3 části" in web.get("/admin/konfigurace").text
    page = web.get("/admin/konfigurace/vzor").text
    assert page.count('name="cast"') == 3 == page.count(" checked") and "Zdroj Kalendář akcí města" in page
    otisk = re.search(r'name="otisk" value="(\w+)"', page)[1]
    assert web.post("/admin/konfigurace/vzor", data={"otisk": otisk}).status_code == 422
    assert web.post("/admin/konfigurace/vzor", data={"otisk": "stary", "cast": NOVE}).status_code == 409
    pred = p.read_text()
    r = web.post("/admin/konfigurace/vzor", data={"otisk": otisk, "cast": NOVE}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/konfigurace?stav=vzor"
    assert vzor.chybi(p.read_text(), USTI) == [] and [f.read_text() for f in (p.parent / "historie").glob("*.yaml")] == [pred]
    assert "Použít změny" in web.get("/admin/konfigurace?stav=vzor").text and "má všechno" in web.get("/admin/konfigurace/vzor").text


def test_a_part_that_needs_another_says_which(c):
    web, p = c
    p.write_text(bez(USTI, "sekce.okoli", "zdroje.zastavky-mhd"), encoding="utf-8")
    otisk = config.otisk_dat(p.read_bytes())
    r = web.post("/admin/konfigurace/vzor", data={"otisk": otisk, "cast": "sekce.okoli"})
    assert r.status_code == 422 and "zastavky-mhd" in r.text and "okoli" not in formular._nacti(p.read_text())["sekce"]


def test_a_town_without_an_example(c):
    web, p = c
    p.write_text(USTI.replace("ruian: 554804", "ruian: 999999", 1), encoding="utf-8")
    assert "vzor nemá" in web.get("/admin/konfigurace/vzor").text and "Prohlédnout a doplnit" not in web.get("/admin/konfigurace").text


def test_text_on_a_light_box_is_dark():
    """The web's own <pre> is light on dark: a rule that changes its background has to change the text too."""
    css = (config.ROOT / "src/petka/web/static/admin.css").read_text(encoding="utf-8")
    pravidla = re.findall(r"([^{}]*\bpre\s*)\{([^}]*)\}", css)
    assert pravidla and not [s.strip() for s, telo in pravidla if "background:" in telo and not re.search(r"(?<!-)\bcolor:", telo)]
