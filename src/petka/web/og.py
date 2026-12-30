"""Share images (Open Graph, 1200×630) per page: the portal's brand with the page's own title.

The base is drawn from the configuration: the brand colour, the shield with the portal's name, below
the title its address and whose open data it is. A town with its own picture (`znacka.ikony`, og.png)
keeps it: the block of its headline is painted over and gets the section name and the page title.
"""

import io
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from . import ikony
from .ikony import WHITE, Znacka, font

SOFT = (255, 214, 214)                 # kicker: white on the default red, toned down

LEFT, RIGHT = 80, 1120                 # text column
HEADLINE = (60, 175, 1150, 470)        # the headline of an own base image, painted over
KICKER_Y = 190
TITLE_TOP, TITLE_BOTTOM = 246, 462     # title block; the foot starts at 486
TITLE_TOP_ALONE = 200                  # no kicker
SIZES = range(84, 47, -4)              # smaller is unreadable in a chat preview


def _soft(z: Znacka) -> tuple[int, int, int]:
    """The text colour toned down towards the background."""
    if z.barva == (222, 9, 28):
        return SOFT
    return tuple(round(0.84 * a + 0.16 * b) for a, b in zip(ikony.pismo_na(z.barva), z.barva))


def _sized(text: str, size: int, weight: int, width: int, pismo: str, least: int = 20) -> ImageFont.FreeTypeFont:
    while size > least and font(size, weight, pismo).getlength(text) > width:
        size -= 2
    return font(size, weight, pismo)


@lru_cache(maxsize=8)
def _base(z: Znacka) -> Image.Image:
    if (own := z.soubor(ikony.OG)):
        im = Image.open(own).convert("RGB")
        ImageDraw.Draw(im).rectangle(HEADLINE, fill=z.barva)
        return im
    ink, soft = ikony.pismo_na(z.barva), _soft(z)
    im = Image.new("RGB", (1200, 630), z.barva)
    d = ImageDraw.Draw(im)
    _font = lambda size, weight: font(size, weight, z.pismo)                              # noqa: E731
    x = LEFT
    if not z.vlastni:
        mark = ikony.stit(64, z.pismeno, ink, z.barva)
        im.paste(mark, (LEFT, 78), mark)
        x = 164
    head, _, last = z.nazev.rpartition(" ")        # the last word bold, as in the page's header
    size = 46
    while size > 24 and _font(size, 400).getlength(head + " ") + _font(size, 800).getlength(last) > RIGHT - x:
        size -= 2
    if head:
        d.text((x, 110), head + " ", font=_font(size, 400), fill=ink, anchor="lm")
        x += _font(size, 400).getlength(head + " ")
    d.text((x, 110), last, font=_font(size, 800), fill=ink, anchor="lm")
    d.text((LEFT, 548), z.web, font=_sized(z.web, 30, 600, 480, z.pismo), fill=ink, anchor="ls")
    d.text((RIGHT, 510), "Otevřená data", font=_font(28, 400), fill=soft, anchor="rs")
    d.text((RIGHT, 548), z.popisek, font=_sized(z.popisek, 28, 400, 520, z.pismo), fill=soft, anchor="rs")
    return im


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Greedy wrap; a one-letter word (v, s, k, a, …) stays with the next one, as Czech typesetting wants."""
    text = re.sub(r"(?<!\S)(\w) ", "\\1\u00a0", text)
    lines, line = [], ""
    for word in text.split(" "):
        trial = f"{line} {word}".strip()
        if font.getlength(trial) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line] if line else lines


def _fit(title: str, top: int, pismo: str = "bricolage") -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """Largest size whose wrapped lines fit the title block; at the smallest, the last line gets an ellipsis."""
    height = TITLE_BOTTOM - top
    f, lines, step = font(SIZES[-1], 800, pismo), [], 1
    for size in SIZES:
        f, step = font(size, 800, pismo), round(size * 1.05)
        lines = _wrap(title, f, RIGHT - LEFT)
        if len(lines) * step <= height and all(f.getlength(line) <= RIGHT - LEFT for line in lines):
            return f, lines, step
    keep = max(1, height // step)
    lines = lines[:keep]
    while lines[-1] and f.getlength(lines[-1] + " …") > RIGHT - LEFT:
        lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
    lines[-1] += " …"
    return f, lines, step


def render(title: str, kicker: str = "", z: Znacka | None = None) -> bytes:
    z = z or ikony.znacka()
    ink = WHITE if z.soubor(ikony.OG) else ikony.pismo_na(z.barva)
    im = _base(z).copy()
    d = ImageDraw.Draw(im)
    title = " ".join(title.split())
    if kicker and title.casefold().startswith(kicker.casefold()):
        kicker = ""                    # the title says it already
    if kicker:
        d.text((LEFT, KICKER_Y), kicker, font=font(34, 500, z.pismo), fill=_soft(z))
    top = TITLE_TOP if kicker else TITLE_TOP_ALONE
    f, lines, step = _fit(title, top, z.pismo)
    y = top
    for line in lines:
        d.text((LEFT, y), line, font=f, fill=ink)
        y += step
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


@lru_cache(maxsize=8)
def obecny(z: Znacka | None = None) -> bytes:
    """The portal's own image, for pages without one (an error page): an own og.png as it is."""
    z = z or ikony.znacka()
    if (own := z.soubor(ikony.OG)):
        return own.read_bytes()
    return render("Co se děje a rozhoduje ve městě" if z.popisek.startswith(("město", "obec")) else "Co se děje a rozhoduje v obvodě",
                  z=z)
