"""Command line of the portal (`usneseni <command>`, also installed as `petka`).

One argparse tree: the portal's own commands (`serve`, `bootstrap`) and the commands each
section supplies (petka.section.Command). `bootstrap` (the web pod's init container) runs
every section's bootstrap hook in the registry's order; a section decides itself whether its
part is best effort.
"""

import argparse
import ipaddress
import logging
import os
import sys

from .section import Command
from .sections import REGISTRY


def trusted_proxies() -> str:
    """`TRUSTED_PROXIES`: addresses and networks, separated by commas, whose X-Forwarded-For and
    X-Forwarded-Proto the web believes (`*` = anybody's). From others the headers are ignored, so a
    visitor can't pretend another address (the administration limits attempts by it)."""
    hosts = [h.strip() for h in os.environ.get("TRUSTED_PROXIES", "").split(",") if h.strip()]
    for h in hosts:
        try:
            h == "*" or ipaddress.ip_network(h)      # uvicorn would silently ignore a typo
        except ValueError as e:
            raise SystemExit(f"TRUSTED_PROXIES: {h!r} není IP adresa ani síť (např. 172.16.0.0/12): {e}") from None
    return "*" if "*" in hosts else ",".join(hosts) or "127.0.0.1"


def serve(a) -> None:
    import uvicorn
    # no access log: it would keep visitors' IP addresses next to their searches
    uvicorn.run("petka.web.app:app", host=a.host, port=a.port, proxy_headers=True,
                forwarded_allow_ips=trusted_proxies(), access_log=False)


def _serve_args(p) -> None:
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8080)


def bootstrap(a) -> None:
    for s in REGISTRY:
        if s.bootstrap:
            s.bootstrap()


def beh(a) -> int:
    from . import beh as runs
    return runs.run(a.uloha)


def _beh_args(p) -> None:
    from .beh.ulohy import BY_NAME
    p.add_argument("uloha", choices=sorted(BY_NAME))


def hlidac(a) -> int:
    from .beh import hlidac as watchdog
    return watchdog.main(a)


def scheduler(a) -> int:
    from .beh import scheduler as sch
    return sch.main(a)


def _scheduler_args(p) -> None:
    from .beh import scheduler as sch
    sch._args(p)


def config_cmd(a) -> int:
    from . import config
    if a.akce == "schema":
        print(config.schema_json())
        return 0
    try:
        c = config.load(a.soubor)
    except config.ConfigError as e:
        print(f"{e.path}: neplatná konfigurace", file=sys.stderr)
        for loc, msg in e.errors:
            print(f"  {loc or '(celek)'}: {msg}", file=sys.stderr)
        return 1
    u = c.uzemi
    print(f"OK {a.soubor or config.path()}: {c.portal.nazev}, {u.obec.nazev}, "
          f"obvodů {len(u.obvody)}, webů {len(u.weby) or 1}, orgánů {len(c.organy)}, "
          f"vypnuté sekce: {', '.join(k for k, s in c.sekce.items() if not s.zapnuto) or 'žádné'}")
    if c.sekce_zapnuta("rozpocet"):
        from .rozpocet import source as budget
        units = {o.id for o in c.uzemi.obvody} | {c.uzemi.obec.id}
        if not units & set(budget.UNITS):
            print("  pozor: sekce rozpocet zatím umí jen rozklikávací rozpočet Pardubic; "
                  "pro jiné město ji vypněte (sekce: rozpocet: {zapnuto: false})", file=sys.stderr)
    od = (getattr(c.sekce.get("usneseni"), "model_extra", None) or {}).get("od")
    if od:
        import datetime as dt
        try:
            dt.date.fromisoformat(str(od))
        except ValueError:
            print(f"  pozor: sekce.usneseni.od „{od}“ není datum RRRR-MM-DD", file=sys.stderr)
    # what a public launch needs and the schema can't require (empty in the examples on purpose)
    if not c.portal.kontakt:
        print("  pozor: portal.kontakt je prázdný (patička, stránka Soukromí, security.txt)", file=sys.stderr)
    if not c.portal.spravce:
        print("  pozor: portal.spravce je prázdný (správce osobních údajů na stránce Soukromí)", file=sys.stderr)
    from .web import ikony, podklad
    if c.portal.znacka.ikony != "auto" and not ikony.slozka(c.portal.znacka.ikony):
        print(f"  pozor: složka portal.znacka.ikony „{c.portal.znacka.ikony}“ není ve static/ ani vedle konfigurace, "
              "ikony se nakreslí", file=sys.stderr)
    for problem in podklad.stav(c):
        print(f"  pozor: {problem}", file=sys.stderr)
    from .beh.ulohy import nezname
    for name in nezname(c):
        print(f"  pozor: ulohy.{name} není žádná úloha (překlep, nebo zdroj bez rozvrhu?)", file=sys.stderr)
    return 0


def mesto(a) -> int:
    from . import mesto as town
    return town.main(a)


def mapa(a) -> int:
    from .web import podklad
    return podklad.prikaz(a)


