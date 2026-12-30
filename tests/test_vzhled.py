"""The portal's look (`portal.znacka`, petka.web.vzhled): colours one can read, the text of the configuration, uploaded logos."""

import io
from pathlib import Path

import pytest
import yaml
from PIL import Image

from petka import config
from petka.spolecne.barvy import kontrast, rgb, ztmav
from petka.web import ikony, og, render, vzhled as v
from petka.web.formular import NejdeUpravit

USTI = Path("config/priklady/usti.yaml").read_text(encoding="utf-8")
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><defs><linearGradient id="a"/></defs><path fill="url(#a)" d="M0 0h9v9z"/></svg>'


def png(sirka=600, vyska=600) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (sirka, vyska), (33, 40, 85, 255)).save(buf, "PNG")
    return buf.getvalue()


# --- colours ----------------------------------------------------------------------------------------------

def test_the_look_of_usti_is_readable():
    z = config.load("config/priklady/usti.yaml").portal.znacka
    css = render.vzhled(z)
    assert "--red: #212855;" in css and "--red-ink: #3273bf;" in css and "--pas: #3273bf;" in css and "--kl-akce: #3273bf;" in css
    odkaz = css.split("--odkaz-plocha: ")[1][:7]
    assert kontrast(rgb("#3273bf"), rgb(z.barva_ploch)) < 4.5 <= kontrast(rgb(odkaz), rgb(z.barva_ploch))
    assert kontrast(rgb(css.split("--muted: ")[1][:7]), rgb(z.barva_ploch)) >= 4.5


def test_only_what_differs_is_written():
    assert render.vzhled(config.Znacka()) == ""
    assert render.vzhled(config.Znacka(barva="#0047BA")) == ":root { --red: #0047BA; --red-ink: #003791; }"


def test_darker_only_as_much_as_needed():
    assert ztmav("#212855", "#ffffff") == "#212855" and ztmav("#ffffff", "#000000") == "#ffffff"
    assert 4.5 <= kontrast(rgb(ztmav("#3273bf", "#dce5ec")), rgb("#dce5ec")) < 4.9


@pytest.mark.parametrize("zmena", [{"barva_odkazu": "#ffcc00"}, {"barva_textu": "#8899aa"}, {"kalendar": {"akce": "#ffee88"}}, {"barva": "modrá"}, {"pismo": "comic"}, {"tvar": "kulatý"},
                                   {"kalendar": {"neco": "#000000"}}])
def test_an_unreadable_or_unknown_value_is_refused(zmena):
    with pytest.raises(ValueError):
        config.Znacka(**zmena)


# --- the text of the configuration ------------------------------------------------------------------------

@pytest.mark.parametrize("znacka", ["", '  znacka: {barva: "#0047BA"}   # modrá\n', '  znacka:\n    barva: "#0047BA"   # modrá\n    ikony: icons\n'])
def test_changes_go_to_the_text(znacka):
    muj = "portal:\n  # název\n  nazev: Otevřené X\n" + znacka + "  zkratka: X\nuzemi: {}\n"
    novy = v.zapis(muj, {"barva": "#212855", "barva_odkazu": None, "pismo": "roboto", "podtitul": "Město: „X“", "kalendar.akce": "#3273bf"})
    d = yaml.safe_load(novy)["portal"]
    assert d["znacka"]["barva"] == "#212855" and d["znacka"]["barva_odkazu"] is None and d["znacka"]["podtitul"] == "Město: „X“" and d["znacka"]["kalendar"] == {"akce": "#3273bf"}
    assert d["nazev"] == "Otevřené X" and d["zkratka"] == "X" and "# název" in novy and ("# modrá" in novy) == ("# modrá" in znacka)
    assert "\n    pismo: roboto\n" in novy                    # one key a line, whatever it was before


def test_a_shape_the_button_cannot_change_is_left_alone():
    with pytest.raises(NejdeUpravit):
        v.zapis("portal: {znacka: &a {barva: '#000000'}, x: *a}\n", {"barva": "#212855"})


def test_the_prepared_look_of_the_town():
    vzor = yaml.safe_load(USTI)["portal"]["znacka"]
    zmeny = v.ze_vzoru({"barva": "#0047BA", "logo": "znacka/moje.svg"}, {**vzor, "logo": "x.svg"})
    assert zmeny["barva"] == "#212855" and zmeny["kalendar.akce"] == "#3273bf" and "logo" not in zmeny
    assert v.ze_vzoru(vzor, vzor) == {}
    puvodni = USTI.replace(USTI[USTI.index("  znacka:\n"):USTI.index("  popis: >-")], '  znacka: {barva: "#0047BA"}\n')
    assert yaml.safe_load(v.zapis(puvodni, v.ze_vzoru({"barva": "#0047BA"}, vzor)))["portal"]["znacka"] == vzor


