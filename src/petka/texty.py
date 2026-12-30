"""What the portal says about itself: the footer, „Kdo za tím stojí“, the note under „Nahlásit chybu“. The operator writes
them on /admin/prohlaseni; until then the older settings (`provozovatel`, `oficialni`) make them up. Samples for the three
stages a portal goes through – independent, supported by the town, run by the town – are only a help for writing."""

from markupsafe import Markup, escape

VZORY = {"nezavisly": "Nezávislý projekt", "podpora": "S podporou města", "mesto": "Projekt města"}
ZAVAZNE = "Závazné jsou vždy původní dokumenty, na které odkazujeme; názvy a shrnutí jsou odvozené."
NEHLASTE = "Rozbitý chodník nebo lampu sem nehlaste, "


def paticka(p) -> str:
    """The text of the footer as it is now, the operator's own or made up."""
    if p.paticka.strip():
        return p.paticka.strip()
    return " ".join(x for x in (p.provozovatel.strip(), "" if p.oficialni else "Nejde o oficiální web města.", ZAVAZNE) if x)


def paticka_html(p) -> Markup:
    """The operator's own footer may have links; one made up is plain text."""
    return Markup(paticka(p)) if p.paticka.strip() else escape(paticka(p))


def nahlasit(p) -> str:
    return p.nahlasit.strip() or NEHLASTE + ("tady se řeší jen chyby na tomhle webu." if p.oficialni else "úřad se to odsud nedozví. Portál je nezávislý na městě.")


def vzor(k: str, nazev: str, v: str, genitiv: str) -> dict[str, str]:
    """Sample texts of a stage: {paticka, popis, o_projektu (paragraphs by an empty line), nahlasit}."""
    popis = f"Co se děje {v}, srozumitelně a s odkazem na zdroj: úřední deska, usnesení, rozpočet, kalendář."
    zavazne = "Závazné jsou vždy původní dokumenty, na které u každého údaje odkazujeme."
    spojuje = "pojuje veřejné informace o městě na jedno místo a říká je srozumitelně."
    return {
        "nezavisly": {"paticka": f"Nezávislý projekt. Nejde o oficiální web města. {ZAVAZNE}", "popis": popis + " Nezávislý projekt, nejde o web úřadu.",
                      "o_projektu": f"{nazev} je nezávislý projekt, který s{spojuje}\n\nNejde o oficiální web města. {zavazne}",
                      "nahlasit": NEHLASTE + "úřad se to odsud nedozví. Portál je nezávislý na městě."},
        "podpora": {"paticka": f"Nezávislý projekt s podporou města {genitiv}. Nejde o oficiální web města. {ZAVAZNE}", "popis": popis + " Nezávislý projekt s podporou města.",
                    "o_projektu": f"{nazev} je nezávislý projekt s podporou města {genitiv}. S{spojuje}\n\nWeb neprovozuje úřad. {zavazne}",
                    "nahlasit": NEHLASTE + "úřad se to odsud nedozví. Město portál podporuje, ale neprovozuje ho."},
        "mesto": {"paticka": f"Projekt města {genitiv}. {ZAVAZNE}", "popis": popis, "o_projektu": f"{nazev} je projekt města {genitiv}. S{spojuje}\n\n{zavazne}",
                  "nahlasit": NEHLASTE + "tady se řeší jen chyby na tomhle webu."}}[k]
