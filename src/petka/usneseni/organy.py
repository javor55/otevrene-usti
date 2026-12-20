"""How texts name the organs whose resolutions the section holds (from `organy` of the configuration).

The data keep the codes zmo (an assembly) and rmo (a council) for any town (petka.config.Organ.body);
the prompts for the model and the pages name the organ as the configuration does: „Zastupitelstvo
města Ústí nad Labem (ZM)“, „Rada městského obvodu Pardubice V (RMO)“.
"""

from .. import config

_GEN = {"Zastupitelstvo": "Zastupitelstva", "Rada": "Rady"}


def get(oid: str | None) -> config.Organ | None:
    """The organ of this id (meetings and resolutions carry it, petka.usneseni.build)."""
    return next((o for o in config.get().organy if o.id == oid), None)


def organ(body: str) -> config.Organ | None:
    """The web's own assembly or council (zmo | rmo): the one of the web's unit, else the first."""
    from .. import obvody
    of = [o for o in config.get().organy if o.body == body]
    return next((o for o in of if o.jednotka == obvody.DEFAULT.id), of[0] if of else None)


def primary(oid: str | None) -> bool:
    """Is it an organ of the unit the web is about? Its resolutions keep the bare number in their
    address (154-2025-z); the others' get the organ's id in front, numbers repeat between organs."""
    from .. import obvody
    o = get(oid)
    return o is None or o.jednotka == obvody.DEFAULT.id


def resolution_uid(oid: str | None, number_slug: str) -> str:
    return number_slug if primary(oid) else f"{oid}-{number_slug}"


def _of(key: str) -> config.Organ | None:
    """By the organ's id (meetings carry it), else by its type zmo | rmo (the web's own organ)."""
    return get(key) or organ(key)


def nazev(body: str) -> str:
    """„Zastupitelstvo města Ústí nad Labem“; without the organ in the configuration just „Zastupitelstvo“.
    `body`: the organ's id or its type zmo | rmo (also zkratka, genitiv)."""
    o = _of(body)
    return o.nazev if o else ("Rada" if body == "rmo" else "Zastupitelstvo")


def zkratka(body: str) -> str:
    """„ZM“, „RMO“: the organ's id in capitals, as the documents abbreviate it."""
    o = _of(body)
    return (o.zkratka or o.id.upper()) if o else body.upper()


def genitiv(body: str) -> str:
    """„Zastupitelstva města Ústí nad Labem“ (the first word declined)."""
    first, _, rest = nazev(body).partition(" ")
    return f"{_GEN.get(first, first)} {rest}".strip()


def vsechny_genitiv() -> str:
    """„Zastupitelstva města … (ZM) nebo Rady města … (RM)“: the organs that have resolutions."""
    bodies = [b for b in ("zmo", "rmo") if organ(b)] or ["zmo", "rmo"]
    return " nebo ".join(f"{genitiv(b)} ({zkratka(b)})" for b in bodies)
