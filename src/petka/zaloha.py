"""`petka zaloha`: everything a portal needs to start elsewhere, in one file (docs/NASAZENI.md, Zálohy).

    db.sql          the whole database (pg_dump)
    data/           cards, results of the language model, sources – what would cost money or work again
    konfigurace/    the configuration and its history

Left out is what downloads again by itself (PDFs of the minutes, the base map) and `.env`: the
container doesn't see the file, and passwords should not travel with the data. The last files (`zalohy.nechat`)
stay in `DATA_DIR/zalohy/`. That is the same disk as the portal, so they also have to be copied
elsewhere: /admin/zalohy offers them for download. The passwords typed into the administration (table `tajne`) are left out too.
"""

import datetime as dt
import logging
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from . import config
from .spolecne import cas

log = logging.getLogger(__name__)

DATA = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
SLOZKA = DATA / "zalohy"
VYNECHAT = {"zalohy", "behy", "map", "usneseni/pdf"}         # under DATA
_NAZEV = re.compile(r"zaloha-\d{8}-\d{6}\.tar\.gz")


class Chyba(RuntimeError):
    pass


def _dump(cil: Path) -> None:
    from psycopg.conninfo import conninfo_to_dict

    from . import db
    p = conninfo_to_dict(db.URL)
    names = {"host": "PGHOST", "port": "PGPORT", "user": "PGUSER", "password": "PGPASSWORD", "dbname": "PGDATABASE"}
    env = {**os.environ, **{names[k]: str(v) for k, v in p.items() if k in names}}      # not in the arguments: `ps` shows them
    if not shutil.which("pg_dump"):
        raise Chyba("chybí program pg_dump (balík postgresql-client)")
    r = subprocess.run(["pg_dump", "--no-owner", "--exclude-table-data=tajne", "-f", str(cil)], env=env, capture_output=True, text=True, timeout=1800)
    if r.returncode:
        raise Chyba(f"pg_dump: {r.stderr.strip()[-500:]}")


def _bez(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    cesta = info.name.removeprefix("data").lstrip("/")
    return None if cesta in VYNECHAT or cesta.endswith(".tmp") else info


def _velikost() -> int:
    celkem = 0
    for root, dirs, files in os.walk(DATA):
        rel = os.path.relpath(root, DATA)
        dirs[:] = [d for d in dirs if os.path.normpath(os.path.join(rel, d)) not in VYNECHAT]
        for f in files:
            try:
                celkem += os.stat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return celkem


def vytvor(now: dt.datetime | None = None) -> Path:
    """Write a new backup, then drop the oldest; a failed one leaves nothing behind."""
    SLOZKA.mkdir(parents=True, exist_ok=True)
    potreba, volno = 2 * _velikost(), shutil.disk_usage(SLOZKA).free
    if volno < potreba:
        raise Chyba(f"málo místa na disku: volno {volno // 10**6} MB, záloha může potřebovat {potreba // 10**6} MB")
    cil = SLOZKA / f"zaloha-{now or cas.ted():%Y%m%d-%H%M%S}.tar.gz"
    with tempfile.TemporaryDirectory(dir=SLOZKA, prefix=".rozdelana-") as d:
        sql, archiv = Path(d) / "db.sql", Path(d) / "a.tar.gz"
        _dump(sql)
        os.close(os.open(archiv, os.O_CREAT | os.O_WRONLY, 0o600))
        with tarfile.open(archiv, "w:gz", compresslevel=6) as t:
            t.add(sql, "db.sql")
            t.add(DATA, "data", filter=_bez)
            cfg = config.path()
            t.add(cfg, "konfigurace/portal.yaml")
            historie = Path(os.environ.get("CONFIG_HISTORY") or cfg.parent / "historie")
            if historie.is_dir():
                t.add(historie, "konfigurace/historie")
            if (znacka := cfg.parent / "znacka").is_dir():          # the town's logo (/admin/vzhled)
                t.add(znacka, "konfigurace/znacka")
        archiv.replace(cil)
    smaz([z["nazev"] for z in seznam()[config.get().zalohy.nechat:]])
    return cil


def smaz(nazvy: list[str]) -> int:
    """Delete the backups of these names; how many there were. Nothing else in the folder can be named."""
    n = 0
    for nazev in nazvy:
        if p := soubor(nazev):
            p.unlink(missing_ok=True)
            n += 1
    return n


def misto() -> dict:
    """What takes the room, in bytes: {casti: [(name, size)], volno, celkem}. Only what the portal sees: its data and the database,
    not the system or Docker's images."""
    def velikost(p: Path) -> int:
        n = 0
        for root, _, files in os.walk(p):
            for f in files:
                try:
                    n += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
        return n
    zalohy, pdf, mapa, vse = velikost(SLOZKA), velikost(DATA / "usneseni" / "pdf"), velikost(DATA / "map"), velikost(DATA)
    casti = [("Zálohy", zalohy), ("Stažená PDF zápisů", pdf), ("Mapový podklad", mapa), ("Ostatní data portálu", max(0, vse - zalohy - pdf - mapa))]
    try:
        from . import db
        with db.pool().connection() as conn:
            casti.insert(1, ("Databáze", conn.execute("SELECT pg_database_size(current_database()) AS n").fetchone()["n"]))
    except Exception:
        log.warning("velikost databáze nejde zjistit")
    d = shutil.disk_usage(DATA)
    return {"casti": sorted(casti, key=lambda x: -x[1]), "volno": d.free, "celkem": d.total}


def seznam() -> list[dict]:
    """The backups, newest first: {nazev, kdy, velikost}."""
    try:
        files = sorted((f for f in SLOZKA.iterdir() if _NAZEV.fullmatch(f.name)), reverse=True)
    except OSError:
        return []
    return [{"nazev": f.name, "kdy": cas.mistni(dt.datetime.strptime(f.name[7:22], "%Y%m%d-%H%M%S")),
             "velikost": f.stat().st_size} for f in files]


def soubor(nazev: str) -> Path | None:
    p = SLOZKA / nazev
    return p if _NAZEV.fullmatch(nazev) and p.is_file() else None


def main(a=None) -> int:
    from .beh import current
    try:
        p = vytvor()
    except (Chyba, OSError, subprocess.TimeoutExpired) as e:
        log.error("záloha se nepovedla: %s", e)
        current().chyba(f"záloha se nepovedla: {e}")
        return 1
    text = f"{p.name}, {p.stat().st_size / 10**6:.1f} MB"
    print(text)
    current().souhrn(text)
    return 0
