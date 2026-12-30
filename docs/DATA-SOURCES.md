# Odkud portál bere data

Zdroje vestavěných sekcí: co je zdroj, jak se čte a jaké má vady. Které z nich portál používá, říká jeho konfigurace.
Vlastní zdroje (aktuality, seznamy, mapy, cokoli s API nebo souborem) popisuje [ZDROJE.md](ZDROJE.md), rozvrh úloh
[PROVOZ.md](PROVOZ.md#úlohy). Kdo mění čtení zdroje, zapíše změnu i sem.

| Sekce | Zdroj | Vlastník | Co je potřeba | Hlavní vada |
|---|---|---|---|---|
| [Usnesení](#usnesení) | PDF zápisů a usnesení na webu úřadu | obec, obvody | adresy stránek v `organy` | jen PDF, jmenovité hlasování často chybí |
| [Zastupitelé](#zastupitelé) | stránky a PDF orgánů na webu úřadu | obec | `organy[].clenove` | každé město má dokument s hlasováním v jiném tvaru |
| [Úřední deska](#úřední-deska) | export OFN, RSS nebo stránka desky | obec, obvody | zdroje v `sekce.uredni-deska.zdroje` | oznámení nemá místo ani obec |
| [Rozpočet](#rozpočet) | Monitor státní pokladny | Ministerstvo financí | IČO obce | bez dodavatelů a faktur |
| [Uzavírky](#uzavírky) | NDIC, DATEX II | ŘSD | předplatné (zdarma), `NDIC_*` v `.env` | jen to, co se do NDIC hlásí |
| [Místa](#místa) | OpenStreetMap, All The Places, weby míst | přispěvatelé OSM | nic | úplnost neznámá |
| [Ulice a obvody](#ulice-a-obvody) | RÚIAN | ČÚZK | kód obce | – |
| [Služby u vás](#služby-u-vás) | OpenStreetMap, mapový server města | OSM, obec | školy: `sekce.okoli.skoly` | vzdálenost vzdušnou čarou |
| [Výpadky](#výpadky) | weby vodáren a tepláren, úřední desky | firmy, obec | zdroje s `druh: vypadek`, `sekce.vypadky` | náhlé poruchy elektřiny a plynu chybí |
| [Kalendář](#kalendář) | kalendář města, stránky s termíny, MŠMT | obec, pořadatelé, stát | zdroje s `druh: akce`, `jednani`, `svoz` | změny a zrušení jen podle zdroje |
| [Mapa](#mapa) | OpenStreetMap přes Protomaps, ortofoto ČÚZK | OSM, ČÚZK | `petka mapa stahnout` | výřez se neobnovuje sám |
| [Ankety](#ankety) | vlastní data portálu | provozovatel | nic | – |

Konkrétní města: [Ústí nad Labem](ZDROJE-USTI.md), v archivu [Pardubice V](archiv/zdroje-pardubice.md).

## Zastupitelé

- **Odkud:** `organy[].clenove`: stránka se složením, PDF s hlasováním podle jmen, PDF s tabulkou účasti, videa a výbory
  ([ZDROJE.md, kap. 10](ZDROJE.md#10-zastupitelé-kdo-tam-je-a-jak-hlasuje); `src/petka/zastupitele`).
- **Zpracování:** čte program, ne jazykový model. Hlasování se ukáže, jen když jména sedí se součty v dokumentu.
- **Vady:** starší dokumenty Ústí nechávají u jména prázdno a neříkají, jestli člověk chyběl, nebo nehlasoval (web píše „bez hlasu“).
  Rada hlasování podle jmen nezveřejňuje.

## Usnesení

- **Odkud:** stránky orgánu s odkazy na PDF (`organy[].zapisy`: `stranky`, `odkazy`, `vzor`; `src/petka/usneseni/scrape.py`).
  Text se bere z PDF, sken přepíše jazykový model.
- **Zpracování:** usnesení se rozdělí podle čísel (`cislo`), hlasování, názvy, shrnutí a témata doplní jazykový model
  (`parse.py`, `enrich.py`); bez klíče zůstanou názvy z dokumentu. Výsledek vyjde i jako [otevřená data](otevrena-data.md).
  Jednání, které model dvakrát nezvládl, se odloží a zpracovat jde [ručně](agent-backfill.md).
- **Členové:** soubor `sekce.usneseni.clenove` (kandidátky a výsledky z [volby.cz](https://www.volby.cz)), pokud ho město má.
- **Vady:** jen PDF s nepravidelnými názvy a překlepy v datech. Kde zápis nevypisuje, kdo jak hlasoval, je to na webu označené
  jako odhad z prezence, nebo hlasování chybí.
- **Co chtít od úřadu:** [Doporučení pro úřad](otevrena-data.md#doporučení-pro-úřad).

## Úřední deska

- **Odkud:** nejlépe export podle otevřené formální normy Úřední desky (JSON-LD), jinak RSS nebo HTML desky. Každá deska je
  jeden zdroj konfigurace.
- **Historie:** co z desky zmizí, bere portál jako sejmuté a dál ukazuje v archivu; úřad sejmuté dokumenty obvykle nenabízí.
- **Karty pro lidi:** [karty-desky.md](karty-desky.md).
- **Vady:** oznámení nemá strojově místo ani obec. Oznámení pro jednoho člověka (doručení písemností) nesou jména; na kartách
  nejsou a po sejmutí je portál neuvádí ani v názvu.
- **Co chtít od úřadu:** export OFN i za obvody a u oznámení místo, kterého se týká.

## Rozpočet

- **Odkud:** [Monitor státní pokladny](https://monitor.statnipokladna.gov.cz/), otevřená data výkazu FIN 2-12 M, řádky s IČO
  obce (`uzemi.obec.ico`). Měsíční soubory za celou republiku mají asi 25 MB a stáhnou se jen při změně. Roky od
  `sekce.rozpocet.od` (výchozí posledních osm).
- **Co je k dispozici:** příjmy a výdaje po paragrafech a položkách: schválený rozpočet, rozpočet po změnách, skutečnost.
- **Vady:** bez dodavatelů, faktur a kapitol, zpoždění zhruba měsíc, obvody bez vlastního IČO jsou sloučené s městem. Malé obce
  posílají výkaz čtvrtletně, pak se vezme poslední měsíc, ve kterém jsou.
- Podrobně o formátu a konsolidaci: [rešerše](archiv/rozpocet-reserse.md).
- **`adapter: gordic`** čte rozklikávací rozpočet GORDIC (dnes jen Pardubice, [popis](archiv/zdroje-pardubice.md#rozpočet)).

## Uzavírky

- **Odkud:** NDIC (ŘSD), „DATEX II – Běžné dopravní informace“ přes HTTP s předplatným (`NDIC_URL`, `NDIC_USER`,
  `NDIC_PASSWORD`; `src/petka/uzavirky/source.py`), každých deset minut. Portál si nechá události ve svém území.
  [Podmínky ŘSD](ndic-podminky-1.0.4.pdf).
- **Vady:** jsou tu jen události, které někdo do NDIC nahlásil. Tabulku lokací TMC licence nedovoluje zveřejnit, místo se bere
  ze souřadnic.

## Místa

- **Odkud:** OpenStreetMap přes Overpass, jeden dotaz denně za celou obec ([formát](mista.md)), licence ODbL. Otevírací doby
  doplňuje [All The Places](https://alltheplaces.xyz) (CC0), strukturovaná data webů míst a ručně vedený soubor
  `sekce.mista.hodiny`.
- **Vady:** úplnost neznámá, hlavně u kontejnerů a stojanů. Má-li město vlastní vrstvu v geoportálu, je lepší přidat ji jako
  zdroj ([ZDROJE.md](ZDROJE.md)).

## Ulice a obvody

RÚIAN přes [prohlížecí službu ČÚZK](https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/Prohlizeci_sluzba_nad_daty_RUIAN/MapServer):
ulice obce s geometrií a hranice obvodů, jednou měsíčně. Licence ČÚZK s uvedením zdroje.

## Služby u vás

- **Odkud:** nejbližší místa ze sekce Místa a ze zdrojů s polohou, školy z vrstvy ArcGIS s bodem pro každou adresu
  (`src/petka/okoli`), sběrné dvory opsané z webu města do konfigurace.
- **Vady:** otevírací dobu má jen část míst, složitější zápis (sezony) web vynechá. Dvory a jejich hodiny se neaktualizují samy, web
  proto píše, kdy je někdo naposledy porovnal s webem města.

## Výpadky

- **Odkud:** záznamy zdrojů s `druh: vypadek` (`src/petka/vypadky`) a oznámení o přerušení dodávek z úřední desky. V Ústí [SčVK](https://www.scvk.cz/vodovody-a-kanalizace/odstavky-a-havarie/)
  a [ČEZ Teplárenská](https://www.cezteplarenska.cz/cs/podpora/letni-odstavky). Weby licenci neuvádějí, portál přebírá jen kde a kdy a odkazuje na hlášení.
- **Vady:** konec havárie je odhad firmy. Ulice a hodiny z oznámení úřadu jsou z přepisu jazykovým modelem; dokud přepis není, je známý jen den.

## Kalendář

- **Odkud:** záznamy zdrojů s `druh: akce` (`src/petka/akce.py`). V Ústí veřejné rozhraní kalendáře města.
- **Zasedání a svozy:** zdroje s `druh: jednani` a `svoz` ze stránek města a obvodů; den bez data se neuloží.
- **Svátky** se počítají, **školní prázdniny** jsou z dokumentů MŠMT „Organizace školního roku“ pro všechny okresy
  (`src/petka/kalendar/prazdniny.json`). Další rok doplní `python scripts/prazdniny.py <adresa PDF>`.
- **Vady:** názvy jsou, jak je napsal pořadatel, často velkými písmeny. Do Termínů akce nejdou a do Novinek jen ty, u kterých zdroj říká, kdy byly zveřejněné; jinak by je zahltily.

## Mapa

Podklad je výřez OpenStreetMap od Protomaps pro obálku obce (`uzemi.mapa`), stáhne ho `petka mapa stahnout`
([NASAZENI.md](NASAZENI.md), krok 5) a leží na serveru portálu, návštěvníci se nikam jinam nepřipojují. Letecké snímky jsou
ortofoto ČÚZK.

## Ankety

Vlastní data portálu (`/api/v1/ankety`), jeden hlas na zařízení.
