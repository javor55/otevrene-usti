"""Commands of the úřední deska section (`petka deska-…`)."""

import json
import logging

from .. import config
from ..section import Command

log = logging.getLogger(__name__)


def update(a=None) -> int:
    from . import jobs
    report = jobs.update()
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 1 if report["failures"] else 0


def load(a=None) -> int:
    from .. import db
    from . import digest
    digest.seed()
    db.migrate()
    with db.connect() as conn:
        with conn.transaction():
            n = digest.load(conn)
    print(json.dumps({"cards": n}))
    return 0


def _cards(fn_name: str, all_when_empty: bool = True):
    def run(a) -> int:
        from . import digest
        digest.Z_WEBU = getattr(a, "z_webu", False)
        report = getattr(digest, fn_name)(ids=a.ids or None) if all_when_empty else getattr(digest, fn_name)(a.ids)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 1 if any(isinstance(r, dict) and r.get("error") for r in report) else 0
    return run


def bootstrap() -> None:
    """The cards of the image into the database. Nothing is downloaded here: the web starts only after
    `petka bootstrap`, and with the town's web down (26. 12. 2026, every answer after 25 s) the portal
    stayed away for as long as the downloads took. The boards come with the task `deska`; a new portal
    with no notices yet asks the scheduler for it at once."""
    from .. import db
    from ..beh import pozadavky
    try:
        load()
        with db.connect() as conn:
            prazdna = not conn.execute("SELECT EXISTS (SELECT 1 FROM notices) AS x").fetchone()["x"]
        if prazdna:
            pozadavky.pridat("deska", "první spuštění")
    except Exception:
        log.exception("bootstrap: úřední deska not loaded")


PREVIEW = "{url}/admin/deska/{id}"


def _show(row: dict) -> None:
    """A finished card goes to the pages at once: a first run over hundreds of notices takes hours."""
    from .. import db
    from . import digest
    try:
        with db.connect() as conn, conn.transaction():
            digest.load(conn)
    except Exception:       # the card is saved; the load at the end of the run tries again
        log.exception("%s: card not loaded yet", row.get("id"))


def auto(a) -> int:
    """Write, check, publish or hold (digest.auto); tells the run (petka.beh) what came out and
    what waits for a person, and with a database at hand loads the cards right away."""
    import os

    from .. import llm
    from ..beh import current
    from . import digest
    if not llm.available():
        # a new town without a model: nothing to write, not a failure every few hours
        print(json.dumps({"skipped": "no model: ANTHROPIC_API_KEY, LLM_BACKEND=claude-cli or LLM_BACKEND+LLM_MODEL (docs/NASAZENI.md)", "failures": []}))
        return 0
    digest.Z_WEBU = getattr(a, "z_webu", False)
    report = digest.auto(ids=a.ids or None, done=_show if os.environ.get("DATABASE_URL") else None,
                         nejvyse=getattr(a, "nejvyse", None))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    b = current()
    by = lambda s: [r for r in report if r.get("state") == s]      # noqa: E731
    out, wait, err, joined = by("vydano"), by("ceka"), by("chyba"), by("pripojeno")
    bare = by("bez_dokumentu")
    parts = [f"vydáno {len(out)}"] + ([f"čeká {len(wait)}"] if wait else []) + \
        ([f"připojeno {len(joined)}"] if joined else []) + ([f"bez čitelného dokumentu {len(bare)}"] if bare else []) + ([f"chyba {len(err)}"] if err else [])
    b.souhrn(("Nic nového. " if not report else "") + ", ".join(parts) +
             "".join(f"\n✓ {r['id']}: {r.get('headline', '')}" for r in out))
    url = os.environ.get("PUBLIC_URL", config.get().portal.url).rstrip("/")
    for r in wait:
        why = "; ".join(r.get("why") or [])[:200]
        b.pozornost(f"{r['id']} {r.get('headline', '')}: {why}", url=PREVIEW.format(url=url, id=r["id"]))
    for r in err:
        b.chyba(f"{r['id']}: {r.get('error', '')}"[:500])
    if os.environ.get("DATABASE_URL") and (out or wait or joined):
        load()
    return 1 if err else 0


def pending(a=None) -> int:
    """Cards waiting for a person, as JSON."""
    from .cards import CardStore
    rows = [{"id": d["notice_id"], "headline": d.get("headline"),
             "issues": (d.get("quality") or {}).get("issues", [])}
            for d in CardStore().cards(published=False) if d.get("status") == "draft"]
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


def _ids(p):
    p.add_argument("ids", nargs="*", metavar="ID")


def _ids_web(p):
    _ids(p)
    p.add_argument("--z-webu", action="store_true",
                   help="oznámení číst z veřejného API portálu (PUBLIC_URL), i když je nastavená databáze")


def _ids_auto(p):
    _ids_web(p)
    p.add_argument("--nejvyse", type=int, metavar="N", help="na zkoušku jen N oznámení")


COMMANDS = [
    Command("deska-update", "stáhne úřední desky a uloží nová a změněná oznámení", update),
    Command("deska-auto", "napíše, ohodnotí a zveřejní karty nových oznámení; slabé počkají na člověka, "
                          "pozdní kopie se připojí ke své kartě",
            auto, _ids_auto),
    Command("deska-score", "ohodnotí zveřejněné karty (všechny, nebo zadané), nic dalšího nemění",
            _cards("rescore"), _ids_web),
    Command("deska-improve", "přepíše zveřejněné karty, které neprošly hodnocením; dobrý přepis kartu nahradí",
            _cards("improve"), _ids_web),
    Command("deska-drafts", "navrhne karty k vyvěšeným oznámením, která je nemají (nebo k zadaným)",
            _cards("drafts"), _ids_web),
    Command("deska-publish", "schválí návrhy karet; na webu je ukáže `deska-load`",
            _cards("publish", all_when_empty=False), _ids),
    Command("deska-reject", "zamítne návrhy karet (zůstanou uložené, aby se nenavrhly znovu)",
            _cards("reject", all_when_empty=False), _ids),
    Command("deska-cekajici", "vypíše karty, které čekají na člověka, jako JSON", pending),
    Command("deska-load", "nahraje karty ze složky do databáze", load),
]
