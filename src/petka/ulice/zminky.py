"""Whether a text names a street. A search for the words is not enough: Ústí has the streets Budov (budova), Nová, Hlavní,
Dětská and 5. května, and the full-text search looks for beginnings of words in any case (docs/ZLEPSENI.md, 51).

A street's name is a proper name: its first letter is a capital, its words are inflected as Czech does („v Masarykově“, „na Mírovém
náměstí“) and nothing else. What could as well be a common word at the start of a sentence, a date or a part of another
name („Nová Ves“, „Masarykova nemocnice“) counts only where it stands as a street: after „ulice“, before a house number, or
inside a sentence with nothing it could belong to. A cadastral area („k. ú. Budov u Svádova“) is no street."""

import re
from collections.abc import Iterable
from functools import lru_cache

from ..spolecne.slova import fold

_MALE = {"a", "u", "v", "ve", "k", "ke", "na", "nad", "pod", "po", "za", "z", "ze", "pri", "při", "mezi", "do", "od", "s"}
_ULICE = r"(?:\bul\.?|\b[Uu]lic(?:e|i|í|emi|ím|ích)?|\bUL\.?)"
# what may stand between „ulice“ and the name: other streets of a list („v ulicích Hrnčířská, Dlouhá a Nová“)
_VYCET = r"(?:\s+[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][\w.]*(?:\s+[\w.]+)?(?:\s+\d[\w/]*)?(?:\s*,|\s+a|\s*[-–/]))*"
_CISLO = r"(?=\s+(?:č\.\s?(?:p|o|ev)\.\s?|č\.\s?)?(?!(?:19|20)\d\d\b(?!/))\d{1,4}[a-z]?(?:/\d+[a-z]?)?\b(?!\s*(?:Kč|%|m2|m²|ks|let|dn|měs|\.\s?\d)))"
_DAL = r"(?=\s*(?:$|[,;:)\]/„“\"–-]|\.(?:\s|$)|\())|(?=\s+(?:a|i|v|ve|na|do|od|u|s|k|z|ze|po|mezi|až|č\.|ul\.|ulic\w*|parc\.|p\.)(?:\s|$))"
_UVNITR = r"(?:(?<=[a-záčďéěíňóřšťúůýž,(/] )|(?<=[(/–-])|(?<= [–-] ))"          # inside a sentence, not at its start
_USTAV = r"\b(?:ZŠ|MŠ|ZUŠ|SŠ|DS|DPS|DDM|SSZ)\s+(?:a\s+MŠ\s+)?"                      # a school is called by its street
_POMLCKA = r"(?=\s+(?:[–-]|[xX+])\s|\s*“|\s+[IVX]+\.)"                                   # „Ladova – oprava parkoviště“, „Výstupní x Neštěmická“
_ZA_NIM = r"(?=\s+ul(?:\.|ic\w*))"
_OBECNA = {"ves", "lhota", "újezd"}                                                     # Nová Ves is a part of the town too
_PSC = re.compile(r"(?<![\d/.,])[1-7]\d{2}(?:\s\d{2}(?![\d/]|[.,]\d)|\d{2}(?=\s+[A-ZČŘŠŽÚ]))")          # „530 03“, „18600 Praha“; not a share „11730/38310“
_KU = re.compile(r"(?:k\.\s?ú\.?|katastr\w*\s+území|\bobc[ei]|\bobec|část\w*\s+obce)\s*(?:[A-ZÚŘČŠŽ][\w-]*\s*(?:,|a)\s+)*$")


def _prisvojovaci(nazev: str) -> bool:
    """Masarykova, Husova: a word that means nothing else, unless a noun follows or it is a surname."""
    return " " not in nazev and re.search(r"(?:ov|in)a$", nazev) is not None


def _tvary(w: str) -> str:
    """The forms of one word of a name, as a regular expression."""
    if _prisvojovaci(w):
        return re.escape(w[:-1]) + r"(?:a|y|ě|u|ou)"
    if w.endswith("á"):
        return re.escape(w[:-1]) + r"(?:á|é|ou)"
    if w.endswith("é"):
        return re.escape(w[:-1]) + r"(?:é|ého|ému|ém|ým)"
    if w.endswith("ý"):
        return re.escape(w[:-1]) + r"(?:ý|ého|ému|ém|ým)"
    if w.endswith("í"):
        return re.escape(w) + r"(?:ho|mu|m)?"
    if re.search(r"[bcčdfghjklmnprřsštvzž]$", w) and w[0].isupper() and len(w) > 3:      # Budov: „v Budově“, not „Budova“
        return re.escape(w) + r"ě?"
    return re.escape(w)


