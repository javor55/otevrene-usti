# Otevřené Ústí: portál otevřených dat města

Web, na kterém lidé najdou srozumitelně to, co město zveřejňuje na různých místech: co visí na úřední desce, co rozhodla
rada a zastupitelstvo, kam jdou peníze, co se děje v jejich ulici. Stejná data dává i jako soubory, REST API a MCP server
pro AI asistenty.

Portál není vázaný na jedno město. Území, městské obvody (nebo žádné), sekce, zdroje dat, texty i rozvrhy určuje jeden
soubor YAML, který jde upravovat ve webové administraci. První instancí je **Ústí nad Labem**, hotové vzory jsou v
[config/priklady/](config/priklady/).

> [Otevřené Ústí](https://usti.kebot.org) je projekt města Ústí nad Labem. Závazné jsou vždy původní dokumenty, na které portál odkazuje.
> Co je pro Ústí hotové a co ještě chybí: [docs/NASAZENI.md, kap. 11](docs/NASAZENI.md#11-stav-pro-ústí-prosinec-2026).

## Co umí

| Sekce | Odkud bere data | Co potřebuje |
|---|---|---|
| Úřední deska pro lidi | desky města a obvodů (web, RSS, JSON) | karty psané lidskou řečí potřebují klíč k AI, bez něj je jen seznam oznámení |
| Usnesení a hlasování | zápisy a usnesení orgánů v PDF | klíč k AI |
| Zastupitelé: složení, hlasování podle jmen, účast | stránky a PDF orgánů na webu města | adresy v konfiguraci |
| Rozpočet | Monitor státní pokladny, podle IČO obce | nic |
| Místa | OpenStreetMap a další otevřené zdroje | nic |
| Ulice | RÚIAN (ČÚZK) a data ostatních sekcí | nic |
| Služby u vás (na stránce ulice) | OpenStreetMap, spádové školy a odpad z dat města | nic; školy a odpad adresy v konfiguraci |
| Výpadky a odstávky | kde neteče voda nebo nejde proud a teplo a co se chystá, i podle ulice | nic; oznámení z desky samo, weby firem jako zdroje s `druh: vypadek` |
| Kalendář | akce z kalendáře města, termíny z desky a zakázek, zasedání, svozy, svátky a školní prázdniny | nic; akce, zasedání a svozy jako zdroje v konfiguraci, vlastní dny v administraci |
| Uzavírky | dopravní informace NDIC | předplatné NDIC (přístupové údaje) |
| Ankety | konfigurace | nic |
| Vlastní sekce a zdroje | libovolné API, RSS, CSV, XLSX nebo web, popsané v konfiguraci ([docs/ZDROJE.md](docs/ZDROJE.md)) | podle zdroje |

K tomu hledání, mapy bez cizích služeb, osobní Můj přehled bez registrace, otevřená data s popisem, API (`/api/docs`),
MCP (`/mcp`) a administrace.

**Zatím neumí:** smlouvy a zakázky (stránka ukazuje jen odkazy na Registr smluv a Hlídač státu), faktury mimo Pardubice.
Plán a důvody dosavadních změn: [docs/PLAN-UNIVERZALNI.md](docs/PLAN-UNIVERZALNI.md),
[docs/ZLEPSENI.md](docs/ZLEPSENI.md), otevřené úkoly: [AUDIT_TICKETS.md](AUDIT_TICKETS.md).

## Jak je to postavené

```text
 weby města, RSS, API, PDF          portal.yaml  <-- editor v /admin
 Monitor, RÚIAN, OSM, NDIC               |
            |                            v
            v                   +------------------+
      +------------+            |  web (FastAPI)   | --> stránky, otevřená data
      | plánovač   |            |  petka serve     | --> REST API, MCP
      | petka      |            +------------------+
      | scheduler  |                     ^
      +------------+                     |
        |        \                       |
        v         v                      |
    model AI    PostgreSQL + pgvector ---+     datový svazek: PDF, karty, mapa
```

- **Web** jen čte databázi a vydává stránky vykreslené na serveru; bez sledování a bez souborů z cizích serverů.
- **Plánovač** stahuje zdroje podle rozvrhu, hlídá, že úlohy běží, a hlásí chyby.
- **AI** je volitelná a vyměnitelná (Claude, OpenAI, Mistral, Gemini, vlastní server). Píše návrhy, které se kontrolují
  proti textu dokumentu; slabé čekají na člověka. Co se jí posílá: [docs/NASAZENI.md](docs/NASAZENI.md#která-ai).
- **Technologie:** Python 3.13, FastAPI, Jinja2, PostgreSQL 17 s pgvectorem, MapLibre s mapou Protomaps, JavaScript bez
  frameworku a bez sestavování, Docker.

## Rychlé spuštění

Potřeba je Docker s Compose v2 a git.

```bash
git clone https://github.com/javor55/otevrene-usti && cd otevrene-usti
cp .env.example .env                                     # doplnit DB_PASSWORD (a ADMIN_TOKEN pro administraci)
mkdir -p konfigurace && cp config/priklady/usti.yaml konfigurace/portal.yaml
docker compose up -d --build                             # web na http://localhost:8080
docker compose run --rm web petka mapa stahnout          # mapový podklad města
```

Data se začnou stahovat podle rozvrhu; naplnit je hned jde tlačítky v `/admin/ulohy`
([první naplnění](docs/NASAZENI.md#7-první-naplnění-daty)).

## Místní vývoj

Potřeba je [uv](https://docs.astral.sh/uv/) (Python si stáhne sám), Docker na databázi a `pdftotext`
(`apt install poppler-utils`).

```bash
uv sync
docker run -d --name portal-db -e POSTGRES_PASSWORD=vyvoj -p 5433:5432 pgvector/pgvector:pg17
export DATABASE_URL=postgresql://postgres:vyvoj@localhost:5433/postgres
export PETKA_CONFIG=config/priklady/usti.yaml
uv run petka config validate
uv run petka bootstrap                                   # tabulky v databázi
uv run petka serve --port 8099                           # http://localhost:8099
```

Data do prázdné databáze přidají jednotlivé úlohy, třeba `uv run petka rozpocet-update` nebo `uv run petka deska-update`.

**Testy** si v databázi drží vlastní schéma, vývojových dat se nedotknou. Bez databáze se testy, které ji potřebují,
přeskočí:

```bash
TEST_DATABASE_URL=postgresql://postgres:vyvoj@localhost:5433/postgres uv run pytest
```

Na Windows nastavte `PYTHONUTF8=1` a virtuální prostředí na krátkou cestu (`UV_PROJECT_ENVIRONMENT`), jinak se nenačte
knihovna Postgresu.

## Dokumentace

| Chci | Kde |
|---|---|
| nasadit portál na server, nastavit HTTPS, zálohy a klíče | [docs/NASAZENI.md](docs/NASAZENI.md) |
| starat se o běžící portál | [docs/PROVOZ.md](docs/PROVOZ.md) |
| připravit portál pro jiné město | [docs/NOVE-MESTO.md](docs/NOVE-MESTO.md) |
| přidat zdroj dat nebo vlastní sekci bez programování | [docs/ZDROJE.md](docs/ZDROJE.md) |
| znát všechna pole konfigurace | [config/schema.json](config/schema.json) |
| najít příkaz | [docs/PRIKAZY.md](docs/PRIKAZY.md) |
| používat otevřená data | [docs/otevrena-data.md](docs/otevrena-data.md), [docs/mista.md](docs/mista.md) |
| vědět, odkud data jsou a co se s nimi děje | [docs/DATA-SOURCES.md](docs/DATA-SOURCES.md), pro Ústí [docs/ZDROJE-USTI.md](docs/ZDROJE-USTI.md) |
| vidět všechny dokumenty na jednom místě | [docs/README.md](docs/README.md) |
| rozumět rozhodnutím v kódu a pojmům | [docs/adr/](docs/adr/), [GLOSSARY.md](GLOSSARY.md) |

## Původ a licence

Vychází z projektu [Otevřená Pětka](https://github.com/xaralis/otevrena-petka) (MO Pardubice V)
© 2026 Filip Vařecha, licence MIT ([LICENSE](LICENSE)); úpravy jsou pod stejnou licencí. Proto se příkaz a balíček
jmenují `petka`. Původní README je pro historii v [docs/archiv/UPSTREAM-README.md](docs/archiv/UPSTREAM-README.md), popisuje i sekce,
které tu už nejsou.

Zkontrolovaná data původního portálu jsou v [priklady/pardubice/](priklady/README.md) pod CC BY 4.0. Slouží testům a jako
ukázka, obraz Dockeru je neobsahuje.
