"""The portal's brand as pictures: the shield with the first letter of the short name, in the brand
colour (`portal.znacka.barva`), drawn for the browser tab, the phone's home screen and share images.

`portal.znacka.ikony` names a folder with a town's own files (in static/, or next to the
configuration file); what the folder doesn't have is drawn.
"""

import io
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageDraw, ImageFont

from .. import config, obvody
from ..spolecne.barvy import hexa, kontrast, rgb  # noqa: F401  (hexa: petka.web.app)

HERE = Path(__file__).parent
# full TTF (OFL): the web fonts are woff2 subsets
FONTY = {"bricolage": HERE / "fonts" / "BricolageGrotesque.ttf", "roboto": HERE / "fonts" / "Roboto.ttf"}
WHITE, INK = (255, 255, 255), (25, 28, 31)           # --ink of the pages

FILES = {"favicon.ico": None, "apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512}
TYPY = {".svg": "image/svg+xml", ".png": "image/png"}            # what a logo may be
OG = "og.png"                                        # 1200 × 630


@dataclass(frozen=True)
class Znacka:
    nazev: str
    pismeno: str
    barva: tuple[int, int, int]
    popisek: str = ""              # "město Ústí nad Labem"
    web: str = ""                  # "otevreneusti.cz"
    slozka: Path | None = None     # the town's own files
    pismo: str = "bricolage"
    vlastni: bool = False          # its own logo: the drawn shield would be a second one

    def soubor(self, name: str) -> Path | None:
        p = self.slozka / name if self.slozka else None
        return p if p and p.is_file() else None


def pismo_na(barva) -> tuple[int, int, int]:
    """White on the brand colour, or ink where white wouldn't be readable (yellow, light green)."""
    return WHITE if kontrast(WHITE, barva) >= 3 else INK


def pismeno_na_bile(barva) -> tuple[int, int, int]:
    return barva if kontrast(WHITE, barva) >= 3 else INK


def slozka(path: str) -> Path | None:
    """The folder of `znacka.ikony`: in static/, or next to the configuration file."""
    if path == "auto":
        return None
    return next((d for d in (HERE / "static" / path, config.path().parent / path) if d.is_dir()), None)


def soubor(path: str) -> Path | None:
    """The file of `znacka.logo` or `favicon` next to the configuration file. None: `auto`, a file in static/, or gone."""
    if path == "auto" or (HERE / "static" / path).is_file():
        return None
    koren = config.path().parent.resolve()
    p = (koren / path).resolve()
    return p if p.is_relative_to(koren) and p.suffix.lower() in TYPY and p.is_file() else None


def pismeno(p: config.Portal) -> str:
    return (p.zkratka.strip() or p.nazev.strip() or "?")[0].upper()


@cache
def znacka() -> Znacka:
    p, unit = config.get().portal, obvody.DEFAULT
    return Znacka(unit.brand, pismeno(p), rgb(p.znacka.barva), unit.label,
                  (urlsplit(p.url).hostname or "").removeprefix("www."), slozka(p.znacka.ikony),
                  p.znacka.pismo, soubor(p.znacka.logo) is not None)


@lru_cache(maxsize=64)
def font(size: int, weight: int, pismo: str = "bricolage") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONTY[pismo]), size)
    if pismo == "roboto":
        f.set_variation_by_axes([min(700, weight), 100])                   # weight, width
    else:
        f.set_variation_by_axes([min(96, max(12, size)), weight, 100])     # optical size, weight, width
    return f


def _bezier(*p):
    n = len(p) - 1
    for i in range(1, 25):
        t, q = i / 24, list(p)
        for _ in range(n):
            q = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(q, q[1:])]
        yield q[0]


# the outline of /znacka.svg in its 64 × 64 box: M6 5 Q32 2 58 5 L58 31 C58 46 47 55 32 61 C17 55 6 46 6 31 Z
_STIT = [(6, 5), *_bezier((6, 5), (32, 2), (58, 5)), (58, 31), *_bezier((58, 31), (58, 46), (47, 55), (32, 61)),
         *_bezier((32, 61), (17, 55), (6, 46), (6, 31))]


def stit(size: int, letter: str, plocha, pismo) -> Image.Image:
    """The shield, `size` px square on a transparent background."""
    k = 4                                  # drawn larger and reduced: smooth edges
    im = Image.new("RGBA", (size * k, size * k), (*plocha, 0))
    d = ImageDraw.Draw(im)
    u = size * k / 64
    d.polygon([(x * u, y * u) for x, y in _STIT], fill=(*plocha, 255))
    f = font(round(38 * u), 800)
    x0, y0, x1, y1 = d.textbbox((0, 0), letter, font=f)
    d.text((32 * u - (x0 + x1) / 2, 30 * u - (y0 + y1) / 2), letter, font=f, fill=(*pismo, 255))
    return im.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=32)
def ikona(name: str, z: Znacka | None = None) -> bytes:
    """One of FILES."""
    z = z or znacka()
    if (own := z.soubor(name)):
        return own.read_bytes()
    size, buf = FILES[name], io.BytesIO()
    if (velka := z.soubor("icon-512.png")):              # one own picture is enough for all of them
        im = Image.open(velka).convert("RGBA")
        if size is None:
            im.resize((48, 48), Image.LANCZOS).save(buf, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])
        else:
            bila = Image.new("RGBA", im.size, (*WHITE, 255))
            Image.alpha_composite(bila, im).convert("RGB").resize((size, size), Image.LANCZOS).save(buf, "PNG", optimize=True)
        return buf.getvalue()
    if size is None:
        big = stit(48, z.pismeno, z.barva, pismo_na(z.barva))
        big.save(buf, "ICO", sizes=[(16, 16), (32, 32), (48, 48)],
                 append_images=[stit(s, z.pismeno, z.barva, pismo_na(z.barva)) for s in (16, 32)])
    else:                                  # a phone cuts its own shape out of it: white around the shield
        im = Image.new("RGB", (size, size), WHITE)
        s = round(size * 0.77)
        mark = stit(s, z.pismeno, z.barva, pismo_na(z.barva))
        im.paste(mark, ((size - s) // 2, (size - s) // 2), mark)
        im.save(buf, "PNG", optimize=True)
    return buf.getvalue()
