"""Služby u vás as a section of the portal: a part of every street's page (petka.ulice.web) – the schools of a
house, the nearest pharmacy, stop or playground, where to take waste (docs/ZLEPSENI.md, 44). No page of its own."""

from ..section import Command, Section


def _update(a) -> int:
    import json

    from . import jobs
    print(json.dumps(jobs.update(), ensure_ascii=False))
    return 0


UPDATE = Command("okoli-update", "stáhne spádové školy podle adres (`sekce.okoli.skoly`)", _update)


def _commands() -> list:
    """Nothing to download without schools in the configuration: places come with the section Místa."""
    from .nastaveni import nacti
    return [UPDATE] if nacti().skoly else []


SECTION = Section("okoli", "Služby u vás", "Služby u vás", "Která škola, lékárna a zastávka je nejblíž?", "live", listed=False, commands=_commands)
