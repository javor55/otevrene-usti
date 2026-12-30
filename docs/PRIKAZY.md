# Příkazy `petka`

Soubor vytváří `scripts/prikazy.py` z nápovědy příkazů, ručně ho neupravujte.

V docker-compose se příkaz pouští v běžícím kontejneru, např. `docker compose exec web petka config validate`,
při místním vývoji `uv run petka …`. Podrobnosti dá `petka <příkaz> --help`. Příkaz `usneseni` je starší jméno téhož.
Většinu úloh spouští sám plánovač a jdou pustit i tlačítkem v `/admin/ulohy`.

## Provoz

| Příkaz | Co dělá |
|---|---|
| `petka serve [--host host] [--port port]` | spustí web, API a MCP server |
| `petka scheduler [--plan] [--bez-hlidace] [--jen ULOHA]` | plánovač: spouští úlohy a zdroje podle rozvrhu |
| `petka bootstrap` | příprava před startem: databáze a data přiložená k obrazu |
| `petka beh ULOHA` | spustí jednu plánovanou úlohu se zápisem do tabulky beh a hlášením chyb |
| `petka hlidac` | zkontroluje, že úlohy běží podle rozvrhu, a ohlásí se do Uptime Kuma |
| `petka zdravi` | kontrola zdraví plánovače: 0, když se hlídač za posledních 20 minut ozval |
| `petka zaloha` | zazálohuje databázi, data a konfiguraci do jednoho souboru (DATA_DIR/zalohy, stažení v /admin/zalohy) |

## Konfigurace a nové město

| Příkaz | Co dělá |
|---|---|
| `petka config validate\|schema [soubor]` | zkontroluje konfiguraci (validate) nebo vypíše její schéma (schema) |
| `petka mesto obec` | vypíše blok uzemi pro nové město podle RÚIAN (docs/NOVE-MESTO.md) |
| `petka mapa stav\|stahnout [--build build] [--maxzoom maxzoom]` | mapový podklad: co web používá (stav), nebo stáhnout výřez města z Protomaps (stahnout) |
| `petka zdroj seznam\|vyzkouset\|stahnout [id …] [--force] [--limit limit]` | zdroje z konfigurace: seznam, vyzkoušet (bez databáze), stáhnout (docs/ZDROJE.md) |
| `petka model [--pdf pdf]` | položí nastavenému jazykovému modelu jednu malou otázku: klíč, schéma, čeština |

## Usnesení

| Příkaz | Co dělá |
|---|---|
| `petka update` | celý běh usnesení: fetch, process, load, embed, export |
| `petka fetch [--only only] [--force]` | projde stránky orgánů (organy[].zapisy), stáhne nová PDF a vytáhne z nich text |
| `petka process [ids …] [--nejvyse N]` | rozebere a doplní jazykovým modelem jednání, která ještě nejsou zpracovaná |
| `petka check [ids …]` | sestaví jednání z uložených výsledků a vypíše nesrovnalosti |
| `petka status` | u kterých jednání je text, rozbor a doplnění |
| `petka load [ids …]` | znovu naplní databázi usnesení z datové složky |
| `petka embed` | dopočítá chybějící embeddingy pro hledání podle významu |
| `petka export` | zapíše soubory otevřených dat |
| `petka agent-prepare-parse id` | zapíše zadání pro ruční zpracování agentem, krok parse (docs/agent-backfill.md) |
| `petka agent-accept-parse id` | zkontroluje a uloží výsledek work/<id>/parse.json |
| `petka agent-prepare-enrich id` | zapíše zadání pro ruční zpracování agentem, krok enrich (docs/agent-backfill.md) |
| `petka agent-accept-enrich id` | zkontroluje a uloží výsledek work/<id>/enrich.json |

## Zastupitelé

| Příkaz | Co dělá |
|---|---|
| `petka zastupitele-update [--jen-nahrat]` | stáhne složení zastupitelstva a rady, hlasování podle jmen a účast (`organy[].clenove`) a uloží je |

## Úřední deska

| Příkaz | Co dělá |
|---|---|
| `petka deska-update` | stáhne úřední desky a uloží nová a změněná oznámení |
| `petka deska-auto [ID …] [--z-webu] [--nejvyse N]` | napíše, ohodnotí a zveřejní karty nových oznámení; slabé počkají na člověka, pozdní kopie se připojí ke své kartě |
| `petka deska-drafts [ID …] [--z-webu]` | navrhne karty k vyvěšeným oznámením, která je nemají (nebo k zadaným) |
| `petka deska-cekajici` | vypíše karty, které čekají na člověka, jako JSON |
| `petka deska-publish [ID …]` | schválí návrhy karet; na webu je ukáže `deska-load` |
| `petka deska-reject [ID …]` | zamítne návrhy karet (zůstanou uložené, aby se nenavrhly znovu) |
| `petka deska-score [ID …] [--z-webu]` | ohodnotí zveřejněné karty (všechny, nebo zadané), nic dalšího nemění |
| `petka deska-improve [ID …] [--z-webu]` | přepíše zveřejněné karty, které neprošly hodnocením; dobrý přepis kartu nahradí |
| `petka deska-load` | nahraje karty ze složky do databáze |

## Ostatní sekce

| Příkaz | Co dělá |
|---|---|
| `petka rozpocet-update [--unit JEDNOTKA\|all] [ROK …]` | stáhne rozpočet za roky, které je potřeba obnovit, nebo za zadané (Monitor státní pokladny; s adaptérem gordic rozklikávací rozpočet Pardubic) |
| `petka rozpocet-kapitoly SOUBOR.xls` | jen adaptér gordic: převede měsíční Čerpání rozpočtu (.xls) na kapitoly roku ve složce sekce.rozpocet.kapitoly |
| `petka doprava-update [--soubor soubor]` | stáhne dopravní informace NDIC (uzavírky, práce, nehody) a uloží ty, které se týkají města |
| `petka ulice-update` | stáhne ulice města z RÚIAN, jen co chybí |
| `petka mista-update [--soubor soubor] [--force]` | stáhne místa ve městě z OpenStreetMap; export, který se scvrkl pod 70 %, odmítne |
| `petka mista-doplnky [--jen jen]` | doplní otevírací doby místům, která je v OSM nemají (All The Places, weby míst, vlastní seznam sekce.mista.hodiny) |
| `petka okoli-update` | stáhne spádové školy podle adres (`sekce.okoli.skoly`) |
| `petka muj-prehled-push` | pošle upozornění do prohlížečů: co je od minula nového v ulicích, které si lidé vybrali |
| `petka muj-prehled-email` | pošle ranní souhrn e-mailem těm, pro které je v jejich ulicích něco nového |
| `petka muj-prehled-vapid` | vypíše nový pár klíčů VAPID pro upozornění v prohlížeči |
