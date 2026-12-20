"""How texts name the organs whose resolutions the section holds (from `organy` of the configuration).

The data keep the codes zmo (an assembly) and rmo (a council) for any town (petka.config.Organ.body);
the prompts for the model and the pages name the organ as the configuration does: „Zastupitelstvo
města Ústí nad Labem (ZM)“, „Rada městského obvodu Pardubice V (RMO)“.
"""

from .. import config

_GEN = {"Zastupitelstvo": "Zastupitelstva", "Rada": "Rady"}


def organ(body: str) -> config.Organ | None:
    return next((o for o in config.get().organy if o.body == body), None)


def nazev(body: str) -> str:
    """„Zastupitelstvo města Ústí nad Labem“; without the organ in the configuration just „Zastupitelstvo“."""
    o = organ(body)
    return o.nazev if o else ("Rada" if body == "rmo" else "Zastupitelstvo")


def zkratka(body: str) -> str:
    """„ZM“, „RMO“: the organ's id in capitals, as the documents abbreviate it."""
    o = organ(body)
    return (o.id if o else body).upper()


def genitiv(body: str) -> str:
    """„Zastupitelstva města Ústí nad Labem“ (the first word declined)."""
    first, _, rest = nazev(body).partition(" ")
    return f"{_GEN.get(first, first)} {rest}".strip()


def vsechny_genitiv() -> str:
    """„Zastupitelstva města … (ZM) nebo Rady města … (RM)“: the organs that have resolutions."""
    bodies = [b for b in ("zmo", "rmo") if organ(b)] or ["zmo", "rmo"]
    return " nebo ".join(f"{genitiv(b)} ({zkratka(b)})" for b in bodies)
