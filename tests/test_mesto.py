"""`petka mesto`: the uzemi block of a new town from RÚIAN (the service faked, no network)."""

import yaml

from petka import config, mesto


def fake(answers):
    def _query(layer, where, fields="kod,nazev", **extra):
        if extra.get("returnExtentOnly"):
            return {"extent": {"xmin": 13.7647, "ymin": 50.6098, "xmax": 13.8827, "ymax": 50.6799}}
        if extra.get("returnCountOnly"):
            return {"count": 7}
        return {"features": [{"attributes": a} for a in answers.get(layer, [])]}
    return _query


def test_town_without_obvody_gives_a_valid_uzemi(monkeypatch):
    monkeypatch.setattr(mesto, "_query", fake({mesto.L_OBEC: [{"kod": 567442, "nazev": "Teplice"}]}))
    out = mesto.uzemi(567442)
    u = yaml.safe_load(out)["uzemi"]
    assert u["obec"] == {"id": "teplice", "nazev": "Teplice", "ruian": 567442}
    assert u["mapa"]["obec"] == [13.764, 50.609, 13.883, 50.68] and "obvody" not in u
    config.parse(yaml.safe_dump({"portal": {"nazev": "T", "zkratka": "T", "url": "https://example.org"}, "uzemi": u}))


def test_obvody_get_ids_without_the_town_name(monkeypatch):
    monkeypatch.setattr(mesto, "_query", fake({
        mesto.L_OBEC: [{"kod": 554804, "nazev": "Ústí nad Labem"}],
        mesto.L_MOMC: [{"kod": 502081, "nazev": "Ústí nad Labem-Neštěmice"},
                       {"kod": 567892, "nazev": "Ústí nad Labem-město"}]}))
    u = yaml.safe_load(mesto.uzemi(554804))["uzemi"]
    assert [(o["id"], o["ruian_momc"]) for o in u["obvody"]] == [("nestemice", 502081), ("mesto", 567892)]
