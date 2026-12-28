"""Reading what a town publishes about its organs' members: pure functions, no network, no database.

- `slozeni`: the page with the members – headings (parties, or functions of a council) and names;
- `vybor`: a committee's page;
- `ucast`: the text of the PDF with the attendance table;
- `hlasovani`: the text of a PDF with votes by name. Two shapes are known, each with a reader in
  `CTECKY`; a town with another one needs another reader, nothing else.

A vote is returned only when the names add up to the totals the document states (`Hlasovani.sedi`):
what one person voted must not be a guess.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

from ..usneseni.members import ELECTIONS
from ..usneseni.text import clean_block, fold, slug, strip_titles

HLASY = {"Pro": "pro", "Proti": "proti", "Zdržel se": "zdrzel", "Zdržela se": "zdrzel", "Nehlasoval": "nehlasoval",
         "Nehlasovala": "nehlasoval", "Nepřítomen": "nepritomen", "Nepřítomna": "nepritomen", "Omluven": "nepritomen",
         "Omluvena": "nepritomen", "": "bez"}
_HLAS = "|".join(sorted(filter(None, HLASY), key=len, reverse=True))

# how the meeting runs, not what the town does
_PROCEDURNI = re.compile(
    r"schválení (návrhové|pracovní|volební) komise|(schválení|doplnění|změna) (upraveného |doplněného )?programu|doplnit program|programu? jako cel|"
    r"ověřovatel|ukončení (diskuz|diskus|rozprav)|(za|vy|před)řazení bod[uů]|technick\w+ přestávk", re.I)


# --- people -----------------------------------------------------------------------------------

def klic(jmeno: str) -> frozenset[str]:
    """The words of a name without titles: the same for „Ing. Jan Novák“ and „Novák Jan“."""
    return frozenset(w for p in strip_titles(jmeno.replace(".et ", ". et ")) if (w := fold(p).strip(".")) not in ("et", ""))


def osoba_id(krestni_prvni: str) -> str:
    return slug(" ".join(p for p in strip_titles(krestni_prvni) if fold(p) != "et"))


def prevrat(jmeno: str) -> str:
    """„Vonka Černá Lenka“ -> „Lenka Vonka Černá“."""
    *prijmeni, krestni = jmeno.split()
    return " ".join([krestni, *prijmeni])


# --- terms ------------------------------------------------------------------------------------

def obdobi(den, cislo: int | None = None) -> str:
    """The term a day belongs to („2026-2030“). The outgoing organ still meets after an election,
    under its high numbers, while the new one starts at 1."""
    roky = [v for v in ELECTIONS if v <= den.isoformat()]
    if not roky:
        raise ValueError(f"žádné volby před {den}")
    if cislo and cislo > 10 and len(roky) > 1 and (den - type(den).fromisoformat(roky[-1])).days < 120:
        roky.pop()
    y = int(roky[-1][:4])
    return f"{y}-{y + 4}"


# --- the members' page --------------------------------------------------------------------------

def _t(el) -> str:
    return " ".join(el.text_content().split()).strip()


def slozeni(strom, skupina: str, jmeno: str) -> list[dict]:
    """[{jmeno, skupina}] in the page's order (an lxml document). A name before any heading has no group."""
    nadpisy, jmena = set(strom.cssselect(skupina)), set(strom.cssselect(jmeno))
    out, ted = [], None
    for el in strom.iter():
        if el in nadpisy:
            ted = _t(el) or ted
        elif el in jmena and len(klic(_t(el))) >= 2 and not any(c.isdigit() for c in _t(el)):
            out.append({"jmeno": _t(el), "skupina": ted})
    return out


def vybor(strom, radky: str) -> list[dict]:
    """[{jmeno, funkce}] of a committee; the names of one function are on lines of their own."""
    out = []
    for r in strom.cssselect(radky):
        bunky = r.cssselect("td, th")
        if len(bunky) < 2:
            continue
        for br in bunky[1].iter("br"):
            br.tail = "\n" + (br.tail or "")
        for radek in bunky[1].text_content().replace("\xa0", " ").split("\n"):
            if len(klic(radek)) >= 2:
                out.append({"jmeno": " ".join(radek.split()), "funkce": _t(bunky[0]).rstrip(":").lower()})
    return out


