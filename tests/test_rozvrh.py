"""When a task runs, set in /admin/ulohy/<task>: cron to and from the form, Czech words, saving."""

import pytest

from petka.beh import cron, rozvrh, ulohy


def test_every_default_schedule_survives_the_form():
    for u in ulohy.VSECHNY:
        assert rozvrh.z_poli(rozvrh.pole(u.rozvrh)) == u.rozvrh and rozvrh.pole(u.rozvrh)["jak"] != "cron", u.name


@pytest.mark.parametrize("text, jak, slovy", [
    ("15 6 * * *", "den", "denně v 6:15"),
    ("30 2 * * *", "den", "denně ve 2:30"),
    ("23 7,11,14 * * *", "den", "denně v 7:23, 11:23 a 14:23"),
    ("7 6-22 * * *", "hodina", "každou hodinu v :07, od 6 do 22 h"),
    ("7 * * * *", "hodina", "každou hodinu v :07"),
    ("*/10 * * * *", "minuty", "každých 10 minut"),
    ("30 2 * * 0", "tyden", "každý týden v neděli ve 2:30"),
    ("13 5 * * 3", "tyden", "každý týden ve středu v 5:13"),
    ("47 3 2 * *", "mesic", "každý měsíc 2. den ve 3:47"),
    ("*/7 * * * *", "cron", "podle rozvrhu */7 * * * *"),
    ("0 8 * * mon-fri", "cron", "podle rozvrhu 0 8 * * mon-fri"),
])
def test_words_and_fields(text, jak, slovy):
    assert rozvrh.pole(text)["jak"] == jak and rozvrh.slovy(text) == slovy
    assert cron.parse(rozvrh.z_poli(rozvrh.pole(text))) and rozvrh.z_poli(rozvrh.pole(text)) == text


@pytest.mark.parametrize("pole, cekam", [
    ({"jak": "den", "casy": "18:05, 6.05"}, "5 6,18 * * *"),
    ({"jak": "tyden", "den_t": "3", "casy": "4:00"}, "0 4 * * 3"),
    ({"jak": "minuty", "po": "30", "od": "6", "do": "22"}, "*/30 6-22 * * *"),
    ({"jak": "hodina", "minuta": "5", "od": "8", "do": "8"}, "5 8 * * *"),
    ({"jak": "cron", "cron": " 0  8 * * 1-5 "}, "0 8 * * 1-5"),
])
def test_from_the_form(pole, cekam):
    assert rozvrh.z_poli(pole) == cekam


@pytest.mark.parametrize("pole, proc", [
    ({"jak": "den", "casy": "25:00"}, "není čas"), ({"jak": "den", "casy": ""}, "Napište čas"), ({"jak": "den", "casy": "6:15, 7:20"}, "stejné minuty"),
    ({"jak": "hodina", "minuta": "61"}, "0 až 59"), ({"jak": "hodina", "minuta": "²"}, "0 až 59"), ({"jak": "minuty", "po": "1"}, "po kolika"),
    ({"jak": "minuty", "od": "9", "do": "8"}, "před koncem"), ({"jak": "mesic", "den_m": "31"}, "1 až 28"),
    ({"jak": "cron", "cron": "* * * * *"}, "po 5 minutách"), ({"jak": "cron", "cron": "blbost"}, "5 polí"), ({"jak": "nic"}, "jak často")])
def test_what_is_no_schedule_says_why(pole, proc):
    with pytest.raises(rozvrh.Spatne, match=proc):
        rozvrh.z_poli(pole)
