# Otevřené Ústí

Portál otevřených dat pro **Ústí nad Labem** (později i Ústecký kraj): co rozhodlo
zastupitelstvo a rada, co visí na úřední desce, rozpočet, smlouvy a dění ve městě na mapě.
Web, otevřená data, REST API a MCP server pro AI asistenty.

> **Stav: začátek vývoje.** Kód je zatím převzatý z projektu
> [Otevřená Pětka](https://github.com/xaralis/otevrena-petka) (MO Pardubice V) a postupně se
> přizpůsobuje Ústí. Původní dokumentace je v [docs/UPSTREAM-README.md](docs/UPSTREAM-README.md).
> Nejde o oficiální web města; závazné jsou vždy původní dokumenty.

Cíl je univerzální portál, který jde jen konfigurací nasadit pro další města (s obvody i bez nich).
Plán práce: [docs/PLAN-UNIVERZALNI.md](docs/PLAN-UNIVERZALNI.md).

## Lokální běh

```bash
uv sync
createdb usneseni          # Postgres s rozšířením pgvector
uv run petka serve --port 8099
uv run pytest
```

Podrobnosti k jednotlivým příkazům a sekcím zatím popisuje [původní README](docs/UPSTREAM-README.md).

## Původ a licence

Vychází z projektu [Otevřená Pětka](https://github.com/xaralis/otevrena-petka)
© 2026 Filip Vařecha, licence MIT (viz [LICENSE](LICENSE)). Úpravy pro Ústí jsou pod stejnou licencí.

Data převzatá z původního projektu (`data/`) se týkají Pardubic a jsou pod CC BY 4.0
s uvedením „Otevřená Pětka (otevrenapetka.cz), zdroj: Statutární město Pardubice“.
Postupně se nahradí daty pro Ústí.
