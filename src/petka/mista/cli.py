"""Commands of the místa section (`petka mista-…`)."""

import json
from pathlib import Path

from ..section import Command


def _args(p) -> None:
    p.add_argument("--soubor", type=Path, help="read a saved Overpass answer (JSON) instead of asking Overpass")
    p.add_argument("--force", action="store_true", help="store even when the 70 %% guard would refuse the build")


def update(a) -> int:
    from . import jobs
    report = jobs.update(a.soubor, force=a.force)
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    return 1 if report["failures"] else 0


def _doplnky_args(p) -> None:
    p.add_argument("--jen", help="only these sources, comma separated (mesto, alltheplaces, web)")


def doplnky(a) -> int:
    from . import doplnky as d
    only = tuple(x.strip() for x in a.jen.split(",")) if a.jen else d.SOURCES
    report = d.update(only)
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    return 1 if report["failures"] else 0


COMMANDS = [
    Command("mista-update",
            "stáhne místa ve městě z OpenStreetMap; export, který se scvrkl pod 70 %%, odmítne",
            update, _args),
    Command("mista-doplnky",
            "doplní otevírací doby místům, která je v OSM nemají (All The Places, weby míst, vlastní seznam sekce.mista.hodiny)",
            doplnky, _doplnky_args),
]
