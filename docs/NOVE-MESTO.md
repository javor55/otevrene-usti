# Portál pro nové město

Návod, jak z tohoto repozitáře udělat portál pro další město (příklad: Teplice). Kód se
nemění, celé město popisuje jeden soubor `konfigurace/portal.yaml`. Hotová šablona je
[`config/priklady/teplice.yaml`](../config/priklady/teplice.yaml). Další vzory:
[`usti.yaml`](../config/priklady/usti.yaml) (město s obvody, deset zdrojů ověřených na živých
stránkách), [`mesto-bez-obvodu.yaml`](../config/priklady/mesto-bez-obvodu.yaml) (nejmenší možná
konfigurace) a [`pardubice-mo5.yaml`](../config/priklady/pardubice-mo5.yaml) (původní portál
jednoho obvodu). Popis všech polí: `petka config schema`. V `/admin/konfigurace` je formulář základního nastavení, editor celého souboru s kontrolou a **Přidat zdroj**: ze samotné adresy navrhne nastavení.

Postup: kroky 1–3 dají běžící portál s mapou ulic a dopravou, další kroky přidávají data města.
Po každém kroku spusťte `petka config validate konfigurace/portal.yaml`.

## 1. Území z RÚIAN

```sh
petka mesto Teplice > /tmp/uzemi.yaml        # nebo kód obce: petka mesto 567442
```

Příkaz se zeptá RÚIAN (mapová služba ČÚZK, bez klíče) a vypíše blok `uzemi`. Obsahuje kód obce,
obálky mapy (`obec`, `uvod`, `max`) a městské obvody s jejich kódy. Když se jménem obce jmenuje
víc obcí, vypíše jejich kódy a okresy. Doplňte ručně, co RÚIAN nezná:

- `obec.v` (6. pád s předložkou: „v Teplicích“), `obec.genitiv` (2. pád: „Teplic“), `obec.ico`;
- u obvodů `zkratka` (jak je jmenují texty, např. „ÚMO Neštěmice“), `kratky`, `v`, `genitiv`;
- `uvod`, pokud má mapa po otevření ukázat jiné místo než střed obce.

**Obvody a weby.** Bez `weby` je portál o celé obci a obvody slouží jen jako filtr. Když má web
být o jednom obvodu (jako původní Otevřená Pětka o Pardubicích V), uveďte
`weby: [{jednotka: <id obvodu>, domeny: [...]}]`.

## 2. Portál

Blok `portal` (vzor v šabloně): `nazev`, `zkratka`, `url`, `kontakt`, `spravce`, `zdroj_dat`,
barva značky (`znacka.barva`) a `priklad_ulice` (ulice, která ve městě opravdu je, pro nápovědu
hledání). Logo `auto` vygeneruje monogram ze zkratky. Má-li město grafický manuál, zapište barvy, písmo a tvar do `znacka`
(všechna pole mají vzor v `usti.yaml`); logo nahraje správce v administraci na stránce **Vzhled**.

## 3. Sekce

Všechny sekce fungují v kterémkoli městě. Co nechcete, vypnete (`sekce: {uzavirky: {zapnuto: false}}`):

