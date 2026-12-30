"""What the portal says about itself (petka.texty, /admin/prohlaseni): the operator's own words, nothing forced on them."""

from pathlib import Path

import pytest
import yaml

from petka import config, texty
from petka.web import formular, prohlaseni as p
from petka.web.formular import NejdeUpravit

USTI = Path("config/priklady/usti.yaml").read_text(encoding="utf-8")


def portal(**kw):
    return config.Portal(nazev="Otevřené X", zkratka="X", url="https://x.cz", **kw)


def test_until_someone_writes_it_the_older_settings_make_it_up():
    assert texty.paticka(portal(provozovatel="Nezávislý projekt.")) == "Nezávislý projekt. Nejde o oficiální web města. " + texty.ZAVAZNE
    assert texty.paticka(portal(provozovatel="Projekt města X.", oficialni=True)) == "Projekt města X. " + texty.ZAVAZNE
    assert "nezávislý na městě" in texty.nahlasit(portal()) and "jen chyby na tomhle webu" in texty.nahlasit(portal(oficialni=True))


def test_own_words_stand_as_they_are():
    x = portal(paticka='Dělá Jana s podporou <a href="https://x.cz">města</a>.', nahlasit="Závady na 123.", provozovatel="Nezávislý projekt.")
    assert texty.paticka(x) == 'Dělá Jana s podporou <a href="https://x.cz">města</a>.' and texty.nahlasit(x) == "Závady na 123."
    assert "<a href" in str(texty.paticka_html(x)) and "&lt;b&gt;" in str(texty.paticka_html(portal(provozovatel="<b>x</b>")))


def test_samples():
    for k in texty.VZORY:
        v = texty.vzor(k, "Otevřené Ústí", "v Ústí nad Labem", "Ústí nad Labem")
        assert set(v) == set(p.NAZVY) and all(v.values()) and p.chyby(v) == []
        assert ("Nejde o oficiální web města." in v["paticka"]) == (k != "mesto")


# --- the text of the configuration ------------------------------------------------------------------------------

@pytest.mark.parametrize("puvodni", ["", "  o_projektu: []\n", "  o_projektu:\n    - >-\n      Starý text\n      na dva řádky.\n    - Druhý.\n"])
def test_paragraphs_go_to_the_text(puvodni):
    text = "portal:\n  # název\n  nazev: X\n" + puvodni + "  zkratka: X   # krátce\n\nuzemi: {}\n"
    nove = ["Otevřené X je projekt: s dvojtečkou, <b>tučně</b> a " + "slovy " * 30 + "na konec.", "Druhý „odstavec“."]
    novy = formular.odstavce(text, ["portal", "o_projektu"], nove)
    d = yaml.safe_load(novy)
    assert d["portal"] == {"nazev": "X", "o_projektu": nove, "zkratka": "X"} and d["uzemi"] == {} and "# název" in novy and "# krátce" in novy and max(map(len, novy.split("\n"))) < 100
    assert yaml.safe_load(formular.odstavce(novy, ["portal", "o_projektu"], []))["portal"]["o_projektu"] == []


def test_paragraphs_in_a_shape_the_form_cannot_change():
    with pytest.raises(NejdeUpravit):
        formular.odstavce("portal: {nazev: X}\n", ["portal", "o_projektu"], ["a"])


# --- the page ---------------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from petka import obvody
    from petka.web import admin
    cesta = tmp_path / "portal.yaml"
    cesta.write_text(USTI.replace("  provozovatel: Projekt statutárního města Ústí nad Labem.", "  provozovatel: Nezávislý projekt.").replace("  oficialni: true ", "  oficialni: false "), encoding="utf-8")
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    monkeypatch.setattr(config, "path", lambda: cesta)
    monkeypatch.setattr(admin, "prihlaseny", lambda r: "Zkouška")
    monkeypatch.setattr(admin, "_own_origin", lambda r: None)
    app = FastAPI()

    @app.middleware("http")
    async def _obvod(request, call_next):
        request.state.obvod = obvody.TOWN_UNIT
        return await call_next(request)
    app.include_router(p.router)
    c = TestClient(app, follow_redirects=False)
    c.cesta, c.stav = cesta, lambda: config.load(cesta).portal

    def pole(**kw):
        d = {"otisk": config.otisk_dat(cesta.read_bytes()), **p._ted(c.stav()), **kw}
        return {k: ("1" if v else "") if k == "oficialni" else v for k, v in d.items()}
    c.pole = pole
    return c


def test_the_page_shows_what_the_web_says_now_and_takes_own_words(web):
    assert "Nezávislý projekt. Nejde o oficiální web města. Závazné" in web.get("/admin/prohlaseni").text
    r = web.post("/admin/prohlaseni", data=web.pole(paticka="S podporou města: „ano“.", o_projektu="První\nodstavec.\n\nDruhý."))
    assert r.status_code == 303 and r.headers["location"] == "/admin/konfigurace?stav=prohlaseni"
    x = web.stav()
    assert x.paticka == "S podporou města: „ano“." and x.o_projektu == ["První odstavec.", "Druhý."] and x.nahlasit == "" and not x.oficialni
    assert "# Podle grafického manuálu" in web.cesta.read_text(encoding="utf-8")                 # comments stay
    assert web.post("/admin/prohlaseni", data=web.pole(paticka="")).status_code == 303 and texty.paticka(web.stav()).startswith("Nezávislý projekt. Nejde o")


def test_the_checkbox_changes_no_text(web):
    predtim = texty.paticka(web.stav()), texty.nahlasit(web.stav())
    assert web.post("/admin/prohlaseni", data=web.pole(oficialni=True)).status_code == 303
    assert web.stav().oficialni and (texty.paticka(web.stav()), texty.nahlasit(web.stav())) == predtim


def test_a_sample_is_filled_in_and_not_saved(web):
    predtim = web.cesta.read_bytes()
    r = web.post("/admin/prohlaseni", data=web.pole(vzor="podpora"))
    assert r.status_code == 200 and "Nezávislý projekt s podporou města Ústí nad Labem." in r.text and "nejsou uložené" in r.text and web.cesta.read_bytes() == predtim


def test_mistakes_are_told(web):
    for zmena, text, kod in (({}, "Nic se nezměnilo", 422), ({"otisk": "x"}, "mezitím", 409), ({"o_projektu": "<script>x</script>"}, "tučný text", 422),
                             ({"paticka": '<a href="javascript:x">a</a>'}, "skript", 422)):
        r = web.post("/admin/prohlaseni", data=web.pole(**zmena))
        assert r.status_code == kod and text in r.text
