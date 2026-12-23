"""`petka zdroj seznam | vyzkouset <id> | stahnout [<id>…]`."""

import json
import logging
import sys

from ..section import Command

log = logging.getLogger(__name__)


def _args(p) -> None:
    p.add_argument("akce", choices=["seznam", "vyzkouset", "stahnout"])
    p.add_argument("id", nargs="*", help="id zdrojů (vyzkouset: jeden; stahnout: výchozí všechny zapnuté)")
    p.add_argument("--force", action="store_true", help="stáhnout znovu a uložit i při velkém úbytku")
    p.add_argument("--limit", type=int, default=5, help="vyzkouset: kolik záznamů vypsat")


def run(a) -> int:
    from . import jobs
    if a.akce == "seznam":
        for z in jobs.zdroje():
            print(f"{z.id:24} {'zapnuto ' if z.zapnuto else 'vypnuto '} {z.druh:12} {z.stahovani.format:18} {z.nazev}")
        return 0
    if a.akce == "vyzkouset":
        if len(a.id) != 1:
            print("vyzkouset potřebuje právě jedno id zdroje", file=sys.stderr)
            return 2
        out = jobs.zkusit(jobs.podle_id(a.id[0]), limit=a.limit)
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 1 if out["chyba"] else 0
    from .. import db
    from ..beh import current
    todo = [jobs.podle_id(i) for i in a.id] if a.id else [z for z in jobs.zdroje() if z.zapnuto]
    failed, done = 0, []
    db.migrate()
    with db.connect() as conn:
        for z in todo:
            try:
                r = jobs.stahnout(z, conn, force=a.force)
                log.info("%s: %s", z.id, r)
                done.append(f"{z.id}: beze změny" if r.nezmeneno else
                            f"{z.id}: {r.pocet} záznamů, nové {r.nove}, změněné {r.zmenene}, sejmuté {r.sejmute}")
            except Exception as e:
                failed += 1
                log.error("%s: %s", z.id, e)
                current().chyba(f"{z.id}: {e}")     # under `petka beh`: in the run's record and alert
    if done and not failed:
        current().souhrn("; ".join(done))
    return 1 if failed else 0


COMMANDS = [Command("zdroj", "zdroje z konfigurace: seznam, vyzkoušet (bez databáze), stáhnout (docs/ZDROJE.md)",
                    run, _args)]
