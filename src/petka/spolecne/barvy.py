"""Colours as the pages need them: is a text readable on a surface (WCAG), and the nearest darker shade that is."""

Rgb = tuple[int, int, int]


def rgb(hex_color: str) -> Rgb:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def hexa(c) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(round(v) for v in c))


def luminance(c) -> float:
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (x / 255 for x in c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a, b) -> float:
    """The WCAG contrast ratio."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def ztmav(barva: str, na: str, mez: float = 4.5) -> str:
    """The colour, darkened only as much as a text on `na` needs."""
    c, plocha = rgb(barva), rgb(na)
    for i in range(100, -1, -2):
        x = hexa(v * i / 100 for v in c)
        if kontrast(rgb(x), plocha) >= mez:
            return x
    return "#000000"


def smes(a: str, b: str, podil: float) -> str:
    """`podil` of `b` in `a`."""
    return hexa((1 - podil) * x + podil * y for x, y in zip(rgb(a), rgb(b)))
