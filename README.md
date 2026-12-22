# Otevřené Ústí

Portál otevřených dat pro **Ústí nad Labem** (později i Ústecký kraj): co rozhodlo
zastupitelstvo a rada, co visí na úřední desce, rozpočet, smlouvy a dění ve městě na mapě.
Web, otevřená data, REST API a MCP server pro AI asistenty.

> **Stav: začátek vývoje.** Kód je zatím převzatý z projektu
> [Otevřená Pětka](https://github.com/xaralis/otevrena-petka) (MO Pardubice V) a postupně se
> přizpůsobuje Ústí. Původní dokumentace je v [docs/UPSTREAM-README.md](docs/UPSTREAM-README.md).
> Nejde o oficiální web města; závazné jsou vždy původní dokumenty.

Cíl je univerzální portál, který jde jen konfigurací nasadit pro další města (s obvody i bez nich).
Plán práce: [docs/PLAN-UNIVERZALNI.md](docs/PLAN-UNIVERZALNI.md), zlepšení navíc s důvody:
[docs/ZLEPSENI.md](docs/ZLEPSENI.md).

## Spuštění přes docker-compose

```bash
cp .env.example .env                                     # doplnit DB_PASSWORD (a ADMIN_TOKEN)
mkdir -p konfigurace && cp config/priklady/usti.yaml konfigurace/portal.yaml
docker compose up -d --build                             # web na http://localhost:8080
```

**Nasazení na server s doménou a HTTPS, co kde nastavit, kontrolní seznam: [docs/NASAZENI.md](docs/NASAZENI.md).**

Databáze, web a plánovač úloh (`petka scheduler`) v jedné sestavě, bez Kubernetes. Podrobně
(konfigurace, rozvrhy, zálohy): [docs/PROVOZ.md](docs/PROVOZ.md). Portál pro jiné město:
[docs/NOVE-MESTO.md](docs/NOVE-MESTO.md) (`petka mesto <obec>` vypíše území z RÚIAN).

## Lokální běh

```bash
uv sync
createdb usneseni          # Postgres s rozšířením pgvector
uv run petka config validate config/priklady/usti.yaml
PETKA_CONFIG=config/priklady/usti.yaml uv run petka serve --port 8099
uv run pytest              # bez databáze; testy, které ji potřebují, se přeskočí
```

Všechny testy (stejně je pouští CI) potřebují prázdný Postgres s pgvectorem, nic se v něm nepřipravuje:

```bash
docker run -d --name testdb -e POSTGRES_PASSWORD=test -p 5433:5432 pgvector/pgvector:pg17
TEST_DATABASE_URL=postgresql://postgres:test@localhost:5433/postgres uv run pytest
```

Portál se nastavuje jedním souborem YAML ([ADR 0003](docs/adr/0003-konfigurace-uzemi-a-sekci.md)).
Vzory v [config/priklady/](config/priklady/): Ústí (město s obvody), město bez obvodů a původní
Pardubice V. Popis všech polí je v [config/schema.json](config/schema.json) (`petka config schema`).

**Administrace:** s proměnnou `ADMIN_TOKEN` (náhodný řetězec, aspoň 16 znaků) je na `/admin` webový editor
konfigurace: kontrola při psaní, uložení s historií verzí, „Vyzkoušet zdroj“, a redakce karet
úřední desky, které čekají na člověka. Bez ní je vypnutá.
Zdroje dat bez programování: [docs/ZDROJE.md](docs/ZDROJE.md).

Na Windows: `PYTHONUTF8=1` a virtuální prostředí na krátké cestě (`UV_PROJECT_ENVIRONMENT`),
jinak se nenačte knihovna Postgresu.

Podrobnosti k jednotlivým příkazům a sekcím zatím popisuje [původní README](docs/UPSTREAM-README.md).

## Původ a licence

Vychází z projektu [Otevřená Pětka](https://github.com/xaralis/otevrena-petka)
© 2026 Filip Vařecha, licence MIT (viz [LICENSE](LICENSE)). Úpravy pro Ústí jsou pod stejnou licencí.

Data převzatá z původního projektu (`data/`) se týkají Pardubic a jsou pod CC BY 4.0
s uvedením „Otevřená Pětka (otevrenapetka.cz), zdroj: Statutární město Pardubice“.
Postupně se nahradí daty pro Ústí.