# --- uploaded pictures ------------------------------------------------------------------------------------

@pytest.mark.parametrize("zly", [
    b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", b"<svg xmlns='http://www.w3.org/2000/svg' onload='x()'/>",
    b"<svg xmlns='http://www.w3.org/2000/svg'><image href='https://x.cz/a.png'/></svg>", b"<svg xmlns='http://www.w3.org/2000/svg'><style>@import url(https://x.cz)</style></svg>",
    b"<svg xmlns='http://www.w3.org/2000/svg'><rect fill='url(https://x.cz/a)'/></svg>", b"<svg xmlns='http://www.w3.org/2000/svg'><foreignObject/></svg>",
    b"<!DOCTYPE svg [<!ENTITY a 'b'>]><svg xmlns='http://www.w3.org/2000/svg'>&a;</svg>", b"<html/>", b"nic", b"\x89PNG nic", b""])
def test_only_a_drawing_is_taken(zly):
    with pytest.raises(v.Chyba):
        v.obrazek("logo", zly)


def test_pictures_get_their_names():
    nazev, data = v.obrazek("logo", SVG)
    assert nazev.startswith("logo-") and nazev.endswith(".svg") and data == SVG and v.obrazek("favicon", png(64, 40))[0].endswith(".png")
    nazev, data = v.obrazek("telefon", png(1024, 1024))
    assert nazev.endswith("/icon-512.png") and Image.open(io.BytesIO(data)).size == (512, 512)
    for spatne in (png(300, 300), png(800, 600), SVG):
        with pytest.raises(v.Chyba):
            v.obrazek("telefon", spatne)
    with pytest.raises(v.Chyba, match="8 MB"):
        v.obrazek("logo", SVG + b" " * v.NEJVIC)


def kresba(pozadi, barva, fmt="PNG", strana=2000) -> bytes:
    """What a designer exports: a drawing in the middle of a large flat square."""
    im = Image.new("RGB", (strana, strana), pozadi)
    im.paste(barva, (strana * 3 // 10, strana * 3 // 10, strana * 7 // 10, strana * 6 // 10))
    buf = io.BytesIO()
    im.save(buf, fmt, quality=95)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "WEBP", "JPEG"])
