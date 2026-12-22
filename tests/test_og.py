"""Share images: the title of the page itself, wrapped to fit the brand image."""

import io

from fastapi.testclient import TestClient
from PIL import Image

from petka.web import ikony, og
from petka.web.app import app


def test_render_fits_any_title():
    for title in ("Data a API", "Usnesení 262/2025 R: " + "velmi dlouhý název usnesení " * 12):
        im = Image.open(io.BytesIO(og.render(title, "Usnesení a hlasování")))
        assert im.size == (1200, 630)


def test_wrap_keeps_one_letter_words_with_the_next():
    lines = og._wrap("smlouvy o dílo s vítězným uchazečem v Pardubicích", og._font(84, 800), 520)
    assert len(lines) > 1 and not any(line.endswith((" o", " s", " v")) for line in lines)


def test_route_draws_only_existing_pages():
    c = TestClient(app)
    page = c.get("/pristupnost")
    assert 'content="https://otevrenapetka.cz/og/pristupnost.png"' in page.text
    r = c.get("/og/pristupnost.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert c.get("/og/neexistuje.png").status_code == 404
    for bad in ("/og/og/pristupnost.png.png", "/og/x/../og/pristupnost.png.png", "/og/%2e%2e/og/a.png.png"):
        assert c.get(bad).status_code == 404
    assert c.get("/og/pristupnost.png", headers={"x-petka-og": "1"}).status_code == 404


USTI = ikony.Znacka("Otevřené Ústí", "Ú", ikony.rgb("#0a5c8a"), "město Ústí nad Labem", "otevreneusti.cz")
DECIN = ikony.Znacka("Otevřený Děčín", "D", ikony.rgb("#ffcc00"), "město Děčín", "decin.example")
STATIC = ikony.HERE / "static" / "icons"


def test_a_town_without_own_files_gets_pictures_of_its_brand():
    for z in (USTI, DECIN):
        im = Image.open(io.BytesIO(og.render("Data a API", "Usnesení", z)))
        assert im.size == (1200, 630) and im.getpixel((5, 5)) == z.barva
        assert og.obecny(z) != (STATIC / "og.png").read_bytes()
        for name, size in ikony.FILES.items():
            data = ikony.ikona(name, z)
            assert data != (STATIC / name).read_bytes(), name
            im = Image.open(io.BytesIO(data))
            assert im.size == ((size, size) if size else (48, 48))
            assert im.convert("RGB").getpixel((im.width // 2, round(im.height * (0.2 if size else 0.12)))) == z.barva, name
    assert all(ikony.ikona(n, USTI) != ikony.ikona(n, DECIN) for n in ikony.FILES)
    assert {(16, 16), (32, 32), (48, 48)} == Image.open(io.BytesIO(ikony.ikona("favicon.ico", USTI))).info["sizes"]
    other = ikony.Znacka(**(vars(USTI) | {"pismeno": "X"}))
    assert ikony.ikona("icon-192.png", USTI) != ikony.ikona("icon-192.png", other)          # the letter is in it


def test_text_is_readable_on_a_light_brand_colour():
    assert ikony.pismo_na(ikony.rgb("#de091c")) == ikony.WHITE and ikony.pismo_na(ikony.rgb("#ffcc00")) == ikony.INK
    assert round(ikony.kontrast((0, 0, 0), (255, 255, 255))) == 21


def test_own_files_are_served_as_they_are(tmp_path):
    (tmp_path / "icon-192.png").write_bytes(b"vlastni")
    z = ikony.Znacka(**(vars(USTI) | {"slozka": tmp_path}))
    assert ikony.ikona("icon-192.png", z) == b"vlastni"
    assert ikony.ikona("icon-512.png", z) == ikony.ikona("icon-512.png", USTI)              # what is missing is drawn


def test_the_original_portal_keeps_its_pictures():
    c = TestClient(app)
    for url, name in (("/favicon.ico", "favicon.ico"), ("/apple-touch-icon.png", "apple-touch-icon.png"),
                      ("/icons/192.png", "icon-192.png"), ("/icons/512.png", "icon-512.png"), ("/og.png", "og.png")):
        assert c.get(url).content == (STATIC / name).read_bytes(), url
    assert c.get("/icons/100.png").status_code == 404
    assert "/og.png" in c.get("/neni").text
    assert [i["src"] for i in c.get("/site.webmanifest").json()["icons"]] == ["/icons/192.png", "/icons/512.png"]
