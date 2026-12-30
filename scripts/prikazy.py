"""Write docs/PRIKAZY.md, the list of `petka` commands, from the commands themselves.

    uv run python scripts/prikazy.py > docs/PRIKAZY.md

tests/test_dokumentace.py fails when the file is out of date.
"""

import argparse
import os
from pathlib import Path

HLAVICKA = """# Příkazy `petka`

Soubor vytváří `scripts/prikazy.py` z nápovědy příkazů, ručně ho neupravujte.

V docker-compose se příkaz pouští v běžícím kontejneru, např. `docker compose exec web petka config validate`,
při místním vývoji `uv run petka …`. Podrobnosti dá `petka <příkaz> --help`. Příkaz `usneseni` je starší jméno téhož.
Většinu úloh spouští sám plánovač a jdou pustit i tlačítkem v `/admin/ulohy`.
"""
SKUPINY = {
    "Provoz": ("serve", "scheduler", "bootstrap", "beh", "hlidac", "zdravi", "zaloha"),
    "Konfigurace a nové město": ("config", "mesto", "mapa", "zdroj", "model"),
    "Usnesení": ("update", "fetch", "process", "check", "status", "load", "embed", "export",
                 "agent-prepare-parse", "agent-accept-parse", "agent-prepare-enrich", "agent-accept-enrich"),
    "Zastupitelé": ("zastupitele-update",),
    "Úřední deska": ("deska-update", "deska-auto", "deska-drafts", "deska-cekajici", "deska-publish", "deska-reject",
                     "deska-score", "deska-improve", "deska-load"),
    "Ostatní sekce": ("rozpocet-update", "rozpocet-kapitoly", "doprava-update", "ulice-update", "mista-update",
                      "mista-doplnky", "okoli-update", "muj-prehled-push", "muj-prehled-email", "muj-prehled-vapid"),
}


def _argumenty(command) -> str:
    p = argparse.ArgumentParser(add_help=False)
    command.args(p)
    out = []
    for a in p._actions:
        value = a.metavar or ("|".join(map(str, a.choices)) if a.choices else a.dest)
        if not a.option_strings:
            out.append(value if a.nargs is None else f"[{value} …]" if a.nargs in ("*", "+") else f"[{value}]")
        else:
            out.append(f"[{a.option_strings[0]}]" if a.nargs == 0 else f"[{a.option_strings[0]} {value}]")
    return " ".join(out)


def text() -> str:
    from petka import cli
    # off in the original portal's configuration
    from petka.okoli.section import UPDATE
    from petka.zastupitele.cli import COMMANDS as ZASTUPITELE
    commands = {c.name: c for c in [*cli.commands(), *ZASTUPITELE, UPDATE]}
    grouped = [n for names in SKUPINY.values() for n in names]
    if set(grouped) != set(commands):
        raise SystemExit(f"scripts/prikazy.py: doplňte skupinu příkazů {sorted(set(grouped) ^ set(commands))}")
    out = [HLAVICKA]
    for skupina, names in SKUPINY.items():
        out.append(f"## {skupina}\n\n| Příkaz | Co dělá |\n|---|---|")
        for n in names:
            usage = f"petka {n} {_argumenty(commands[n])}".strip().replace("|", "\\|")
            out.append(f"| `{usage}` | {commands[n].help.replace('%%', '%').replace('|', chr(92) + '|')} |")
        out[-1] += "\n"
    return "\n".join(out).rstrip() + "\n"


if __name__ == "__main__":
    # the original portal has every section but Zastupitelé on, so nearly every command
    os.environ["PETKA_CONFIG"] = str(Path(__file__).resolve().parents[1] / "config" / "priklady" / "pardubice-mo5.yaml")
    print(text(), end="")