@pytest.mark.parametrize("pozadi, barva", [((33, 40, 85), (255, 255, 255)), ((255, 255, 255), (33, 40, 85))])
def test_a_logo_loses_its_ground_and_margins(pozadi, barva, fmt):
    nazev, data = v.obrazek("logo", kresba(pozadi, barva, fmt))
    im = Image.open(io.BytesIO(data))
    assert nazev.endswith(".png") and im.mode == "RGBA" and abs(im.width / im.height - 4 / 3) < .03 and im.height <= 400
    r, g, b, a = im.getpixel((im.width // 2, im.height // 2))
    assert a > 250 and max(abs(x - y) for x, y in zip((r, g, b), barva)) < 6


def test_a_phone_icon_keeps_its_ground():
    im = Image.open(io.BytesIO(v.obrazek("telefon", kresba((33, 40, 85), (255, 255, 255)))[1])).convert("RGB")
    assert im.size == (512, 512) and im.getpixel((3, 3)) == (33, 40, 85) and im.getpixel((256, 230)) == (255, 255, 255)


def test_a_see_through_logo_is_only_cropped():
    im = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
    im.paste((10, 120, 60, 255), (300, 300, 600, 400))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    out = Image.open(io.BytesIO(v.obrazek("logo", buf.getvalue())[1]))
    assert out.size == (300, 100) and out.getpixel((150, 50)) == (10, 120, 60, 255)


def test_too_many_points_are_named(monkeypatch):
    monkeypatch.setattr(v, "NEJVIC_BODU", 1_000_000)
    with pytest.raises(v.Chyba, match="2000 × 2000 bodů"):
        v.obrazek("logo", kresba((0, 0, 0), (255, 255, 255)))


def test_a_logo_only_from_the_folder_of_the_configuration(tmp_path, monkeypatch):
    (tmp_path / "k" / "znacka").mkdir(parents=True)
    (tmp_path / "k" / "znacka" / "logo.svg").write_bytes(SVG)
    (tmp_path / "tajne.svg").write_bytes(SVG)
    (tmp_path / "k" / "portal.yaml").write_text("x: ${KLIC}")
    monkeypatch.setattr(ikony.config, "path", lambda: tmp_path / "k" / "portal.yaml")
    assert ikony.soubor("znacka/logo.svg").read_bytes() == SVG
    assert [ikony.soubor(x) for x in ("auto", "../tajne.svg", str(tmp_path / "tajne.svg"), "portal.yaml", "znacka/neni.svg", "icons/favicon.svg")] == [None] * 6


def test_one_icon_is_enough_for_all(tmp_path):
    (tmp_path / "icon-512.png").write_bytes(v.obrazek("telefon", png())[1])
    z = ikony.Znacka("Otevřené X", "X", (0, 0, 0), slozka=tmp_path)
    for nazev, size in (("apple-touch-icon.png", 180), ("icon-192.png", 192)):
        im = Image.open(io.BytesIO(ikony.ikona(nazev, z)))
        assert im.size == (size, size) and im.convert("RGB").getpixel((size // 2, size // 2)) == (33, 40, 85)
    assert ikony.ikona("favicon.ico", z)[:4] == b"\0\0\1\0"


def test_share_image_with_an_own_logo_has_no_drawn_shield():
    s, bez = (og._base(ikony.Znacka("Otevřené X", "X", (33, 40, 85), pismo="roboto", vlastni=je)) for je in (False, True))
    assert s.getpixel((112, 85)) != (33, 40, 85) == bez.getpixel((112, 85))


# --- the page ---------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from petka import obvody
    from petka.web import admin
    cesta = tmp_path / "portal.yaml"
    vzor = yaml.safe_load(USTI)["portal"]["znacka"]
    cesta.write_text(USTI.replace(USTI[USTI.index("  znacka:\n"):USTI.index("  popis: >-")], '  znacka: {barva: "#0047BA"}\n'), encoding="utf-8")
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    monkeypatch.setattr(config, "path", lambda: cesta)
    monkeypatch.setattr(admin, "prihlaseny", lambda r: "Zkouška")
    monkeypatch.setattr(admin, "_own_origin", lambda r: None)
    monkeypatch.setattr(v, "_vzorova", lambda: vzor)
    app = FastAPI()

    @app.middleware("http")
    async def _obvod(request, call_next):
        request.state.obvod = obvody.TOWN_UNIT
        return await call_next(request)
    app.include_router(v.router)
    c = TestClient(app, follow_redirects=False)
    c.cesta = cesta
    c.pole = lambda **kw: {"otisk": config.otisk_dat(cesta.read_bytes()), "co": "ulozit", "barva": "#0047BA", "pismo": "bricolage", "tvar": "rovny", **kw}
    c.znacka = lambda: yaml.safe_load(cesta.read_text(encoding="utf-8"))["portal"]["znacka"]
    return c


def test_page_offers_the_prepared_look_and_takes_it(web):
    s = web.get("/admin/vzhled").text
    assert "Převzít připravený vzhled" in s and 'value="#0047BA"' in s
    r = web.post("/admin/vzhled", data=web.pole(co="vzor"))
    assert r.status_code == 303 and r.headers["location"] == "/admin/konfigurace?stav=vzhled"
    assert web.znacka()["barva"] == "#212855" and web.znacka()["tvar"] == "seriznuty"
    assert "Převzít připravený vzhled" not in web.get("/admin/vzhled").text


def test_page_saves_a_logo_and_takes_it_back(web):
    r = web.post("/admin/vzhled", data=web.pole(podtitul="Ústí nad Labem"), files={"logo": ("l.svg", SVG, "image/svg+xml"), "telefon": ("i.png", png(), "image/png")})
    assert r.status_code == 303
    z = web.znacka()
    assert (web.cesta.parent / z["logo"]).read_bytes() == SVG and (web.cesta.parent / z["ikony"] / "icon-512.png").is_file() and z["podtitul"] == "Ústí nad Labem"
    assert "Odebrat a kreslit štít" in web.get("/admin/vzhled").text
    assert web.post("/admin/vzhled", data=web.pole(podtitul="Ústí nad Labem", zrusit_logo="1")).status_code == 303 and web.znacka()["logo"] == "auto"


def test_page_says_what_is_wrong_and_changes_nothing(web):
    predtim = web.cesta.read_bytes()
    for pole, soubory, text, kod in ((web.pole(barva_odkazu="#ffcc00"), None, "špatně čitelná", 422), (web.pole(), None, "Nic se nezměnilo", 422), (web.pole(otisk="stary"), None, "mezitím", 409),
                                     (web.pole(), {"logo": ("l.svg", b"<svg onload='x'/>", "image/svg+xml")}, "skripty", 422)):
        r = web.post("/admin/vzhled", data=pole, files=soubory)
        assert r.status_code == kod and text in r.text
    assert web.cesta.read_bytes() == predtim and not (web.cesta.parent / "znacka").exists()
