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

HERE = Path(__file__).parent
FONT = HERE / "fonts" / "BricolageGrotesque.ttf"     # full TTF (OFL): the web fonts are woff2 subsets
WHITE, INK = (255, 255, 255), (25, 28, 31)           # --ink of the pages

FILES = {"favicon.ico": None, "apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512}
OG = "og.png"                                        # 1200 × 630


@dataclass(frozen=True)
class Znacka:
    nazev: str
    pismeno: str
    barva: tuple[int, int, int]
    popisek: str = ""              # "město Ústí nad Labem"
    web: str = ""                  # "otevreneusti.cz"
    slozka: Path | None = None     # the town's own files

    def soubor(self, name: str) -> Path | None:
        p = self.slozka / name if self.slozka else None
        return p if p and p.is_file() else None


def rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def hexa(c: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*c)


def _luminance(c) -> float:
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (x / 255 for x in c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a, b) -> float:
    """The WCAG contrast ratio."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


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


def pismeno(p: config.Portal) -> str:
    return (p.zkratka.strip() or p.nazev.strip() or "?")[0].upper()


@cache
def znacka() -> Znacka:
    p, unit = config.get().portal, obvody.DEFAULT
    return Znacka(unit.brand, pismeno(p), rgb(p.znacka.barva), unit.label,
                  (urlsplit(p.url).hostname or "").removeprefix("www."), slozka(p.znacka.ikony))


@lru_cache(maxsize=32)
def font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size)
    f.set_variation_by_axes([min(96, max(12, size)), weight, 100])     # optical size, weight, width
    return f


def _bezier(*p):
    n = len(p) - 1
    for i in range(1, 25):
        t, q = i / 24, list(p)
        for k in range(n):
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