@lru_cache(maxsize=2048)
def vzor(nazev: str) -> tuple[re.Pattern, bool]:
    """(the name in its forms, whether it needs to stand as a street)."""
    slova = nazev.split()
    if re.match(r"\d", nazev):                                                     # 5. května: a date too
        return re.compile(r"(?<![\w.])" + r"\s*".join(map(re.escape, slova)) + r"(?!\w)"), True
    casti = []
    for i, w in enumerate(slova):
        if i == 0 and w.lower() in _MALE:
            casti.append(f"[{w[0].upper()}{w[0].lower()}]{re.escape(w[1:])}")
        else:
            casti.append(_tvary(w))
    obecne = len(slova) == 1 and not re.search(r"(?:ho|ů)$", nazev) or slova[-1].lower() in _OBECNA      # „Tolstého“, „Stavbařů“ say it themselves
    return re.compile(r"(?<![\w-])" + r"\s+".join(casti) + r"(?![\w])"), obecne


@lru_cache(maxsize=2048)
def _jako_ulice(nazev: str) -> re.Pattern:
    jadro = vzor(nazev)[0].pattern
    vzdy = f"{_ULICE}{_VYCET}\\s+{jadro}|{_USTAV}{jadro}|{jadro}{_CISLO}"
    if re.match(r"\d", nazev):
        return re.compile(vzdy)
    vzdy += f"|{jadro}{_ZA_NIM}|(?<=např\\. ){jadro}|(?:^|{_UVNITR}|(?<=[.:|„“\"] )|(?<=[„“\"])){jadro}{_POMLCKA}"
    if _prisvojovaci(nazev):
        return re.compile(f"{vzdy}|(?:^|(?<=[\\W] )|(?<=[(/„“\"–-])|{_UVNITR}){jadro}(?:{_DAL})")
    return re.compile(f"{vzdy}|{_UVNITR}{jadro}(?:{_DAL})")


def _jinde(za: str, obec: str) -> bool:
    """„Lidická 700/19, Brno, 602 00“: an address with a postcode of another town."""
    m = _PSC.search(za[:60])
    kmen = re.sub(r"(?<=\w{4})[aeiouyěí]$", "", obec.split()[0])                 # Pardubice: „530 03 Pardubic“, „v Pardubicích“
    return bool(m) and kmen not in za[:m.end() + 25]


def _prijmeni(pred: str) -> bool:
    """„Marcelou Horovou“: a capitalised word right before, not an abbreviation or the end of a list."""
    m = re.search(r"([A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][a-záčďéěíňóřšťúůýž]+)\s$", pred)
    return bool(m) and not re.match(r"Ulic|Ul$", m[1])


@lru_cache(maxsize=2048)
def delsi(nazev: str, jmena: tuple[str, ...]) -> re.Pattern | None:
    """The other names of the town with this one inside: „Školní náměstí“ is not „Školní“, „Severní Terasa“ not „Severní“."""
    rx = vzor(nazev)[0]
    jine = [vzor(j)[0].pattern for j in jmena if j != nazev and len(j) > len(nazev) and " " in j and rx.search(j)]
    return re.compile("|".join(jine)) if jine else None


def jmena_mesta(ulice: Iterable[str]) -> tuple[str, ...]:
    """The names to tell apart: the streets and the parts of the town with their own office."""
    from .. import config
    casti = [x.kratky or x.zkratka for x in config.get().uzemi.obvody]
    return tuple(sorted({*ulice, *(c for c in casti if c)}))


def predvyber(nazev: str) -> tuple[str, str]:
    """(a full-text query, a beginning of a word with its capital) that every mention fits: what a database can narrow by."""
    slova = [w for w in nazev.split() if w.lower() not in _MALE] or nazev.split()
    kmen = lambda w: w if len(w) < 4 or not re.search(r"[aáeéěiíyýuůo]$", w) else w[:-1]                       # noqa: E731
    dotaz = " & ".join(f"{k}:*" for w in slova if (k := re.sub(r"[^0-9a-z]", "", fold(kmen(w)))))
    return dotaz, kmen(max(slova, key=len))


def jmenuje(nazev: str, *texty: str | None, obec: str | None = None, jmena: tuple[str, ...] = ()) -> bool:
    """Whether any of the texts names the street of the town `obec` (default: the portal's). `jmena`: the other
    names a longer one is told by (`jmena_mesta`)."""
    if obec is None:
        from .. import config
        obec = config.get().uzemi.obec.nazev
    rx, obecne = vzor(nazev)
    jine = delsi(nazev, jmena)
    for t in texty:
        if not t:
            continue
        t = " ".join(t.split())
        if jine:                                   # their words don't count, their length stays
            t = jine.sub(lambda m: "·" * len(m[0]), t)
        for m in (_jako_ulice(nazev) if obecne else rx).finditer(t):
            jm = [x for x in rx.finditer(t, m.start()) if x.start() < max(m.end(), m.start() + 1)][-1:] or [m]
            od, do = jm[0].start(), jm[0].end()
            pred, za = t[max(0, od - 60):od], t[do:]
            cislo = re.match(_CISLO, za)
            prijmeni = obecne and " " not in nazev and (not _prisvojovaci(nazev) or jm[0][0].endswith("ou")) and _prijmeni(pred)      # -ova is a street, -ová a person
            if _jinde(za, obec) or not cislo and (_KU.search(pred) or prijmeni):
                continue
            return True
    return False
