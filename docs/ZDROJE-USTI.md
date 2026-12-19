# Zdroje dat pro Ústí nad Labem (F0)

Stav průzkumu: 19. 12. 2026. Ověřené = ověřeno dotazem na zdroj, ne jen z odkazu.

## Území (ověřené)

| Jednotka | Kód RÚIAN | IČO |
|---|---|---|
| Statutární město Ústí nad Labem | obec 554804 | 00081531 (ARES) |
| Ústí nad Labem-město | MOMC 567892 | doplnit |
| Ústí nad Labem-Neštěmice | MOMC 502081 | doplnit |
| Ústí nad Labem-Severní Terasa | MOMC 501298 | 06216137 (Portál veřejné správy) |
| Ústí nad Labem-Střekov | MOMC 502316 | doplnit |

Kódy RÚIAN z prohlížecí služby ČÚZK (vrstva 12 Obec, vrstva 8 MOMC).

## Sekce

| Sekce | Zdroj | Stav | Poznámka |
|---|---|---|---|
| Úřední deska města | https://www.usti.cz/cz/uredni-portal/sprava-mesta/uredni-deska/ | **jen HTML** | export OFN (JSON) na webu nenalezen; katalog NKOD při průzkumu neodpovídal, ověřit znovu. Přílohy: `components/magul/udelisa/priloha.php?did=…&pid=…`. Bez OFN je potřeba HTML adaptér. |
| Úřední desky obvodů | weby obvodů: mesto-ul.cz, nestemice.eu, severni-terasa.cz, strekov.cz | neověřeno | podle vyhledávání mají obvody v NKOD datové sady úředních desek (JSON) – ověřit downloadURL |
| Usnesení ZM | https://www.usti.cz/cz/uredni-portal/sprava-mesta/mesto-jeho-organy/zastupitelstvo-mesta/pozvanky-usneseni-zm.html | PDF | dokumenty na `https://rmzm.mag-ul.cz/sflf/get.php?id=<hash>`; název např. „25. ZM Usnesení 473/25Z/26-488/25Z/26 (31.8.2026)“. ZM má **37 členů** (uvedeno na webu). Zápisy: `.../zapisy-z-jednani-zm.html` |
| Usnesení RM | https://www.usti.cz/cz/uredni-portal/sprava-mesta/mesto-jeho-organy/rada-mesta/pozvanky-usneseni-rm.html | PDF | web uvádí 9 členů rady (ověřit počet mandátů); zápisy `.../zapisy-z-jednani-rm.html` |
| Jmenovité hlasování | – | neověřeno | otevřít několik zápisů ZM a RM; rozhoduje, jak náročná bude sekce Usnesení |
| Rozpočet | https://monitor.statnipokladna.gov.cz/ucetni-jednotka/00081531/prehled | **ověřený odkaz** | město samo odkazuje na Monitor státní pokladny → obecný adaptér `statnipokladna` (použitelný pro každou obec) |
| Smlouvy | Registr smluv podle IČO 00081531 | obecné | adaptér `registr-smluv` |
| Místa | OpenStreetMap (Overpass), oblast obce 554804 | obecné | |
| Ulice, obvody | RÚIAN | obecné | |
| Uzavírky | NDIC | obecné | filtr podle polygonu obce |
| Mapa | výřez Protomaps | obecné | nový `usti.pmtiles` |
| Mapový portál města | https://www.usti.cz/mapovy-portal/mapove-aplikace.html | neprozkoumáno | možné zdroje vrstev (parkování, čištění…) |
| Podněty, parkování, čištění, odpady | – | neprozkoumáno | |

## Závěry pro plán

1. Pro start Ústí jsou hned použitelné obecné adaptéry: rozpočet (Monitor SP), smlouvy,
   místa, ulice, uzavírky, mapa.
2. Úřední deska města potřebuje buď nalezený export OFN, nebo HTML adaptér.
3. Usnesení: zdroj je jasný (PDF přes `rmzm.mag-ul.cz`), náročnost určí formát hlasování.