# --- attendance ----------------------------------------------------------------------------------

def ucast(text: str) -> dict[str, dict[str, tuple[int, int]]]:
    """{term: {name: (meetings, attended)}}. A page is a term („(2022 - 2026)“ in its heading) or a
    part of one (a year of a council: the pages of a term add up)."""
    import datetime as dt
    out: dict[str, dict[str, tuple[int, int]]] = {}
    for strana in text.split("\f"):
        if m := re.search(r"\((20\d\d)\s*-\s*(20\d\d)\)", strana):
            t = f"{m[1]}-{m[2]}"
        else:
            rok, den = re.search(r"\b(20\d\d)\b", strana), re.search(r"\b(\d{1,2})\.\s?(\d{1,2})\.", strana)
            if not (rok and den):
                continue
            try:
                t = obdobi(dt.date(int(rok[1]), int(den[2]), int(den[1])))
            except ValueError:
                continue
        for r in strana.splitlines():
            m = re.match(r"\s*\d+\s+(\S.*?)\s{2,}.*?(\d+)\s+(\d+)\s+(\d+)\s*%\s*$", r)
            if not m or int(m[3]) > int(m[2]) or int(m[2]) == 0 or len(klic(m[1])) < 2:
                continue
            a, b = out.setdefault(t, {}).get(m[1], (0, 0))
            out[t][m[1]] = (a + int(m[2]), b + int(m[3]))
    return out


# --- votes ---------------------------------------------------------------------------------------

@dataclass
class Hlasovani:
    poradi: int
    bod: str | None
    nazev: str
    prijato: bool
    soucty: tuple[int, int, int]                 # pro, proti, zdržel se, as the document states them
    hlasy: list[tuple[str, str, str]]            # (name as written, club, HLASY)
    navrh: str | None = None

    @property
    def sedi(self) -> bool:
        c = Counter(h for _, _, h in self.hlasy)
        return (c["pro"], c["proti"], c["zdrzel"]) == self.soucty and len({klic(j) for j, _, _ in self.hlasy}) == len(self.hlasy)

    @property
    def procedurni(self) -> bool:
        return bool(_PROCEDURNI.search(f"{self.nazev} {self.navrh or ''}"[:300] if self.bod is None else self.nazev))


@dataclass
class Dokument:
    hlasovani: list[Hlasovani] = field(default_factory=list)
    prijmeni_prvni: bool = False                 # names as „Novák Jan“
    poznamka: str | None = None                  # a document without votes says why


def _bod(nadpis: str) -> tuple[str | None, str]:
    """„Bod 9a: návrh …“ -> („9a“, „návrh …“); „Body 24-26: …“, „Bod 13 až 22: …“, „Bod 35. …“."""
    m = re.match(r"Bod(?:y)?:?\s+(\d+\s?[a-z]?(?:\s?(?:-|–|až|a|,)\s?\d+[a-z]?)*)\s?(?:[:.]|(?=\s))\s*(.*)", nadpis, re.S)
    return (" ".join(m[1].split()), m[2].strip()) if m and m[2].strip() else (None, nadpis)


def _kluby(text: str) -> Dokument:
    """The town's voting system (Ústí until 2026): „Hlasování č.1“, the point, the result, totals,
    then each club with cells „Novák Jan: Pro“ in columns. An empty cell is a name without a vote."""
    out = Dokument(prijmeni_prvni=True)
    for blok in re.split(r"(?=Hlasování č\.\s?\d+\s)", text)[1:]:
        blok = re.split(r"\n\s*Magistrát ", blok)[0]
        cislo = int(re.match(r"Hlasování č\.\s?(\d+)", blok)[1])
        vysledek = re.search(r"^\s*(Přijato|Nepřijato) usnesení\s*$", blok, re.M)
        soucty = re.search(r"Pro:\s*(\d+)\s+Proti:\s*(\d+)\s+Zdržel se:\s*(\d+)", blok)
        if not (vysledek and soucty):
            continue
        bod, nazev = _bod(" ".join(blok[:vysledek.start()].split("\n", 1)[1].split()))
        klub, hlasy = None, []
        for r in blok[soucty.end():].splitlines():
            if m := re.match(r"\s*(\S.*?) \(Pro:\s*\d+", r):
                klub = m[1]
            elif klub:
                hlasy += [(" ".join(j.split()), klub, HLASY[h]) for j, h in
                          re.findall(rf"(\S[^:]*?):(?: ({_HLAS}))?(?=\s{{2,}}|\s*$)", r)]
        out.hlasovani.append(Hlasovani(cislo, bod, nazev or "Hlasování", vysledek[1] == "Přijato",
                                       (int(soucty[1]), int(soucty[2]), int(soucty[3])), hlasy))
    return out


