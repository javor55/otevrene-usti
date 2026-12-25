"""Commands of the usnesení section (`petka <command>`, also `usneseni <command>`)."""

import logging
import sys

from ..section import Command
from . import pipeline, store

log = logging.getLogger(__name__)


def _fetch_args(p):
    p.add_argument("--only")
    p.add_argument("--force", action="store_true")


def _ids(p):
    p.add_argument("ids", nargs="*")


def _process_args(p):
    _ids(p)
    p.add_argument("--nejvyse", type=int, metavar="N", help="na zkoušku jen N nejnovějších jednání a hned na web")


def _id(p):
    p.add_argument("id")


def fetch(a):
    from ..beh import current
    failures: list[str] = []
    changed = pipeline.fetch(only=a.only, force=a.force, failures=failures)
    print("\n".join(changed))
    texts = sum(store.text_path(m).exists() for m in pipeline.meeting_ids())
    current().souhrn(f"nových nebo změněných {len(changed)}, staženo celkem {texts} jednání")
    for f in failures:
        current().chyba(f)
    if failures:
        print("\n".join(failures), file=sys.stderr)
        sys.exit(1)


def status(a):
    for mid in pipeline.meeting_ids():
        src = pipeline.source(mid)
        t = store.text_path(mid).exists()
        print(f"{mid:24} text={'y' if t else ('SCAN' if src.get('needs_transcription') else 'n')}"
              f" parse={'y' if t and store.extracted(mid, 'parse') else 'n'}"
              f" enrich={'y' if t and store.extracted(mid, 'enrich') else 'n'}")


def check(a):
    bad = 0
    for mid in a.ids or pipeline.meeting_ids():
        m = pipeline.meeting(mid)
        if m is None:
            print(f"{mid}: not parsed")
            continue
        bad += m.status != "ok"
        print(pipeline.summarize(m))
    sys.exit(1 if bad else 0)


def process(a):
    from .. import llm
    from ..beh import current, zivot
    # without a model the documents without votes still get split (titles and summaries wait)
    enrich = pipeline.can_enrich()
    todo = [mid for mid in a.ids or pipeline.meeting_ids()
            if not (store.extracted(mid, "parse") and (store.extracted(mid, "enrich") or not enrich))]
    if a.nejvyse is not None:                # a trial: the newest meetings, on the web right away
        ready = sorted((m for m in todo if store.text_path(m).exists()), key=lambda m: pipeline.source(m).get("date") or "",
                       reverse=True)
        if not enrich:
            sys.exit("Jazykový model není nastavený, není co zkoušet (docs/NASAZENI.md, Která AI).")
        todo = ready[:a.nejvyse]
        if not todo:
            current().souhrn("Není co zkoušet: žádné stažené jednání nečeká na zpracování.")
            return
        current().zbyva(len(ready) - len(todo), len(todo))
    for i, mid in enumerate(todo, 1):
        current().postup(i, len(todo), mid)
        try:
            m = pipeline.process(mid, via=llm.default().backend if enrich else "plain", enrich=enrich)
        except Exception as e:
            if llm.service_down(e):
                zivot.model_nejede(llm.duvod(e))
                log.error("%s: %s", mid, e)
                current().chyba(f"model nejede: {llm.duvod(e)}")
                return 1
            raise
        if enrich:
            zivot.model_jede()
        print(pipeline.summarize(m))
    if a.nejvyse is not None:
        from . import jobs
        jobs.load(todo)
        current().souhrn("Hotovo a na webu: " + ", ".join(todo))


def _agent_prepare(stage):
    def run(a):
        print(getattr(pipeline, f"agent_prepare_{stage}")(a.id))
    return run


def _agent_accept(stage):
    def run(a):
        ok, report = getattr(pipeline, f"agent_accept_{stage}")(a.id)
        print(("ACCEPTED\n" if ok else "REJECTED\n") + report)
        sys.exit(0 if ok else 1)
    return run


def _job(name):
    def run(a):
        from . import jobs
        getattr(jobs, name)(*([a.ids] if name == "load" else []))
    return run


COMMANDS = [
    Command("fetch", "projde stránky orgánů (organy[].zapisy), stáhne nová PDF a vytáhne z nich text", fetch, _fetch_args),
    Command("process", "rozebere a doplní jazykovým modelem jednání, která ještě nejsou zpracovaná", process, _process_args),
    Command("check", "sestaví jednání z uložených výsledků a vypíše nesrovnalosti", check, _ids),
    Command("status", "u kterých jednání je text, rozbor a doplnění", status),
    *[c for stage in ("parse", "enrich") for c in (
        Command(f"agent-prepare-{stage}", f"zapíše zadání pro ruční zpracování agentem, krok {stage} (docs/agent-backfill.md)", _agent_prepare(stage), _id),
        Command(f"agent-accept-{stage}", f"zkontroluje a uloží výsledek work/<id>/{stage}.json", _agent_accept(stage), _id))],
    Command("load", "znovu naplní databázi usnesení z datové složky", _job("load"), _ids),
    Command("embed", "dopočítá chybějící embeddingy pro hledání podle významu", _job("embed")),
    Command("export", "zapíše soubory otevřených dat", _job("export")),
    Command("update", "celý běh usnesení: fetch, process, load, embed, export", _job("update")),
]
