from petka.usneseni.geo import parse_parcel


def test_parcel_kinds_and_ku():
    assert parse_parcel("p. p. č. 2515/14, k. ú. Pardubice", "pardubice") == {
        "ku": "pardubice", "druh": 2, "numbers": [(2515, 14)], "ku_inferred": False}
    p = parse_parcel("st. p. č. 3815", "pardubice")
    assert (p["druh"], p["numbers"], p["ku_inferred"]) == (1, [(3815, None)], True)


def test_parcel_lists_and_ocr_slips():
    p = parse_parcel("č. parc. st. 10089 a 10090, k. ú. Dražkovice", "pardubice")
    assert (p["ku"], p["druh"], p["numbers"]) == ("drazkovice", 1, [(10089, None), (10090, None)])
    p = parse_parcel("p. č. l2047", "pardubice")   # "l" for "1"; kind unknown -> tried both
    assert (p["druh"], p["numbers"]) == (None, [(12047, None)])


def test_katastry_with_the_short_forms_documents_use(monkeypatch):
    """Any town: k. ú. from RÚIAN by the town's code; „Hostovice“ and „Trnovany“ are understood,
    the town's own k. ú. wins over a neighbour's of the same name."""
    from petka.usneseni import geo
    monkeypatch.setattr(geo, "TOWN", "Teplice")
    monkeypatch.setattr(geo, "OBEC", 567442)
    t = geo._ku_table([[766259, "Teplice-Trnovany", 567442], [911780, "Nová Ves u Teplic", 567442],
                       [1, "Sobědruhy", 999], [751502, "Sobědruhy", 567442]])
    assert t["trnovany"] == (766259, "Teplice-Trnovany") and t["nova ves"][0] == 911780
    assert t["sobedruhy"][0] == 751502


def test_street_aliases_come_from_the_configuration():
    from petka.usneseni import geo
    assert geo.aliases()["csa"] == "Čs. armády"          # uzemi.ulice_aliasy of the example
    assert "pardubice" in geo.DECOR and geo.default_ku() == "pardubice"
