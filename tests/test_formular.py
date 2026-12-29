"""The administration's form over the YAML text (petka.web.formular): one value changes, everything
else in the file stays; errors know their line."""

import difflib
from pathlib import Path

import pytest

from petka import config
from petka.web import formular
from test_admin import cfg_file, client  # noqa: F401 (a fixture)

PRIKLADY = Path(__file__).resolve().parents[1] / "config" / "priklady"
USTI = (PRIKLADY / "usti.yaml").read_text(encoding="utf-8")


def _rozdil(a: str, b: str) -> tuple[list[str], list[str]]:
    d = [x for x in difflib.ndiff(a.splitlines(), b.splitlines()) if x[0] in "+-"]
    return [x[2:] for x in d if x[0] == "-"], [x[2:] for x in d if x[0] == "+"]


def test_a_new_contact_changes_one_line_and_keeps_its_comment():
    new = formular.zapis(USTI, {"portal.kontakt": "info@mesto.cz"})
    [old_line], [line] = _rozdil(USTI, new)
    assert line == old_line.replace('""', '"info@mesto.cz"') and line.endswith("# doplnit")
    assert config.parse(new).portal.kontakt == "info@mesto.cz"


@pytest.mark.parametrize("name", ["usti", "pardubice-mo5", "teplice", "mesto-bez-obvodu"])
def test_every_field_can_be_changed_in_every_example(name):
    """zapis() itself checks that nothing but the value differs; here: it can do it everywhere and the
    result is a valid configuration with the comments in place."""
    text = (PRIKLADY / f"{name}.yaml").read_text(encoding="utf-8")
    new = {"text": 'Nový: "název" & #1', "dlouhy": "Delší popis, ve kterém je i dvojtečka: a uvozovka „. " * 5, "email": "a@b.cz",
           "barva": "#1d4f91"}
    fields = [*formular.pole(), *formular.sekce_pole()]
    now = formular.hodnoty(text)
    zmeny = {p["kde"]: (not now[p["kde"]]) if p["druh"] == "volba" else new[p["druh"]] for p in fields}
    out = formular.zapis(text, zmeny)
    assert formular.hodnoty(out) == {k: " ".join(v.split()) if isinstance(v, str) else v for k, v in zmeny.items()}
    config.parse(out)
    assert out.count("#") >= text.count("#")
    # and back: the values as they were
    back = formular.zapis(out, now)
    assert formular.hodnoty(back) == now


def test_a_section_without_settings_a_new_part_and_a_shared_value():
    assert formular.zapis("portal: {nazev: A}\nsekce:\n  mista:\n  ulice: {}\n", {"sekce.mista.zapnuto": False}) \
        == "portal: {nazev: A}\nsekce:\n  mista: {zapnuto: false}\n  ulice: {}\n"
    assert formular.zapis("portal:\n  nazev: A\n", {"sekce.mista.zapnuto": False}).endswith("\n\nsekce: {mista: {zapnuto: false}}\n")
    shared = "x-v: &v {zapnuto: true}\nportal: {nazev: A}\nsekce:\n  mista: *v\n  ulice: *v\n"
    with pytest.raises(formular.NejdeUpravit, match="upravte ji v editoru"):
        formular.zapis(shared, {"sekce.mista.zapnuto": False})
    with pytest.raises(formular.NejdeUpravit, match="tohle pole formulář nemá"):
        formular.zapis(USTI, {"portal.url": "https://jinde.cz"})


def test_an_error_knows_its_line():
    line = lambda s: next(i for i, x in enumerate(USTI.splitlines(), 1) if s in x)
    assert formular.radek(USTI, "portal.kontakt") == line("kontakt:")
    assert formular.radek(USTI, "zdroje.1.stahovani") > line("zdroje:")
    assert formular.radek(USTI, "portal.neni") == line("portal:")
    assert formular.radek("portal:\n  nazev: a: b\n", "") == 2
    assert formular.radek("a: 1\na: 2\n", "") == 2            # a key twice


def test_the_form_in_the_administration(cfg_file):  # noqa: F811
    c = client()
    text = cfg_file.read_text(encoding="utf-8")
    h = c.get("/admin/konfigurace").text
    assert 'name="portal.kontakt"' in h and 'name="sekce.uzavirky.zapnuto"' in h and 'name="sekce.zdroje.zapnuto"' not in h
    r = c.post("/admin/api/formular", json={"text": text, "zmeny": {"portal.kontakt": "nesmysl", "portal.znacka.barva": "modrá"}}).json()
    bad = {e["kde"]: e["chyba"] for e in r["chyby"]}
    assert set(bad) == {"portal.kontakt", "portal.znacka.barva"} and "e-mailová adresa" in bad["portal.kontakt"] and "#1d4f91" in bad["portal.znacka.barva"]
    r = c.post("/admin/api/formular", json={"text": text, "zmeny": {"portal.nazev": "Jiný název", "sekce.ankety.zapnuto": False}})
    assert r.json()["chyby"] == [] and cfg_file.read_text(encoding="utf-8") == text          # saving is another step
    assert c.post("/admin/api/ulozit", json={"text": r.json()["text"], "otisk": config.otisk()}).json()["ulozeno"]
    assert config.load(cfg_file).portal.nazev == "Jiný název"
    assert c.post("/admin/api/formular", json={"text": text, "zmeny": {"portal.url": "x"}}).status_code == 422
    assert client(signed=False).post("/admin/api/formular", json={"text": text, "zmeny": {}}).status_code == 401


def test_what_is_left_before_the_launch():
    """A town's own project says so everywhere; the administration lists what contradicts it or is missing."""
    from petka import config
    zaklad = (config.ROOT / "config" / "priklady" / "usti.yaml").read_text(encoding="utf-8")
    co = lambda t: {k for k, _ in config.pred_spustenim(config.parse(t))}                          # noqa: E731
    assert co(zaklad) == {"portal.spravce", "portal.kontakt", "portal.pristupnost"}
    stare = zaklad.replace("provozovatel: Projekt statutárního města Ústí nad Labem.", "provozovatel: Nezávislý projekt.\n  indexovat: false")
    assert {"portal.provozovatel", "portal.indexovat"} <= co(stare)
    assert co(stare.replace("oficialni: true", "oficialni: false")) == {"portal.indexovat", "portal.spravce", "portal.kontakt"}
    hotove = zaklad.replace('kontakt: ""', "kontakt: a@b.cz").replace('spravce: ""', "spravce: Město").replace("  priklad_ulice:", "  pristupnost: {datum: 2027-01-01, zpusob: [ručně]}\n  priklad_ulice:", 1)
    assert co(hotove) == set()
