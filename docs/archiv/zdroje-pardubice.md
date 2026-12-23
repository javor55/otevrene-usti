# Zdroje dat Otevřené Pětky

> **Archiv.** Zdroje původního portálu Otevřená Pětka (MO Pardubice V) s ověřenými vadami. Obecný popis je v [DATA-SOURCES.md](../DATA-SOURCES.md), úlohy v [PROVOZ.md](../PROVOZ.md#úlohy).

Odkud Pětka bere data, jak je stahuje, co opisuje ručně, jaké mají zdroje vady a co by pomohlo
od jejich vlastníků. Kdo mění zdroj nebo jeho čtení, zapíše změnu i sem, nic jiného to nehlídá.

Pětku čte i aplikace [Otevřené Pardubice](https://github.com/xaralis/otevrene-pardubice).
Ta si u sebe vede jen to, jak data používá a jestli stačí pro ostrou verzi
([`docs/DATA-SOURCES.md`](https://github.com/xaralis/otevrene-pardubice/blob/main/docs/DATA-SOURCES.md)),
o samotných zdrojích odkazuje sem.

Stav k 2. 12. 2026. Údaje přenesené z dokumentu aplikace mají u sebe datum, kdy byly ověřené.
Joby jsou popsané v [`deploy/`](../../deploy/) a jejich rozvrhy v sekci [Joby](#joby). Příkaz je vždy
`petka <příkaz>` (totéž co `usneseni <příkaz>`).

## Souhrn

| Zdroj | Vlastník | Jak | Job | Ručně vedené | Hlavní vada |
|---|---|---|---|---|---|
| [Usnesení a hlasování](#usnesení-a-hlasování) | ÚMO Pardubice V, pardubice.eu | PDF zápisů, čtení přes Claude API | `update`, denně 6:15 | `config/usneseni/members.yaml` | jen PDF, jmenovité hlasování chybí |
| [Úřední deska](#úřední-deska) | město, pardubice.eu | oficiální export OFN (JSON-LD) | `deska-update` | polidštěné texty schvaluje člověk | jen magistrát a MO V |
| [Uzavírky](#uzavírky) | ŘSD, NDIC | DATEX II, HTTP PULL s předplatným | `doprava-update`, po 10 min | – | lokace TMC nejdou zveřejnit |
| [Rozpočet](#rozpočet) | Monitor státní pokladny; Pardubice GORDIC | export Excel z ReportViewer | `rozpocet-update` | kapitoly z xls ekonomického odboru | bez kapitol a ukazatelů, CSV vypnuté |
| [Místa](#místa) | OpenStreetMap, All The Places, weby | Overpass, CC0 feed, JSON-LD | `mista-update`, `mista-doplnky` | soubor `sekce.mista.hodiny` | úplnost neznámá |
| [Ulice a obvody](#ulice-a-obvody) | ČÚZK, RÚIAN | prohlížecí služba ArcGIS | `ulice-update` | – | – |
| [Mapové podklady](#mapové-podklady) | OSM, Protomaps, ČÚZK | výřez pmtiles | ručně | – | datum výřezu nikde |
| [Ankety](#ankety) | Otevřená Pětka | vlastní | – | – | – |

## Joby

CronJoby jsou v [`deploy/cronjobs.yaml`](../../deploy/cronjobs.yaml). Cluster
(homelab) je bere ze stejného commitu, ze kterého je image, takže rozvrh se mění tady, v jednom PR
s kódem. Časy jsou v Europe/Prague. Test `tests/test_deploy.py` hlídá, že tabulka a `deploy/`
sedí: každý CronJob má řádek se stejným rozvrhem a naopak.

| CronJob | Rozvrh | Kdy | Příkaz | Zdroj |
|---|---|---|---|---|
| `update` | `15 6 * * *` | denně 6:15 | `update` | [Usnesení a hlasování](#usnesení-a-hlasování) |
| `deska` | `7 * * * *` | každou hodinu v :07 | `deska-update` | [Úřední deska](#úřední-deska) |
| `deska-karty` | `23 7,11,14,18 * * *` | denně 7:23, 11:23, 14:23 a 18:23 | `deska-auto` | [Úřední deska](#úřední-deska), karty pro lidi |
| `doprava` | `*/10 * * * *` | každých 10 minut | `doprava-update` | [Uzavírky](#uzavírky) |
| `mista` | `40 4 * * *` | denně 4:40 | `mista-update` | [Místa](#místa) |
| `mista-doplnky` | `30 5 * * 0` | v neděli 5:30 | `mista-doplnky` | [Místa](#místa) |
| `rozpocet` | `41 5 * * *` | denně 5:41 | `rozpocet-update` | [Rozpočet](#rozpočet) |
| `ulice` | `47 3 2 * *` | 2. den v měsíci 3:47 | `ulice-update` | [Ulice a obvody](#ulice-a-obvody) |
| `muj-prehled-push` | `7 7-21 * * *` | každou hodinu v :07 od 7 do 21 | `muj-prehled-push` | upozornění Můj přehled, žádný zdroj |
| `hlidac` | `*/15 * * * *` | každých 15 minut | `hlidac` | kontrola, že všechny joby proběhly, žádný zdroj |

Každý CronJob kromě hlídače spouští `usneseni beh <název>` ([`src/petka/beh/`](../../src/petka/beh/)):
běh se zapíše do tabulky `beh`, chyby jdou do GlitchTipu a notifikace do ntfy podle pravidla úlohy
(`ulohy.py`: po každém běhu, jen když něco čeká na člověka, nebo jen při chybě). Tabulka výše
ukazuje příkaz, který `beh` nakonec spustí. Hlídač každých 15 minut ověří, že každá úloha
doběhla v čase daném její `mezera`, jinak jednou nahlásí „neproběhlo“, a pošle heartbeat do Uptime Kuma.

Zdroje z konfigurace (`zdroje:` s `rozvrh`, [návod](../ZDROJE.md)) nemají CronJob: jejich seznam je
v konfiguraci, ne v `deploy/`. Spouští je plánovač `scheduler --jen-zdroje`
([`deploy/zdroje.yaml`](../../deploy/zdroje.yaml)), každý jako `beh zdroj-<id>`. Bez Kubernetes
(docker-compose) spouští `petka scheduler` všechny úlohy i zdroje sám ([provoz](../PROVOZ.md)).

Zálohu databáze
(`db-backup`, denně 2:30) vede homelab spolu s Postgresem, s daty Pětky nesouvisí.

Ručně se job pustí z CronJobu, např. `kubectl -n otevrena-petka create job --from=cronjob/update update-rucne`.

## Usnesení a hlasování

- **Odkud:** PDF usnesení a zápisů ZMO a RMO Pardubice V na
  [pardubice.eu/zapisy-z-jednani-zmo5](https://pardubice.eu/zapisy-z-jednani-zmo5) a
  `/zapisy-z-jednani-rmo5`, po ročníkových stránkách s nepravidelnými adresami
  (`src/petka/usneseni/scrape.py`). Text z PDF, sken přepíše Claude.
- **Zpracování:** `update` stáhne nové PDF, Claude API z textu vyčte jednání, usnesení a
  hlasování (`parse.py`, `enrich.py`), pak načte, spočítá embeddingy (bge-m3 na vlastním
  serveru) a zapíše otevřená data ([`docs/otevrena-data.md`](../otevrena-data.md)). Po dvou
  neúspěšných pokusech na tutéž verzi textu jednání odloží (`data/usneseni/attempts.json`),
  `petka process <id>` to obejde.
- **Členové:** kandidátky a výsledky voleb z [volby.cz](https://www.volby.cz)
  (`config/usneseni/members.yaml`), členy rady a nástupy náhradníků Pětka odvozuje z prezence.
- **Vady:** jen PDF. Jmenovité hlasování zápis neuvádí, kdo jak hlasoval, se odhaduje
  z prezence. Titulky se liší (ustavující ZMO 18. 11. 2026 vyšlo bez čísla jednání a scraper ho
  přeskakoval). V úředním PDF bývají překlepy (usnesení 4/2026 Z: „18. 11. 2022“).
- **Co chtít:** viz [Doporučení pro úřad](../otevrena-data.md#doporučení-pro-úřad).

## Úřední deska

- **Odkud:** oficiální export města podle OFN Úřední deska,
  `pardubice.eu/export/official-board-json` (magistrát, v NKOD) a `?district_id=5` (MO V)
  (`src/petka/uredni_deska/source.py`). Posílá `Cache-Control: no-store`, ETag ani
  Last-Modified nemá. Co z exportu zmizí, bylo sejmuto; historii drží Pětka.
- **Polidštění:** návrh karty píše Claude, hodnotí ho druhé volání a publikuje člověk
  (`deska-auto`, `deska-drafts`, `deska-publish`); dnes schvaluje starosta MO V.
- **Ověřeno 16. 11. 2026** (z dokumentu aplikace): 408 položek, visí 327 (magistrát 245, MO V
  82), 176 visí déle než 3 měsíce (odpovědi na žádosti z let 2012–2020, rozpočty, „do 2222“).
  Polidštěnou verzi má 50 oznámení MO V, magistrát žádné. 7 dokumentů visí na obou deskách se
  stejným č. j. Asi 13 oznámení magistrátu za měsíc se týká jiných obcí jeho správního obvodu.
- **Vady:** Pětka čte jen magistrát a MO V, ačkoli export má všechny obvody (`?district_id=1`
  až `8`, otevrena-petka#9). Export nemá místo ani obec oznámení; místo mají jen polidštěné
  karty. Oznámení pro jednoho člověka (doručení, výzvy provozovatelům vozidel) nesou jména
  a SPZ.
- **Co chtít od města:** potvrzení, že desku lze číst za všechny obvody, a kdo smí polidštěné
  texty schvalovat a odpovídá za ně. U oznámení strojově místo, kterého se týká.

## Uzavírky

- **Odkud:** NDIC (ŘSD), snímek „DATEX II – Běžné dopravní informace“ přes HTTP PULL
  s předplatným (`NDIC_URL`, `NDIC_USER`, `NDIC_PASSWORD`; `src/petka/uzavirky/source.py`).
  Uzavírky, práce, nehody v celé zemi; Pětka si nechá pardubické.
- **Vady:** místo je úsek Global Network v S-JTSK; lokace TMC (ALERT-C) Pětka nečte, licence
  tabulky lokací nedovoluje jejich obsah zveřejnit.

## Rozpočet

Odkud se bere, určuje `sekce.rozpocet.adapter`.

### `monitor` (výchozí, kterákoli obec)

- **Odkud:** [Monitor státní pokladny](https://monitor.statnipokladna.gov.cz/) Ministerstva financí, otevřená data
  výkazu FIN 2-12 M, řádky s IČO obce (`uzemi.obec.ico`). Měsíční soubory za celou republiku, asi 25 MB; stáhnou se jen
  při změně. Roky od `sekce.rozpocet.od` (výchozí posledních osm).
- **Co je k dispozici:** příjmy a výdaje po paragrafech a položkách, schválený rozpočet, rozpočet po změnách, skutečnost.
- **Vady:** bez dodavatelů, faktur a kapitol; zpoždění zhruba měsíc; obvody bez vlastního IČO jsou sloučené s městem. Malé
  obce posílají výkaz jen čtvrtletně, pak se vezme poslední měsíc, ve kterém jsou.
- Podrobně o formátu a konsolidaci: [rozpocet-reserse.md](rozpocet-reserse.md).

### `gordic` (jen Pardubice)

- **Odkud:** rozklikávací rozpočet města (GORDIC, Reporting Services nad GINIS)
  [rozpocet.pardubice.eu](https://rozpocet.pardubice.eu/gordic/Rozpocet/), MO V jako pseudo-IČO
  05274046, roky 2018+, export Excel s rozbaleným stromem (`src/petka/rozpocet/source.py`).
  Kapitoly a závazné ukazatele z měsíčního „čerpání rozpočtu“ ekonomického odboru ÚMO V
  (xls, import `petka rozpocet-kapitoly`).
- **Vady:** CSV a XML export je vypnutý (404), Excel jde jen přes relaci ReportViewer.
  Kapitoly (ORJ) a závazné ukazatele GORDIC neumí. „Úroky z vklad. účtu“ jsou ve skutečnosti
  převod podílu z poplatku za odpad.
- **Co chtít od města:** CSV export a kapitoly se závaznými ukazateli strojově.

## Místa

- **Odkud:** OpenStreetMap přes Overpass, jeden dotaz denně za celé město
  (`src/petka/mista/osm.py`, [`docs/mista.md`](../mista.md)), ODbL. Otevírací doby doplňuje
  [All The Places](https://alltheplaces.xyz) (CC0), JSON-LD vlastních webů míst a ručně vedený
  soubor `sekce.mista.hodiny` (úřady, knihovny, bazény; Pardubice `priklady/pardubice/mista/hodiny.json`).
- **Vady:** úplnost neznámá (kontejnery, stojany). Oficiální vrstvy kontejnerů geoportál
  neexportuje.
- **Co chtít od města:** zapnout export vrstev geoportálu (odpady, kontejnery, sběrné dvory).

## Ulice a obvody

RÚIAN přes [prohlížecí službu ČÚZK](https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/Prohlizeci_sluzba_nad_daty_RUIAN/MapServer):
ulice města s geometrií (`ulice-update`, cache `ruian_cache`) a hranice obvodů. Licence ČÚZK
s uvedením zdroje.

## Mapové podklady

`src/petka/web/static/map/style.json` a výřez `pardubice.pmtiles` z OSM a Protomaps, ortofoto
ČÚZK. Datum výřezu nikde uvedené není.

## Ankety

Vlastní data Pětky (`/api/v1/ankety`), jeden hlas na zařízení.

## Odstraněné pardubické zdroje

Blokové čištění, svoz odpadu, separační dvory, velkoobjemové kontejnery, parkování (obsazenost,
ceníky, SMS kódy, automaty, zóny), podněty z Dej Tipu a statistiky knihovny MO Pardubice V
měly vlastní kód napsaný přímo na formáty pardubických úřadů a firem. Byly odstraněny, protože
jinde nefungují (docs/ZLEPSENI.md, bod 7). Najdete je v historii gitu (před commitem, který tento
odstavec přidal) a v původním repozitáři Otevřené Pětky. Podobná data jiného města se dnes
přidávají jako zdroj v konfiguraci ([ZDROJE.md](../ZDROJE.md)) a ukazují vlastní sekcí `typ: seznam`.
