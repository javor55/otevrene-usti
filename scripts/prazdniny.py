"""Školní prázdniny z dokumentů MŠMT „Organizace školního roku“ do src/petka/kalendar/prazdniny.json.

    python scripts/prazdniny.py https://msmt.gov.cz/…/Organizace_skolniho_roku_2028_2029.pdf …

Ministerstvo je vydává jen v PDF, na několik let dopředu (https://msmt.gov.cz/organizace-skolniho-roku). Skript doplní roky
z předaných dokumentů, ostatní nechá. Když něco v dokumentu nenajde nebo nesedí počet okresů, skončí chybou a nic nezapíše."""

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "src" / "petka" / "kalendar" / "prazdniny.json"
MESICE = "ledna února března dubna května června července srpna září října listopadu prosince".split()
OKRESU = 76 + 2          # Praha 1 až 5, Praha 6 až 10
DEN = r"(?:v[e]?\s+|na\s+)?(?:pondělí|úterý|středu|čtvrtek|pátek|sobotu|neděli)?\s*(\d{1,2})\.\s*(%s)(?:\s+(\d{4}))?" % "|".join(MESICE)


def iso(d, m, y) -> str:
    return f"{int(y):04}-{MESICE.index(m) + 1 if m in MESICE else int(m):02}-{int(d):02}"


def rok(text: str, url: str) -> tuple[str, dict]:
    t = " ".join(text.split())
    a, b = re.search(r"Organizace školního roku (\d{4})/(\d{4})", t).groups()

    def najdi(vzor):
        m = re.search(vzor, t)
        if not m:
            raise SystemExit(f"{url}: nenašel jsem {vzor[:40]}…")
        return m
    p = najdi(rf"Podzimní prázdniny stanovuje MŠMT na {DEN} a {DEN}").groups()
    v = najdi(rf"Vánoční prázdniny začínají {DEN} a končí {DEN}").groups()
    s = lambda g, y: iso(g[0], g[1], g[2] or y)                             # noqa: E731
    jeden = lambda vzor: s(najdi(vzor).groups(), b)                          # noqa: E731
    h = najdi(rf"Hlavní prázdniny trvají od {DEN} do {DEN}").groups()
    jarni = {}
    tabulka = t[t.index("Termín Okres"):t.index("Poznámky:")]
    termin = r"\b(\d{1,2})\. (\d{1,2})\. [–-] (\d{1,2})\. (\d{1,2})\. (\d{4})"
    nalezy = list(re.finditer(termin, tabulka))
    for m, dalsi in zip(nalezy, [*nalezy[1:], None]):
        od, do = iso(m[1], m[2], m[5]), iso(m[3], m[4], m[5])
        if (dt.date.fromisoformat(od).weekday(), (dt.date.fromisoformat(do) - dt.date.fromisoformat(od)).days) != (0, 6):
            raise SystemExit(f"{url}: jarní prázdniny {od} – {do} nejsou týden od pondělí")
        for okres in tabulka[m.end():dalsi.start() if dalsi else None].split(","):
            jarni[okres.strip()] = [od, do]
    if len(jarni) != OKRESU:
        raise SystemExit(f"{url}: okresů {len(jarni)}, čekal jsem {OKRESU}")
    return f"{a}/{b}", {
        "zdroj": url,
        "vsude": [["Podzimní prázdniny", s(p[:3], a), s(p[:3], a)], ["Podzimní prázdniny", s(p[3:], a), s(p[3:], a)],
                  ["Vánoční prázdniny", s(v[:3], a), s(v[3:], b)],
                  ["Pololetní prázdniny", *[jeden(rf"pololetní prázdniny připadnou {DEN}")] * 2],
                  ["Velikonoční prázdniny", *[jeden(rf"Velikonoční prázdniny připadnou {DEN}")] * 2],
                  ["Hlavní prázdniny", s(h[:3], b), s(h[3:], b)]],
        "jarni": dict(sorted(jarni.items()))}


def main(urls: list[str]) -> None:
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    for url in urls:
        pdf = httpx.get(url, follow_redirects=True, timeout=60).raise_for_status().content
        text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, check=True).stdout.decode()
        k, v = rok(text, url)
        data[k] = v
        print(k, len(v["jarni"]), "okresů", v["vsude"])
    OUT.write_text(json.dumps(dict(sorted(data.items())), ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
