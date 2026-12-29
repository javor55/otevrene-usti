"""Whether a text names a street (petka.ulice.zminky). The texts are from real resolutions of Ústí nad Labem."""

import pytest

from petka.ulice.zminky import jmena_mesta, jmenuje, predvyber

ULICE = ("Budov", "Hlavní", "Nová", "Školní", "Školní náměstí", "Národní", "Národního odboje", "Severní", "Severní Terasa", "Mírová", "Mírové náměstí", "Masarykova", "U Plavecké haly", "Plavecká")


def j(ulice, text):
    return jmenuje(ulice, text, obec="Ústí nad Labem", jmena=ULICE)


@pytest.mark.parametrize("ulice, text", [
    ("Budov", "Oprava komunikace v ulici Budov"), ("Budov", "oprava zastávky v Budově"), ("Budov", "Pronájem objektu Budov 12"),
    ("Masarykova", "uzavírka Masarykovy ulice"), ("Masarykova", "v Masarykově, Hrnčířské a Dlouhé"), ("Masarykova", "Masarykova - oprava chodníku"),
    ("Masarykova", "Masarykova"), ("Masarykova", "společnosti XY, Masarykova 750/316, 400 01 Ústí nad Labem"),
    ("Nová", "Dodatek ke zřizovací listině ZŠ a MŠ Nová"), ("Nová", "2499 v k.ú. Střekov (ul. Nová)"), ("Hlavní", "Základní škola Ústí nad Labem, Hlavní 193, p. o."),
    ("Dlouhá", "rekonstrukce ulic Školní, Dlouhá a Vojnovičova"), ("Mírové náměstí", "květináče na Mírovém náměstí"), ("Čelakovského", "Obsazení bytu Čelakovského 806/4"),
    ("5. května", "Pronájem bytu 5. května 53/2"), ("5. května", "v ulici 5. května"), ("K Vavřinečku", "sochy v ulici k Vavřinečku"),
    ("Spartakiádní", "Společenství Spartakiádní 280/18, Ústí nad Labem"), ("Výstupní", "světelné zařízení Výstupní x Neštěmická"),
    ("Vojanova", "v k.ú. Neštěmice a Vojanova 605/56"), ("Peškova", "Oprava chodníku Peškova, prodejna potravin"), ("V Zeleni", "Mateřská škola, V Zeleni 530/4")])
def test_named(ulice, text):
    assert j(ulice, text)


@pytest.mark.parametrize("ulice, text", [
    ("Budov", "Záměr nájmu pozemků a budovy supermarketu"), ("Budov", "Budova č. p. 12 v ulici Hlavní"), ("Budov", "Prodej části pozemku v k. ú. Budov u Svádova"),
    ("Budov", "Lékárenská pohotovost v budově polikliniky"), ("Nová", "Nová pravidla pronájmu bytů"), ("Nová", "v k. ú. Nová Ves"), ("Hlavní", "Čl. III Hlavní účel a předmět činnosti"),
    ("Hlavní", "hlavní uzávěr vody"), ("Dětská", "Dětská hřiště - nové prvky"), ("5. května", "uzavřené dne 5. května 2024"), ("5. května", "do 5. května"),
    ("Školní", "ZŠ a MŠ Školní náměstí 100/5"), ("Národní", "výpůjčka objektu v ulici Národního odboje"), ("Severní", "městského obvodu Severní Terasa"),
    ("Severní", "DS Severní Terasa, p. o."), ("Mírová", "v ulici Mírové náměstí"), ("Lidická", "SAMPROS-STAV s.r.o., Lidická 700/19, Veveří – Brno, 602 00 IČ: 1"),
    ("Horova", "volí Mgr. Danu Valinskou a Marcelou Horovou přísedící"), ("Konečná", "Rezignace Mgr. Lenky Konečné"), ("Masarykova", "Krajská zdravotní, Masarykova nemocnice"),
    ("Plavecká", "Základní škola U Plavecké haly"), ("Malá", "Zamítnutí nabídky objektu Malá Hradební"), ("Zelená", None)])
def test_not_named(ulice, text):
    assert not j(ulice, text)


@pytest.mark.parametrize("obec, ulice, text, ano", [
    ("Pardubice", "U Borku", "se sídlem U Borku 362, 530 03 Pardubic", True), ("Pardubice", "V Ráji", "V Ráji 311, 530 02 Pardubice", True),
    ("Pardubice", "Hradecká", "se sídlem Hradecká 545, 533 52 Staré Hradiště", False), ("Teplice", "Masarykova", "Masarykova 12, 415 01 v Teplicích", True),
    ("Teplice", "Masarykova", "Masarykova 12, 400 01 Ústí nad Labem", False), ("Most", "Budovatelů", "Budovatelů 9, 434 01 Most", True),
    ("Pardubice", "Jilemnického", "st. p. č. 4182, Jilemnického ul., včetně podílu id. 11730/38310", True),
    ("Pardubice", "Mikulovická", "další opravy (např. Mikulovická), které nejsou", True), ("Pardubice", "Jiránkova", "od křižovatky Jiránkova až k Lexově ulici", True)])
def test_other_towns(obec, ulice, text, ano):
    assert jmenuje(ulice, text, obec=obec) is ano


def test_what_a_database_narrows_by():
    """Every form of the name has to pass."""
    assert predvyber("Nová") == ("nov:*", "Nov") and predvyber("Budov") == ("budov:*", "Budov") and predvyber("U Lesa") == ("les:*", "Les")
    assert predvyber("5. května") == ("5:* & kvetn:*", "květn") and predvyber("SNP") == ("snp:*", "SNP") and predvyber("Mírové náměstí") == ("mirov:* & namest:*", "náměst")


def test_names_of_the_town():
    assert "Lexova" in jmena_mesta(["Lexova"])
