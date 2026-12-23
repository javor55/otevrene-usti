# Plán: od Otevřené Pětky k Otevřenému Ústí

> **Archiv.** První náčrt převodu na Ústí; nahradil ho [plán univerzálního portálu](../PLAN-UNIVERZALNI.md).

> **Nahrazeno** podrobným plánem univerzálního, konfigurovatelného portálu:
> [PLAN-UNIVERZALNI.md](../PLAN-UNIVERZALNI.md). Tento soubor zůstává jako první náčrt.

## 1. Základ

- [ ] Přejmenování: název portálu, značka, texty, domény (`src/petka/obvody.py`, šablony, `docs/brand`).
- [ ] Obvody Ústí v `obvody.py`: Ústí nad Labem-město, Neštěmice, Severní Terasa, Střekov
      (kódy RÚIAN) a magistrát.
- [ ] Mapový podklad: výřez pmtiles pro Ústí místo `pardubice.pmtiles`.
- [x] Pardubická data z `data/` a pardubické sekce: sekce odstraněné, data v `priklady/pardubice/`.

## 2. Sekce podle náročnosti

| Sekce | Zdroj pro Ústí | Náročnost |
|---|---|---|
| Úřední deska | ověřit export OFN Úřední deska města a obvodů (NKOD) | malá, jen adresa |
| Místa (OSM) | Overpass, oblast Ústí nad Labem | malá |
| Ulice a obvody (RÚIAN) | ČÚZK, kódy obce a obvodů | malá |
| Uzavírky | NDIC, filtr oblasti | malá |
| Smlouvy | Registr smluv / Hlídač státu | malá až střední (sekce je zatím jen plánovaná) |
| Rozpočet | hotovo: Monitor státní pokladny pro kteroukoli obec | – |
| Usnesení a hlasování | zápisy na webu města, jiný formát PDF a kvorum | střední |
| Podněty, parkování, čištění, odpady | zjistit, co v Ústí existuje | nové adaptéry |

## 3. Administrace jako editor konfigurace

Ne klikací administrace, ale **webový editor konfiguračních souborů** (podobně jako Frigate):

- Konfigurace v jednom souboru (YAML nebo JSON): obvody a domény, zapnuté sekce,
  adresy a parametry zdrojů, rozvrhy úloh, ručně vedená data.
- Validace přes JSON Schema (`jsonschema` už je v závislostech), chyba se ukáže v editoru
  a neplatná konfigurace se neuloží.
- Stránka `/admin/config` s editorem (např. CodeMirror/Monaco, servírovaný lokálně), tlačítka
  Uložit a Uložit a znovu načíst.
- Přihlášení: jedno heslo / token z proměnné prostředí, případně za reverzní proxy.
- Postupně přesunout napevno zapsané adresy (`FEED`, `LANDING`, `BASE`…) ze `source.py`
  jednotlivých sekcí do konfigurace.

Hranice: adresy, parametry a zapnutí sekcí jdou nastavit v konfiguraci. Zdroj s vlastním
formátem (PDF, xlsx) potřebuje kód adaptéru; konfigurace ho jen parametrizuje.

## 4. Později

- Ústecký kraj (obce kraje, krajská úřední deska a usnesení).
