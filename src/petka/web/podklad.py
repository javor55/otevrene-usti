"""The base map (a Protomaps extract, `.pmtiles`): where it is, whether it is usable, its download.

The file belongs to the data, not to the image: it is looked for in `DATA_DIR/map/` first, then in
static/ (the original portal has its own there). The web serves whichever it finds at
/mapa/podklad.pmtiles; without one the maps show the places on an empty background and say so.
"""

import datetime as dt
import logging
import os
import shutil
import struct
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .. import config
from ..usneseni.store import ROOT

log = logging.getLogger("petka.mapa")
URL = "/mapa/podklad.pmtiles"
STATIC = Path(__file__).parent / "static"
BUILDS = "https://build.protomaps.com/{}.pmtiles"
# the server refuses the default "Python-urllib/…" with 403, so the tool says what it is
HEADERS = {"User-Agent": "mapovy-podklad/1"}
MAXZOOM = 15


@dataclass(frozen=True)
class Podklad:
    soubor: Path
    obalka: tuple[float, float, float, float]
    velikost: int
    verze: str

    @property
    def url(self) -> str:
        return f"{URL}?v={self.verze}"

    def pokryva(self, box) -> bool:
        w, s, e, n = self.obalka
        return w <= box[0] + 1e-3 and s <= box[1] + 1e-3 and e >= box[2] - 1e-3 and n >= box[3] - 1e-3


def cile(cfg=None) -> Path:
    """Where the download puts the file."""
    return Path(os.environ.get("DATA_DIR", ROOT / "data")) / "map" / Path((cfg or config.get()).uzemi.mapa.pmtiles).name


def mista(cfg=None) -> list[Path]:
    return [cile(cfg), STATIC / (cfg or config.get()).uzemi.mapa.pmtiles]


def cti(p: Path) -> Podklad:
    """The file as a base map; ValueError says what is wrong with it."""
    st = p.stat()
    with p.open("rb") as f:
        head = f.read(127)
    if len(head) < 127 or head[:8] != b"PMTiles\x03":
        raise ValueError("není to soubor PMTiles verze 3")
    offsets = struct.unpack("<8Q", head[8:72])
    if max(a + b for a, b in zip(offsets[::2], offsets[1::2])) > st.st_size:
        raise ValueError("soubor není celý (přerušené stahování nebo kopírování)")
    box = tuple(x / 1e7 for x in struct.unpack("<iiii", head[102:118]))
    return Podklad(p, box, st.st_size, f"{st.st_mtime_ns // 10**6:x}{st.st_size:x}")


_seen: dict[tuple, Podklad | None] = {}


def podklad(cfg=None) -> Podklad | None:
    """The base map in use. A new file is noticed without a restart; a broken one is skipped and logged."""
    for p in mista(cfg):
        try:
            st = p.stat()
        except OSError:
            continue
        key = (str(p), st.st_mtime_ns, st.st_size)
        if key not in _seen:
            try:
                _seen[key] = cti(p)
            except (OSError, ValueError) as e:
                log.error("mapový podklad %s nejde použít: %s", p, e)
                _seen[key] = None
        if _seen[key]:
            return _seen[key]
    return None


def url() -> str:
    """For the maps' `data-tiles`; empty = no base map."""
    p = podklad()
    return p.url if p else ""


def stav(cfg=None) -> list[str]:
    """What is wrong with the base map (`petka config validate`, `petka mapa stav`); empty = nothing."""
    out = []
    for p in mista(cfg):
        if p.exists():
            try:
                cti(p)
            except (OSError, ValueError) as e:
                out.append(f"mapový podklad {p} nejde použít: {e}")
    p, box = podklad(cfg), (cfg or config.get()).uzemi.mapa.max
    if p is None:
        out.append(f"mapový podklad chybí (hledá se {' a '.join(str(x) for x in mista(cfg))}), mapy budou jen s body: "
                   "`petka mapa stahnout`, docs/NASAZENI.md, krok 5")
    elif not p.pokryva(box):
        out.append(f"mapový podklad {p.soubor} pokrývá jen {p.obalka}, uzemi.mapa.max je {tuple(box)}: okraje budou prázdné")
    return out


def _posledni_build() -> str:
    """The newest daily build of the planet; Protomaps keeps only about the last week."""
    today, last = dt.datetime.now(dt.UTC).date(), None
    for back in range(10):
        u = BUILDS.format((today - dt.timedelta(days=back)).strftime("%Y%m%d"))
        try:
            with urllib.request.urlopen(urllib.request.Request(u, method="HEAD", headers=HEADERS), timeout=20):
                return u
        except OSError as e:
            last = e
    raise SystemExit(f"Na build.protomaps.com není žádný build z posledních deseti dnů ({last}). Je server z tohoto "
                     "stroje dostupný? Datum lze zadat (--build RRRRMMDD), nebo výřez udělat jinde (docs/NASAZENI.md, krok 5).")


def stahnout(build: str | None = None, maxzoom: int = MAXZOOM) -> Path:
    """Cut the town (`uzemi.mapa.max`) out of a build of the planet: a date, an address or a file."""
    tool = shutil.which("pmtiles")
    if not tool:
        raise SystemExit("Chybí nástroj pmtiles (v obrazu Dockeru je): https://github.com/protomaps/go-pmtiles/releases")
    source = (_posledni_build() if not build else BUILDS.format(build) if build.isdigit() else build)
    target, box = cile(), config.get().uzemi.mapa.max
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.stem + ".cast.pmtiles")        # the maps keep the old file until the new one is whole
    tmp.unlink(missing_ok=True)
    print(f"{source} → {target}, výřez {','.join(map(str, box))}", flush=True)
    try:
        r = subprocess.run([tool, "extract", source, str(tmp), f"--bbox={','.join(map(str, box))}", f"--maxzoom={maxzoom}"])
        if r.returncode:
            raise SystemExit(f"pmtiles extract skončil chybou ({r.returncode}), dosavadní podklad zůstal.")
        try:
            cti(tmp)
        except (OSError, ValueError) as e:
            raise SystemExit(f"Stažený soubor nejde použít: {e}. Dosavadní podklad zůstal.") from None
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def prikaz(a) -> int:
    if a.akce == "stahnout":
        stahnout(a.build, a.maxzoom)
    p = podklad()
    if p:
        print(f"podklad: {p.soubor}, {p.velikost / 1e6:.1f} MB, obálka {', '.join(f'{x:g}' for x in p.obalka)}")
    problems = stav()
    for x in problems:
        print(f"pozor: {x}")
    return 1 if problems else 0


def prikaz_args(p) -> None:
    p.add_argument("akce", choices=["stav", "stahnout"], help="stav: co web použije; stahnout: vyříznout podle uzemi.mapa.max "
                                                              "z mapy světa Protomaps do DATA_DIR/map/")
    p.add_argument("--build", help="datum buildu (RRRRMMDD), adresa nebo soubor .pmtiles; výchozí je nejnovější")
    p.add_argument("--maxzoom", type=int, default=MAXZOOM, help=f"největší přiblížení v podkladu (výchozí {MAXZOOM})")
