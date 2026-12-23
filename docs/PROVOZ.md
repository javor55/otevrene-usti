# Provoz: jak portál spustit

Dvě cesty: **docker-compose** na jednom stroji (nejjednodušší, pro nové město) nebo **Kubernetes**
s manifesty v [`deploy/`](../deploy/) (tak běží původní Otevřená Pětka). Jak připravit
konfiguraci pro nové město: [NOVE-MESTO.md](NOVE-MESTO.md). Nasazení na server krok za krokem
(doména, HTTPS, proměnné, zálohy, kontrolní seznam): [NASAZENI.md](NASAZENI.md).

## docker-compose

Potřeba: Docker s Compose v2, git.

```sh
git clone https://github.com/javor55/otevrene-usti && cd otevrene-usti
cp .env.example .env                   # doplnit aspoň DB_PASSWORD; ADMIN_TOKEN zapne /admin
mkdir -p konfigurace
cp config/priklady/usti.yaml konfigurace/portal.yaml     # nebo jiný vzor z config/priklady/
docker compose up -d --build
```

Web běží na <http://localhost:8080> (port mění `PORT` v `.env`). Sestava má čtyři služby:

| Služba | Co dělá |
|---|---|
| `db` | Postgres 17 s pgvectorem; data ve svazku `db` |
| `bootstrap` | při každém startu jednou: datový svazek z obrazu, migrace, načtení dat sekcí; pak skončí |
| `web` | web, REST API, MCP a `/admin` (`petka serve`) |
| `scheduler` | plánovač: úlohy sekcí a zdroje podle rozvrhu (`petka scheduler`) |

### Konfigurace

Celý portál popisuje `konfigurace/portal.yaml` ([vzory](../config/priklady/), popis polí
`docker compose run --rm web petka config schema`). Upravit jde dvěma způsoby:

- v administraci `/admin` (když je v `.env` nastavený `ADMIN_TOKEN`, aspoň 16 znaků): editor s kontrolou při psaní,
  historie verzí v `konfigurace/historie/`;
- přímo v souboru; kontrola: `docker compose run --rm web petka config validate`.

Web novou konfiguraci použije po tlačítku **Použít změny** v `/admin` (nebo po `docker compose restart web`), plánovač
si ji převezme sám do minuty a běžící úlohy nepřeruší. Soubor, se kterým by portál nenaběhl, se nepoužije a
důvod je v logu (`petka.prevzeti`).

### Plánovač

`petka scheduler` každou minutu spustí, co je na řadě: úlohy zapnutých sekcí (výchozí rozvrhy
jsou stejné jako CronJoby v `deploy/cronjobs.yaml`), každý zdroj s `rozvrh` jako úlohu
`zdroj-<id>` a hlídač. Každá úloha běží jako samostatný proces `petka beh <úloha>`, takže se
zapíše do tabulky `beh`, chyby jdou do GlitchTipu a upozornění do ntfy (pokud jsou nastavené).
Úloha, která ještě běží, se znovu nespustí. Stav všech úloh a tlačítko „Spustit teď“ jsou v `/admin/ulohy`. Co plánovač zmeškal (byl vypnutý), nedohání; hlídač
pak ohlásí, která úloha neproběhla.

```sh
docker compose exec scheduler petka scheduler --plan     # úlohy, rozvrhy, příští běhy
docker compose exec scheduler petka beh zdroj-deska      # spustit úlohu hned
docker compose logs -f scheduler
```

Rozvrhy jsou v místním čase (`portal.casove_pasmo`, výchozí Europe/Prague). Úlohu lze v
konfiguraci vypnout nebo jí dát jiný rozvrh:

```yaml
ulohy:
  deska: {rozvrh: "7 6-22 * * *"}     # jen přes den
  doprava: {zapnuto: false}
  zdroj-deska-strekov: {rozvrh: "*/30 * * * *"}
```

Rozvrh je cron s pěti poli: minuta, hodina, den v měsíci, měsíc, den v týdnu (`*`, čísla,
rozsahy `1-5`, kroky `*/15`, seznamy `2,14`; neděle je 0 i 7).

### Úlohy

Úlohy zapnutých sekcí a jejich výchozí rozvrh; `petka scheduler --plan` ukáže ty, které na vašem portálu opravdu
běží. Tabulku s kódem (`src/petka/beh/ulohy.py`) a s `deploy/` porovnává test `tests/test_deploy.py`.

| Úloha | Rozvrh | Kdy | Příkaz | Co dělá |
|---|---|---|---|---|
| `update` | `15 6 * * *` | denně 6:15 | `update` | stáhne nové zápisy a zpracuje usnesení |
| `deska` | `7 * * * *` | každou hodinu v :07 | `deska-update` | stáhne oznámení úředních desek |
| `deska-karty` | `23 7,11,14,18 * * *` | denně 7:23, 11:23, 14:23 a 18:23 | `deska-auto` | napíše a zkontroluje [karty pro lidi](karty-desky.md) |
| `doprava` | `*/10 * * * *` | každých 10 minut | `doprava-update` | uzavírky z NDIC |
| `mista` | `40 4 * * *` | denně 4:40 | `mista-update` | místa z OpenStreetMap |
| `mista-doplnky` | `30 5 * * 0` | v neděli 5:30 | `mista-doplnky` | otevírací doby z webů míst |
| `rozpocet` | `41 5 * * *` | denně 5:41 | `rozpocet-update` | výkazy z Monitoru státní pokladny |
| `ulice` | `47 3 2 * *` | 2. den v měsíci 3:47 | `ulice-update` | ulice a hranice z RÚIAN |
| `muj-prehled-push` | `7 7-21 * * *` | každou hodinu v :07 od 7 do 21 | `muj-prehled-push` | upozornění odběratelům Mého přehledu |
| `hlidac` | `*/15 * * * *` | každých 15 minut | `hlidac` | ověří, že všechny úlohy proběhly |

Každá úloha se zapíše do tabulky `beh`. Upozornění přijde podle pravidla úlohy (`ulohy.py`): po každém běhu, jen když něco
čeká na člověka, nebo jen při chybě. Hlídač ověří, že každá úloha doběhla v čase daném její `mezera`, jinak jednou nahlásí
„neproběhlo“. Zdroje z konfigurace mají vlastní úlohy `zdroj-<id>` podle svého `rozvrh` ([ZDROJE.md](ZDROJE.md)).

### Zálohy a aktualizace

- Databáze: `docker compose exec db pg_dump -U app app | gzip > zaloha-$(date +%F).sql.gz`.
- Konfigurace: složka `konfigurace/` (soubor i historie).
- Aktualizace: `git pull && docker compose up -d --build`.

## Kubernetes

[`deploy/`](../deploy/) je kustomize základ bez namespace, tajemství a domén (co doplní cluster,
popisuje `deploy/kustomization.yaml`). Úlohy sekcí jsou CronJoby
([přehled](#úlohy)); zdroje z konfigurace spouští Deployment `zdroje`
(`petka scheduler --jen-zdroje`), protože jejich seznam je v konfiguraci, ne v `deploy/`.