def _mapa_args(p) -> None:
    from .web import podklad
    podklad.prikaz_args(p)


MODEL_TEXT = """187/21Z/26 Prodej pozemku p. č. 2646 v k. ú. Střekov
Zastupitelstvo městského obvodu po projednání A) schvaluje prodej pozemku p. č. 2646 o výměře 185 m2
v k. ú. Střekov za cenu 300.400 Kč, B) ukládá starostovi podepsat kupní smlouvu. T: 30. 11. 2026"""
MODEL_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["nazev", "shrnuti", "castka_kc"],
    "properties": {"nazev": {"type": "string", "description": "Výstižný název česky, do 10 slov."},
                   "shrnuti": {"type": "string", "description": "Jedna srozumitelná česká věta."},
                   "castka_kc": {"type": "integer", "description": "Částka v Kč."}}}


def model_cmd(a) -> int:
    """One small question to the model the environment chooses: is the key right, does it keep the
    schema, how is its Czech (docs/NASAZENI.md, krok 3). Before hundreds of documents go there."""
    import time
    from pathlib import Path

    from . import llm
    if p := llm.problem():
        print(f"Model není nastavený: {p}", file=sys.stderr)
        return 1
    m = llm.default()
    print(f"model: {m.model_id} ({m.backend}{', ' + m.base_url if hasattr(m, 'base_url') else ''})")
    system = "Jsi redaktor městského portálu. Popiš usnesení věcně a srozumitelně česky, nic si nevymýšlej."
    t = time.monotonic()
    usage = llm.track_usage()
    try:
        out = m.structured(system, MODEL_TEXT, MODEL_SCHEMA, effort="low", max_tokens=8000)
        ok = out["castka_kc"] == 300400
        print(f"odpověď: {out['nazev']}\n         {out['shrnuti']}\nčástka:  {out['castka_kc']} Kč"
              f" ({'správně' if ok else 'ŠPATNĚ, má být 300400'})")
        if a.pdf:
            schema = {"type": "object", "additionalProperties": False, "required": ["obsah"],
                      "properties": {"obsah": {"type": "string", "description": "O čem dokument je, jedna věta."}}}
            print("PDF:     " + m.structured_files(system, "O čem je příloha?", [Path(a.pdf)], schema,
                                                   effort="low", max_tokens=8000)["obsah"])
    except Exception as e:  # noqa: BLE001 (whatever the service says is the answer here)
        print(f"Model neodpověděl správně: {e}", file=sys.stderr)
        return 1
    tokens = f", tokenů {usage['input']} + {usage['output']}" if usage["calls"] else ""
    print(f"v pořádku za {time.monotonic() - t:.1f} s{tokens}" if ok else "model odpovídá, ale nepřesně: vyzkoušejte lepší")
    return 0 if ok else 1


def _model_args(p) -> None:
    p.add_argument("--pdf", help="vyzkoušet i čtení přílohy (karty úřední desky)")


def _mesto_args(p) -> None:
    from . import mesto as town
    town.args(p)


def _config_args(p) -> None:
    p.add_argument("akce", choices=["validate", "schema"], help="validate: zkontroluje soubor, schema: vypíše JSON Schema")
    p.add_argument("soubor", nargs="?", help="cesta ke konfiguraci (výchozí: PETKA_CONFIG nebo config/portal.yaml)")


PORTAL = [
    Command("config", "check the configuration file or print its JSON Schema (petka.config)", config_cmd, _config_args),
    Command("mesto", "print the uzemi block of a new town's configuration from RÚIAN (docs/NOVE-MESTO.md)", mesto, _mesto_args),
    Command("mapa", "the base map: what the web uses, or cut the town out of Protomaps (docs/NASAZENI.md, krok 5)", mapa, _mapa_args),
    Command("model", "ask the configured AI model one small question: key, schema, Czech (docs/NASAZENI.md)",
            model_cmd, _model_args),
    Command("bootstrap", "init container: seed volume from image, load changes", bootstrap),
    Command("serve", "run the web app, API and MCP server", serve, _serve_args),
    Command("beh", "run a scheduled task: record the run, notify, report errors to GlitchTip (petka.beh)",
            beh, _beh_args),
    Command("hlidac", "check that every scheduled task ran; heartbeat to Uptime Kuma", hlidac),
    Command("scheduler", "run the scheduled tasks and sources on their schedules (without Kubernetes; petka.beh.scheduler)",
            scheduler, _scheduler_args),
]


def commands() -> list[Command]:
    out = []
    for s in REGISTRY:
        if s.commands:
            out += s.commands()
    return out + PORTAL


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="usneseni")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in commands():
        p = sub.add_parser(c.name, help=c.help)
        c.args(p)
        p.set_defaults(run=c.run)
    return ap


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    a = parser().parse_args(argv)
    # GlitchTip from the first line: a crash at start-up or outside a job's units is reported too
    from .beh import sentry_init
    sentry_init(a.cmd)
    sys.exit(a.run(a) or 0)


if __name__ == "__main__":
    main()