| Sekce | Odkud bere data | Co potřebuje v konfiguraci |
|---|---|---|
| Rozpočet | Monitor státní pokladny | IČO obce (`uzemi.obec.ico`); od kterého roku: `rozpocet: {od: 2018}` |
| Ulice | RÚIAN | nic (`uzemi`) |
| Doprava (uzavírky) | NDIC, celá ČR | `NDIC_URL`, `NDIC_USER`, `NDIC_PASSWORD` v `.env` (předplatné ŘSD); bez nich se úloha přeskočí |
| Místa | OpenStreetMap | nic (`uzemi.obec.nazev`, `mapa.max`) |
| Úřední deska pro lidi | zdroje desek | `sekce.uredni-deska.zdroje` (krok 6); karty pro lidi jen s `ANTHROPIC_API_KEY`, bez něj se úloha `deska-karty` přeskočí |
| Usnesení | dokumenty orgánů | `organy` se `zapisy` (krok 4) |
| Zastupitelé | stránky a PDF orgánů | `organy[].clenove` ([ZDROJE.md, kap. 10](ZDROJE.md#10-zastupitelé-kdo-tam-je-a-jak-hlasuje)); bez něj stránka ukáže, co je v zápisech s hlasováním |
| Služby u vás | OpenStreetMap; školy a odpad data města | nic; školy a odpad `sekce.okoli` ([ZDROJE.md, kap. 11](ZDROJE.md#11-služby-u-vás-a-akce)) |
| Výpadky | web vodáren, tepláren (havárie, odstávky); elektřinu vyvěšuje úřad na desku | zdroje s `druh: vypadek` a `sekce.vypadky` s telefony ([ZDROJE.md, kap. 13](ZDROJE.md#13-výpadky-a-odstávky)) |
| Kalendář | kalendář města, stránky s termíny zasedání a svozů; svátky a prázdniny portál má | zdroje s `druh: akce`, `jednani`, `svoz` ([ZDROJE.md, kap. 12](ZDROJE.md#12-kalendář)); mimo okresní město `sekce.kalendar.okres` |
| Vlastní sekce, aktuality, zakázky… | zdroje | `zdroje` (krok 7) |

## 4. Orgány a usnesení

```yaml
organy:
  - id: zm
    nazev: Zastupitelstvo města Teplice
    jednotka: teplice
    mandatu: 33                      # počet členů: z něj se počítá kvorum
    zapisy:
      stranky: ["https://…/usneseni-zastupitelstva"]
      odkazy: "a[href$='.pdf']"      # CSS selektor odkazů na dokumenty
      vzor: '…(?P<num>\d+)…(?P<d>\d{1,2})\.\s*(?P<m>\d{1,2})\.\s*(?P<y>\d{4})'
      cislo: '\d+/\d+Z/\d{2}'        # jen když dokumenty neuvádějí hlasování
```

Podrobně v [ZDROJE.md, kap. 8](ZDROJE.md#8-usnesení-kde-je-orgány-zveřejňují):
- `vzor` vybere z odkazů dokumenty usnesení a přečte z názvu číslo a datum jednání;
- `cislo` se nastavuje, když město zveřejňuje jen výpis přijatých usnesení bez hlasování. Výpis
  se pak jen rozdělí podle čísel, bez jazykového modelu;
- zápisy s hlasováním čte jazykový model (`ANTHROPIC_API_KEY` v `.env`).

Vyzkoušení: `petka fetch` stáhne dokumenty, `petka status` ukáže, co je zpracované.
Seznam členů (`sekce.usneseni.clenove`) je nepovinný. Bez něj se volební období odvodí
z termínů voleb.

## 5. Mapový podklad

Mapy potřebují výřez podkladu Protomaps (soubor `.pmtiles`) pro obálku `mapa.max`. Vyřízne ho příkaz:

```sh
docker compose run --rm web petka mapa stahnout
```

Uloží ho do datového svazku jako `map/<jméno z uzemi.mapa.pmtiles>`, web ho použije hned. Ruční postup bez
přístupu na build.protomaps.com je v [NASAZENI.md](NASAZENI.md), krok 5. Dokud podklad chybí, mapy ukazují
body bez podkladu a píšou to.

Hledání míst z usnesení a desky na mapě (adresy, ulice, parcely) se nastavovat nemusí. Bere se
z RÚIAN podle kódu obce. Lidové názvy ulic patří do `uzemi.ulice_aliasy`
([ZDROJE.md, kap. 9](ZDROJE.md#9-místa-z-usnesení-a-úřední-desky-na-mapě)).

## 6. Úřední deska

Každá deska je zdroj s `druh: oznameni`, sekce ji pak vyjmenuje:

```yaml
sekce:
  uredni-deska: {zdroje: [deska-mesto]}
zdroje:
  - id: deska-mesto
    nazev: Úřední deska města Teplice
    druh: oznameni
    jednotky: [teplice]
    stahovani: {url: "https://…", format: ofn-uredni-deska}
```

Když město zveřejňuje desku v otevřených datech (OFN Úřední deska, bývá v Národním katalogu
otevřených dat), stačí `format: ofn-uredni-deska`. Jinak `format: html` a mapování selektory,
jako `x-deska` v `usti.yaml` ([ZDROJE.md, kap. 7](ZDROJE.md#7-úřední-deska-pro-lidi-z-libovolných-desek)).
Desky stahuje úloha `deska`, rozvrh se mění v `ulohy`.

## 7. Další zdroje

Aktuality (RSS), zakázky, hřiště, cokoli v JSON, CSV, XLSX, XML, RSS nebo HTML: [ZDROJE.md](ZDROJE.md).
Každý zdroj nejdřív vyzkoušejte, nic se přitom neuloží:

```sh
petka zdroj vyzkouset zpravy-mesto
petka zdroj stahnout zpravy-mesto
```

## 8. Spuštění

```sh
cp config/priklady/teplice.yaml konfigurace/portal.yaml    # nebo váš soubor
petka config validate konfigurace/portal.yaml
docker compose up -d --build
docker compose exec scheduler petka scheduler --plan       # které úlohy poběží a kdy
```

Podrobnosti o provozu, zálohách a plánovači: [PROVOZ.md](PROVOZ.md).

## Kontrola před zveřejněním

- [ ] `petka config validate` bez chyb a bez upozornění.
- [ ] Úvodní stránka: hledání ulice najde `priklad_ulice`.
- [ ] Každý zdroj prošel `petka zdroj vyzkouset`.
- [ ] Usnesení: `petka status` ukazuje zpracovaná jednání a stránka jednání sedí s dokumentem města.
- [ ] Mapy mají podklad (krok 5).
- [ ] Patička: kontakt, správce osobních údajů, zdroj dat.
