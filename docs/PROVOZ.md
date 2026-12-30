# Provoz: jak portál spustit

Portál běží na jednom stroji přes **docker-compose**. Jak připravit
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
| `bootstrap` | při každém startu jednou: datový svazek z obrazu, migrace, načtení dat sekcí; pak skončí. Nic nestahuje, web na něj čeká |
| `web` | web, REST API, MCP a `/admin` (`petka serve`) |
| `scheduler` | plánovač: úlohy sekcí a zdroje podle rozvrhu (`petka scheduler`) |

### Konfigurace

Celý portál popisuje `konfigurace/portal.yaml` ([vzory](../config/priklady/), popis polí
`docker compose run --rm web petka config schema`). Upravit jde dvěma způsoby:

- v administraci `/admin/konfigurace` (když je v `.env` nastavený `ADMIN_TOKEN`, aspoň 16 znaků): editor s kontrolou při psaní,
  historie verzí v `konfigurace/historie/`;
- přímo v souboru; kontrola: `docker compose run --rm web petka config validate`.

Web novou konfiguraci použije po tlačítku **Použít změny** v `/admin/konfigurace` (nebo po `docker compose restart web`), plánovač
si ji převezme sám do minuty a běžící úlohy nepřeruší. Soubor, se kterým by portál nenaběhl, se nepoužije a
důvod je v logu (`petka.prevzeti`).

### Plánovač

`petka scheduler` každou minutu spustí, co je na řadě: úlohy zapnutých sekcí (výchozí rozvrhy
jsou [níže](#úlohy)), každý zdroj s `rozvrh` jako úlohu
`zdroj-<id>` a hlídač. Každá úloha běží jako samostatný proces `petka beh <úloha>`, takže se
zapíše do tabulky `beh`, chyby jdou do GlitchTipu a upozornění do ntfy (pokud jsou nastavené).
Úloha, která ještě běží, se znovu nespustí, a úlohy se stejnými daty (usnesení; karty desky) neběží zároveň. Vše
se ovládá v `/admin/ulohy`: spustit, zastavit, pozastavit, průběh a záznam běhu. Co plánovač zmeškal (byl vypnutý), nedohání; hlídač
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

Rozvrh jde nastavit i bez editoru na stránce úlohy v `/admin/ulohy` (*Kdy se spouští*), zapíše se sem. Rozvrh je cron s pěti poli: minuta, hodina, den v měsíci, měsíc, den v týdnu (`*`, čísla,
rozsahy `1-5`, kroky `*/15`, seznamy `2,14`; neděle je 0 i 7).

### Úlohy

Úlohy zapnutých sekcí a jejich výchozí rozvrh; `petka scheduler --plan` ukáže ty, které na vašem portálu opravdu
běží. Tabulku s kódem (`src/petka/beh/ulohy.py`) porovnává test `tests/test_deploy.py`.

| Úloha | Rozvrh | Kdy | Příkaz | Co dělá |
|---|---|---|---|---|
| `update` | `15 6 * * *` | denně 6:15 | `update` | stáhne nové zápisy a zpracuje usnesení |
| `deska` | `7 * * * *` | každou hodinu v :07 | `deska-update` | stáhne oznámení úředních desek |
| `deska-karty` | `23 7,11,14,18 * * *` | denně 7:23, 11:23, 14:23 a 18:23 | `deska-auto` | napíše a zkontroluje [karty pro lidi](karty-desky.md) |
| `zaloha` | `30 2 * * *` | denně 2:30 | `zaloha` | záloha databáze, dat a konfigurace ke stažení v `/admin/zalohy` |
| `doprava` | `*/10 * * * *` | každých 10 minut | `doprava-update` | uzavírky z NDIC |
| `mista` | `40 4 * * *` | denně 4:40 | `mista-update` | místa z OpenStreetMap |
| `mista-doplnky` | `30 5 * * 0` | v neděli 5:30 | `mista-doplnky` | otevírací doby z webů míst |
| `zastupitele` | `35 5 * * *` | denně 5:35 | `zastupitele-update` | složení zastupitelstva a rady, hlasování podle jmen, účast na jednáních |
| `rozpocet` | `41 5 * * *` | denně 5:41 | `rozpocet-update` | výkazy z Monitoru státní pokladny |
| `ulice` | `47 3 2 * *` | 2. den v měsíci 3:47 | `ulice-update` | ulice a hranice z RÚIAN |
| `okoli` | `53 3 3 * *` | 3. den v měsíci 3:53 | `okoli-update` | spádové školy podle adres |
| `muj-prehled-push` | `*/15 7-20 * * *` | každých 15 minut od 7 do 20:45 | `muj-prehled-push` | upozornění odběratelům Mého přehledu: výpadky hned, ostatní v prvním kole ráno |
| `muj-prehled-email` | `12 7 * * *` | denně 7:12 | `muj-prehled-email` | ranní souhrn Mého přehledu e-mailem, jen komu je co poslat |
| `hlidac` | `*/15 * * * *` | každých 15 minut | `hlidac` | ověří, že všechny úlohy proběhly |

Každá úloha se zapíše do tabulky `beh`. Upozornění přijde podle pravidla úlohy (`ulohy.py`): po každém běhu, jen když něco
čeká na člověka, nebo jen při chybě. Hlídač ověří, že každá úloha doběhla v čase daném její `mezera`, jinak jednou nahlásí
„neproběhlo“. Zdroje z konfigurace mají vlastní úlohy `zdroj-<id>` podle svého `rozvrh` ([ZDROJE.md](ZDROJE.md)).

Jen na vyžádání z `/admin/ulohy` (*Na zkoušku*), bez rozvrhu a hlídače: `model-zkouska` (jeden dotaz na model),
`deska-karty-zkouska` (karty u 3 oznámení), `usneseni-stazeni` (jen stažení, bez modelu) a `usneseni-zkouska` (2 nejnovější
jednání). Po zkoušce je v souhrnu odhad tokenů na zbytek.

Průběh běhu si plánovač a web předávají soubory v `DATA_DIR/behy/<úloha>/`: záznam posledních 10 běhů, `stav.json` běžící
úlohy a `zastavit`, kterým web požádá o konec. `DATA_DIR/behy/model.json` existuje, dokud služba s modelem nejede. Běh, který
kvůli ní skončil nebo ho přerušila aktualizace portálu, si do `beh_pozadavky` zapíše vlastní pokračování (za hodinu, resp. minutu).

### Zálohy a aktualizace

- Zálohy: `/admin/zalohy`, denně samy, tam jde nastavit i jednou týdně nebo vypnout; obsah a obnova v [NASAZENI.md](NASAZENI.md#8-provoz).
- Aktualizace: `git pull && docker compose up -d --build`.
