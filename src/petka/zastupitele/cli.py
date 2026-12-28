"""Commands of the section Zastupitelé (`petka zastupitele-…`)."""

import json

from ..section import Command


def update(a) -> int:
    from . import jobs
    if a.jen_nahrat:
        from .. import db
        db.migrate()
        print(json.dumps(jobs.nahrat(), ensure_ascii=False))
        return 0
    r = jobs.update()
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 1 if r["chyby"] else 0


COMMANDS = [
    Command("zastupitele-update", "stáhne složení zastupitelstva a rady, hlasování podle jmen a účast (`organy[].clenove`) a uloží je",
            update, lambda p: p.add_argument("--jen-nahrat", action="store_true", help="nic nestahovat, jen znovu naplnit databázi ze stažených souborů")),
]