def _zaznam(text: str) -> Dokument:
    """„Jmenovitý záznam“ (Ústí since 11/2026): a page per vote with its wording and two columns
    „Ing. Jan Novák (Klub)   Pro“. The heading is „Hlasování č. 4 / Bod 2 · 15:33:10 · kód…“, or since 12/2026
    „Hlasování · 15:33:10 · kód…“: then the votes are numbered as they stand and what they were about is said below the names."""
    out = Dokument()
    for i, blok in enumerate(re.split(r"(?=^Hlasování\b[^\n]*· \d{1,2}:\d\d:\d\d\b)", text, flags=re.M)[1:], 1):
        hlava, _, zaznam = blok.partition("Jmenovitý záznam")
        prvni, _, zbytek = hlava.partition("\n")
        vysledek = re.search(r"^Návrh (byl|nebyl) schválen", zbytek, re.M)
        soucty = re.search(r"Pro\s+Proti\s+Zdržel se.*?\n\s*(\d+)\s+(\d+)\s+(\d+)", zbytek)
        if not (vysledek and soucty and zaznam):
            continue
        cislo, bod = re.search(r"č\. (\d+)", prvni), re.search(r"/ Bod (\S+)", prvni)
        navrh = clean_block(zbytek.partition("Znění hlasovaného návrhu")[2].splitlines())
        if not navrh and (m := re.search(r"^(?:Předmět hlasování|Upřesnění záznamu)[^\n]*\n(.*?)(?=^Zdroj výsledků|\Z)", zaznam, re.M | re.S)):
            # the last line says where the wording comes from („Návrh usnesení v materiálu k bodu 7“)
            *veta, odkud = [r for r in m[1].splitlines() if r.strip()] or [""]
            navrh = "\n\n".join(filter(None, [" ".join(" ".join(veta).split()), odkud.strip()]))
            bod = bod or re.search(r"\bk bodu (\d+)", odkud)
        out.hlasovani.append(Hlasovani(
            int(cislo[1]) if cislo else i, bod[1] if bod else None, " ".join(zbytek[:vysledek.start()].split()) or "Hlasování",
            vysledek[1] == "byl", (int(soucty[1]), int(soucty[2]), int(soucty[3])),
            [(" ".join(j.split()), k, HLASY[h]) for j, k, h in re.findall(rf"(\S[^\n(]*?) \(([^)\n]+)\)\s+({_HLAS})(?=\s|$)", zaznam)],
            navrh or None))
    return out


CTECKY = [(re.compile(r"Jmenovitý záznam"), _zaznam), (re.compile(r"\(Pro:\s*\d+ , Proti:"), _kluby)]
KRATKY = 1200           # a document this short without votes is a message, not an unknown shape


class NeznamyTvar(ValueError):
    pass


def hlasovani(text: str) -> Dokument:
    """The votes of one meeting's document. NeznamyTvar: a document no reader knows."""
    for pozna, cti in CTECKY:
        if pozna.search(text):
            d = cti(text.replace("\f", "\n"))
            if d.hlasovani:
                return d
    vety = [r.strip() for r in text.splitlines() if r.strip()]
    if len(" ".join(vety)) > KRATKY:
        raise NeznamyTvar("dokument s hlasováním má tvar, který portál nezná")
    i = next((i for i, r in enumerate(vety) if re.search(r"ze dne .*\d{4}", r)), -1)
    return Dokument(poznamka=" ".join(vety[i + 1:]) or None)
