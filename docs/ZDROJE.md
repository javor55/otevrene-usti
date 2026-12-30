# Jak přidat zdroj dat (bez programování)

Zdroj se přidá do konfigurace (`zdroje:`), vyzkouší a pak stahuje podle rozvrhu. Jeho záznamy
jsou hned v API (`/api/v1/zaznamy`, `/api/v1/zaznamy.geojson`), v MCP (`zaznamy_hledej`)
a v přehledu zdrojů (`/api/v1/zdroje`). Rozhodnutí: [ADR 0004](adr/0004-univerzalni-zdroje-a-zaznamy.md).

**Nejrychleji v prohlížeči:** `/admin/zdroj` (*Konfigurace → Přidat zdroj*). Vložíte adresu, portál pozná formát, navrhne nastavení
a ukáže, co by stáhl. Zbytek návodu je pro zdroje, u kterých návrh nestačí.

## 1. Popsat zdroj

```yaml
zdroje:
  - id: akce-mesta                 # krátké id: v API ?zdroj=akce-mesta
    nazev: Kalendář akcí města
    druh: akce                     # oznameni, smlouva, akce, uzavirka… (libovolné slovo)
    rozvrh: "30 5 * * *"           # kdy stahovat (cron)
    jednotky: [strekov]            # obvody, kterých se týká; vynechat = celé město
    stranka: https://example.org/akce
    licence: CC BY 4.0             # bez licence se záznamy nebudou exportovat jako otevřená data
    citace: Statutární město Ústí nad Labem
    stahovani:
      url: https://example.org/api/akce?limit=500
      format: json                 # json | geojson | csv | xml | rss | ofn-uredni-deska
      hlavicky: {Authorization: "Bearer ${AKCE_TOKEN}"}   # tajné hodnoty jen z prostředí
    mapovani:
      polozky: data.items[*]       # kde jsou položky v dokumentu
      klic: id                     # id položky ve zdroji (bez něj se spočítá z obsahu)
      titulek: name.cs
      text: description
      url: detail_url
      od: start
      do: end
      lat: location.lat
      lon: location.lon
      adresa: location.address
      atributy: {porada: organizer.name, cena: price}
    vynechat: ["^Vyřešili jsme"]   # položky, které se neuloží: regulární výraz hledaný v titulku
    neukladat: [kontakt_osoba]     # atributy, které se nikdy neuloží (osobní údaje)
```

## 2. Cesty v mapování podle formátu

| Formát | `polozky` (výchozí) | Cesta k poli |
|---|---|---|
| `json` | `a.b[*]` (celý dokument / seznam) | tečky a indexy: `nazev.cs`, `prilohy[0].url` |
| `geojson` | `features[*]` | `properties.nazev`; poloha bodu se vezme sama z `geometry` |
| `csv` | každý řádek | název sloupce v hlavičce; `stahovani.oddelovac`, `kodovani` (např. `;`, `cp1250`) |
| `xlsx` | každý řádek pod hlavičkou | název sloupce; `stahovani.list` (výchozí první list), `radek_hlavicky` (výchozí 1, když je nad tabulkou nadpis) |
| `xml` | `./*` | ElementTree cesta: `nazev`, `a/b`, `@atribut`, `odkaz/@href` |
| `rss` | `.//item` nebo `.//entry` (Atom) | `title`, `link`, `pubDate`, `guid`; u Atomu `link/@href`, `updated`, `id` |
| `html` | **povinně** CSS selektor položky: `table.deska tr[data-id]`, `ul.akce > li` | CSS selektor v položce: `h3 a` (text), `a@href` (atribut), `@data-id` (atribut položky), `.` (text položky); odkazy se doplní na úplné adresy |
| `ofn-uredni-deska` | `informace[*]` | **nic není potřeba**: profil zná OFN Úřední deska |

Text v OFN tvaru `{"cs": "…"}` se čte sám. Z textu v HTML (popisy v RSS) zůstane čistý text bez obrázků. Data se čtou z ISO 8601, RSS (RFC 822)
i českého zápisu `1. 2. 2026 10:00`.

### Příklad: úřední deska jako HTML tabulka

```yaml
  - id: deska-mesto
    nazev: Úřední deska města
    druh: oznameni
    rozvrh: "17 * * * *"
    stahovani: {url: "https://www.example.org/uredni-deska", format: html}
    mapovani:
      polozky: "table.deska tr[data-id]"   # jeden řádek = jedno oznámení
      klic: "@data-id"
      titulek: "td a"
      url: "td a@href"
      zverejneno: ".vyveseno"               # „3. 12. 2026“ se přečte samo
      do: ".sejmuti"
```

Selektor najdete v prohlížeči (pravým tlačítkem „Prozkoumat“). Když se stránka změní a selektor
položek nic nenajde, běh skončí chybou a nic se nesmaže; v `/admin/konfigurace` jde tlačítkem „Vyzkoušet“
hned ověřit opravu. Stránky, které obsah dokreslují JavaScriptem, tímhle formátem nepřečtete.

## 3. Vyzkoušet a stáhnout

```bash
petka config validate config/portal.yaml   # je konfigurace v pořádku? (i proměnné ${…}, které chybí)
petka zdroj seznam                         # nastavené zdroje
petka zdroj vyzkouset akce-mesta           # stáhne a ukáže prvních 5 záznamů, nic neuloží
petka zdroj stahnout akce-mesta            # stáhne a uloží (bez id: všechny zapnuté)
petka scheduler --plan                     # kdy poběží (zdroj s rozvrhem je úloha zdroj-<id>)
```

Podle `rozvrh` zdroj stahuje plánovač `petka scheduler` (v docker-compose služba `scheduler`), každý běh jako `petka beh zdroj-<id>`: zapíše se do přehledu
běhů, chyba jde do GlitchTipu a ntfy a hlídač ohlásí zdroj, který dlouho neproběhl. Zdroj bez
`rozvrh` se stahuje jen ručně. Jiný rozvrh nebo vypnutí bez úpravy zdroje: `ulohy:` ([provoz](PROVOZ.md)).

## 4. Co se děje při stahování

- Záznam se pozná podle `klic`; změna se uloží, nic se neduplikuje.
- Záznam, který ze zdroje zmizel, se označí jako sejmutý (`po_zmizeni: ponechat` ho nechá).
- Zdroj, který z konfigurace odeberete nebo vypnete (`zapnuto: false`), se přestane stahovat a jeho záznamy hned
  zmizí z webu, RSS, API i MCP, protože by už nebyly aktuální. Nemažou se: po zapnutí se vrátí a jako archiv jsou
  na `/api/v1/zaznamy?vse=true&zdroj=<id>`.
- Když zdroj vrátí méně než `min_podil` (výchozí 70 %) záznamů než minule, nic se neuloží
  a běh skončí chybou: zdroj nejspíš vrátil jen část. Po skutečném úbytku `--force`.
- Ptá se jen na změnu (`ETag`, `Last-Modified`), pokud to zdroj umí. Po změně nastavení zdroje
  (adresa, mapování, jednotky, `neukladat`…) stáhne příště všechno znovu a záznamy přepíše. Tehdy smí
  záznamů i ubýt pod `min_podil`, jen prázdný výsledek se neuloží. Jiný název nebo rozvrh nic neznamená
  a jiná hodnota proměnné `${…}` také ne (do otisku nastavení se tajné hodnoty nepočítají): pak `--force`.
- Čas bez pásma („22. 12. 2026 18:00“) je místní (`portal.casove_pasmo`), čas s pásmem platí, jak je.
  Portál ukazuje místní čas bez ohledu na pásmo serveru a databáze.
- Odkazy se doplní na úplné podle `stahovani.url`. Ukládají se jen `http` a `https`; záznam s jiným
  odkazem (`javascript:`…) zůstane, ale bez odkazu.
- Úřední deska (profil OFN): oznámení o doručení písemnosti po sejmutí ztratí jméno adresáta,
  přílohy i čísla spisu; pole `popis` se nečte vůbec.

## 5. Co tu (zatím) nejde

- PDF a stránky, kde položky nemají opakující se strukturu: přijde **AI extrakce** (plán, F6).
  Stránka se seznamem (tabulka, `<ul>`, karty) jde už teď formátem `html`.
- Nedokumentovaná API se zvláštní logikou: **plugin v Pythonu** (plán, F5).
- Mapa a kalendář nad záznamy (zatím jen seznam s odkazem na mapu u každého záznamu, kap. 6).

## 6. Vlastní stránka nad záznamy

Záznamy jednoho nebo více zdrojů dostanou vlastní stránku v menu, bez programování:

```yaml
sekce:
  akce:                          # slug: adresa stránky a id sekce
    typ: seznam
    nazev: Akce ve městě
    otazka: Co se ve městě chystá?
    popis: Kulturní a sportovní akce z <a href="https://…">kalendáře města</a>.   # nepovinné
    zdroje: [kalendar-akci]      # prázdné = všechny zdroje
    druhy: [akce]                # nepovinné: jen tyto druhy záznamů
    skupina: Město               # skupina v menu; existující (Radnice, Finance, Veřejný prostor) nebo nová
```

Stránka bude na `/<skupina>/<slug>` (tady `/mesto/akce`): nejnovější záznamy nahoře, hledání,
přepínač obvodů (záznam celého města je v každém obvodu), u záznamu odkaz na originál a na mapu,
dole odkazy na stejná data jako JSON a GeoJSON a na stránky zdrojů. Slug nesmí být stejný jako
sekce s kódem (`usneseni`, `uredni-deska`…); editor v `/admin` to zkontroluje.

## 7. Úřední deska pro lidi z libovolných desek

Sekce `uredni-deska` (vyhledávání, archiv sejmutých oznámení, druhy, polidštěné karty, RSS)
bere desky ze zdrojů. Desku popíšete jako zdroj (OFN, HTML stránka, RSS… cokoli z kap. 1) a
jeho id dáte do sekce:

```yaml
sekce:
  uredni-deska:
    zdroje: [deska-magistrat, deska-strekov]   # pořadí = pořadí v přehledu
    katalog: "https://data.gov.cz/…"            # nepovinné: záznam desky v NKOD

zdroje:
  - id: deska-strekov
    nazev: Úřední deska ÚMO Střekov
    druh: oznameni
    jednotky: [strekov]          # deska obvodu: týká se obvodu celá
    stranka: https://www.strekov.cz/cz/uredni-deska/
    stahovani: {url: "https://www.strekov.cz/cz/uredni-deska/", format: html}
    mapovani: {…}                # jako v kap. 2
```

- Takové zdroje stahuje úloha `deska` (`deska-update`, rozvrh v `ulohy.deska`), ne jejich
  vlastní `rozvrh`: oznámení jsou v tabulce desky, ne podruhé mezi záznamy.
- Formát `ofn-uredni-deska` dá nejvíc: číslo jednací, odbor, agendu a přílohy. Z ostatních
  formátů je název, odkaz a data; číslo jednací se vezme z názvu nebo textu („č.j.: …“).
- **Čeho se oznámení týká.** Web celého města ukazuje všechno. Web obvodu ukazuje celou desku
  obvodu (zdroj s `jednotky: [obvod]`) a z ostatních desek oznámení, která obvod jmenují
  celým názvem nebo zkratkou (jinak `uzemi.obvody[].parametry.deska_vzor`, regulární výraz nad
  textem bez diakritiky a malými písmeny) nebo jeho ulici.
- Druh oznámení (doprava, stavby, rozpočet, ztráty a nálezy…) se odvodí z názvu, i z obvyklých
  zkratek (`PÚ - DZ`, `MÚ - VP`, `JES`). Co nepozná, je v *Ostatní*. Po změně pravidel úloha `deska`
  přepočítá i uložená oznámení.

## 8. Usnesení: kde je orgány zveřejňují

Sekce `usneseni` stahuje dokumenty z odkazů na stránkách orgánů (`organy[].zapisy`):

```yaml
organy:
  - id: zm
    nazev: Zastupitelstvo města Ústí nad Labem
    jednotka: usti
    mandatu: 37
    druh: zastupitelstvo          # nebo rada; výchozí podle id (z…, r…)
    zapisy:
      stranky: [https://www.usti.cz/…/pozvanky-usneseni-zm.html, https://www.usti.cz/…-archiv.html]
      podstranky: null            # CSS selektor odkazů na podstránky (třeba roky), projdou se o úroveň níž
      odkazy: "#data a[href]"     # odkazy na dokumenty
      nazev: null                 # selektor názvu uvnitř odkazu; jinak text odkazu
      vzor: '^(?P<num>\d+)\.\s*ZM\s+Usnesení\b.*\((?P<d>\d{1,2})\.\s*(?P<m>\d{1,2})\.\s*(?P<y>\d{4})\)'
      cislo: '\d+/\d+Z/\d{2}'    # číslo usnesení na samostatném řádku (dokumenty bez hlasování)
```

- `vzor` vybere z odkazů dokumenty jednání (pozvánky ne) a přečte z názvu číslo a datum
  jednání: skupiny `num`, `d`, `m`, `y`, nepovinně `kind` (mimořádné, ustavující). Bez `vzor`
  se čtou názvy jako „Usnesení z 20. řádného jednání … ze dne 17.12.2025“.
- **Dokumenty bez hlasování.** Když orgán zveřejňuje jen výpis přijatých usnesení (Ústí),
  nastavte `cislo`: dokument se nerozebírá jazykovým modelem, ale rozdělí podle čísel usnesení
  (`parse.plain`). Každé usnesení dostane stav „přijato podle zveřejněného usnesení“, stránky
  neukazují hlasování, legendu ani docházku a napíšou proč. Bez klíče k modelu se pak
  zpracování obejde úplně (doplňky jako témata a místa se přeskočí).
  Řádek „usnesení č. 1/1Z/22“ se bere také, překlep v čísle („538/36R24“) jen když přesně vyplní mezeru v řadě. Přílohy za podpisy a odkazy na
  jiná usnesení se za usnesení nepovažují. Když čísla v dokumentu nejdou po sobě, úloha to napíše jako věc ke kontrole.
- **Členové a období.** `sekce.usneseni.clenove` je složka s `members.yaml` (členové,
  funkce, přezdívky v zápisech) a `sekce.usneseni.data` složka s předzpracovanými daty
  (seed). Obojí je nepovinné: bez `members.yaml` se volební období odvodí z termínů
  komunálních voleb a počet mandátů z orgánu zastupitelstva.

```yaml
sekce:
  usneseni:
    clenove: config/usneseni    # members.yaml, topics.yaml; nepovinné
    data: priklady/mesto/usneseni   # přiložená zkontrolovaná data; nepovinné
```

- **Víc orgánů: město i obvody.** Každá obec a každý obvod smí mít jedno zastupitelstvo a
  jednu radu (`jednotka` = id obce nebo obvodu); dvě zastupitelstva jedné jednotky konfigurace
  odmítne. Jednání mají v adrese id orgánu (`/radnice/usneseni/jednani/zmo-strekov-2026-09-16-21`).
  Čísla usnesení se mezi orgány opakují (město i obvod mají své 12/3R/26), proto usnesení
  orgánu **jiné jednotky, než o které web je**, nese id orgánu i v adrese
  (`/radnice/usneseni/zmo-strekov-141-21z-26`); usnesení vlastních orgánů webu mají adresu
  jen podle čísla jako dřív. Stránky jmenují cizí orgán celým názvem („Rada městského obvodu
  Ústí nad Labem-město“), filtr „Orgán“ a přehled jednání nabídnou každý orgán zvlášť, `zkratka`
  orgánu je jeho popisek v přehledu („ZMO Střekov“). Zrušení usnesení se dohledává jen v rámci
  téže obce nebo obvodu (čísla `…Z/…` a `…R/…` rozliší zastupitelstvo a radu).
- **Měsíc slovem.** Skupina `m` ve `vzor` smí zachytit i „září“, „listopadu“ (2. pád); rozhoduje
  začátek slova, takže projde i překlep „květnana“. Ustavující jednání smí být bez `num`
  (je vždy č. 1), jiný název bez čísla se přeskočí. Nečitelné datum dokument přeskočí s varováním.
- Docházku a hlasování (stránky zastupitelů) mají jen orgány, jejichž dokumenty hlasování
  obsahují; orgány bez hlasování (`cislo`) je nemají.

## 9. Místa z usnesení a úřední desky na mapě

Adresy, ulice a parcely z textů se hledají v RÚIAN (mapová služba ČÚZK `ags.cuzk.gov.cz`,
bez klíče). Pro nové město (třeba Teplice) se nic nepíše do kódu, stačí `uzemi`:

- `obec.ruian`: ulice, části obce a hranice obce se berou podle kódu obce;
- `mapa.adresy` (jinak `mapa.obec`): obálka, ve které se hledají adresy a katastrální území.
  Patří sem i katastry sousedních obcí, protože usnesení se týkají i pozemků za hranicí města.
  Při stejném názvu má přednost katastr vlastní obce;
- obvod webu (`obvody[].ruian_momc`) nebo celá obec: kde se hledá samotné „čp. 2303“;
- `ulice_aliasy`: jen to, co RÚIAN vědět nemůže, tedy jak dokumenty píšou ulice jinak:

```yaml
uzemi:
  ulice_aliasy:
    ČSA: Čs. armády
    Resslova: Josefa Ressla
```

Parcely bez katastru se hledají v katastru se jménem města (Teplice, Ústí nad Labem), když
existuje. Zkrácené názvy katastrů se poznají samy, pokud jsou jednoznačné: „k. ú. Hostovice“
(Hostovice u Ústí nad Labem), „k. ú. Trnovany“ (Teplice-Trnovany). Ověřeno 20. 12. 2026
na Ústí (194 katastrů v obálce) a Teplicích (74). U Pardubic dává přepracované hledání stejný
výsledek jako dřív (366 usnesení s místy).

## 10. Zastupitelé: kdo tam je a jak hlasuje

Kdo v orgánu sedí, jak podle jmen hlasuje a na kolika jednáních byl, zveřejňují města na svých stránkách. Adresy patří k orgánu do
`clenove`; povinná je jen `stranka`, zbytek se ukáže tam, kde ho město má. Bez `clenove` u kteréhokoli orgánu ukazuje stránka Zastupitelé
členy ze zápisů s hlasováním (kap. 8).

```yaml
organy:
  - id: zm
    nazev: Zastupitelstvo města Ústí nad Labem
    jednotka: usti
    mandatu: 37
    clenove:
      stranka: https://…/zastupitelstvo-mesta/
      skupina: "#data h3"            # nadpis: strana; u rady funkce
      jmeno: "#data strong"          # jména pod nadpisem
      nazvy: {ANO2011: ANO 2011}     # jak skupinu psát, když ji dokument píše jinak
      jmena: {Jana Stará: Jana Nová} # změna příjmení: starší jméno: nynější
      hlasovani:                     # PDF s hlasováním podle jmen, jedno za jednání
        stranky: ["https://…/zapisy-z-jednani-zm.html"]
        odkazy: '#data a[href*="/files/rm-zm/h"]'
        vzor: '^Hlasování\s+(?P<num>\d+)\.\s*ZM\s*\((?P<d>\d+)\.\s*(?P<m>\d+)\.\s*(?P<y>\d{4})\)'
      ucast: https://…/ucast-jednanich.html      # PDF s tabulkou účasti
      videa: {stranky: ["https://…"], odkazy: 'a[href*="youtu"]', vzor: '…'}
      vybory: {stranka: "https://…/vybory.html", odkazy: ".boxnav a"}   # každý výbor na své stránce v tabulce
```

- **Stažení:** úloha `zastupitele` denně v 5:35, hned přes **Spustit teď** v `/admin/ulohy`. Stahují se jen nová jednání a pro případné
  opravy znovu dvě poslední. Co se stáhnout nepodaří, zůstane v posledním dobrém stavu a úloha to nahlásí.
- **Tvary hlasování.** Portál umí dva: výpis hlasovacího systému po klubech („Novák Jan: Pro“) a „Jmenovitý záznam“ ve dvou sloupcích
  („Ing. Jan Novák (Klub)   Pro“), s čísly hlasování i bez nich. Jiný tvar úloha ohlásí a neuloží. Přidat ho znamená napsat jednu čtečku do `CTECKY` v
  `src/petka/zastupitele/cteni.py`; to je programování, ne konfigurace.
- **Kontrola.** Hlasování se ukáže, jen když počty jmen pro, proti a zdržel se sedí se součty v dokumentu. Jinak u jednání stojí, že chybí.
- **Stejní lidé** se poznají podle jména bez titulů a pořadí. Dva členové téhož jména by splynuli; změnu příjmení řekne `jmena`.
- **Volební období** se odvodí z termínů voleb. Po volbách patří složení ze stránky starému zastupitelstvu, dokud nevyjde první dokument
  nového, nejdéle dva měsíce.

## 11. Služby u vás a Akce

**Služby u vás** jsou část stránky každé ulice. Nejbližší místa (lékárna, pošta, kontejnery…) z OpenStreetMap se ukážou samy, bez
nastavení. Ostatní je v `sekce.okoli`:

```yaml
sekce:
  okoli:
    nejbliz:                     # vlastní výběr a pořadí; bez něj výchozí
      - {nazev: Lékárna, co: Lékárna}                       # `co` = pole `what` v /api/v1/mista
      - {nazev: Zastávka MHD, zdroj: zastavky-mhd, text: linky, pred_text: "linky "}   # zdroj s polohou
      - {nazev: Knihovna, co: Knihovna, jen: vědecká}       # `jen`: regulární výraz nad názvem
    skoly:                       # vrstvy ArcGIS: bod pro každou adresu a její škola
      - nazev: Základní škola
        vrstvy:
          - {stupen: 1. stupeň, url: "https://mapy…/MapServer/31", ulice: ulice, skola: NAZEV_12_13, adresa: OBVOD_ADRESA, web: WWW}
    odpad:
      url: https://…             # všechno o odpadech na webu města
      overeno: 28. 12. 2026      # kdy to někdo naposledy porovnal
      dvory: [{nazev: Sběrný dvůr, adresa: …, hodiny: po–pá 8–18, lat: 50.66, lon: 14.06}]
      dalsi: [{nazev: Odpadové taxi, text: …, url: "https://…"}]
```

`ulice` a `kod` vrstvy jsou pole s kódem ulice a adresy z RÚIAN, `cisla` pole s číslem domu („1466/80“). Úloha `okoli` je stahuje jednou
měsíčně. Kde město vrstvu s adresami nemá, školy se neukážou.

**Akce** (v Kalendáři, kap. 12, tři nejbližší na úvodu, odběr `/akce.ics`) se objeví, jakmile má konfigurace zapnutý zdroj s `druh: akce`.
Povinné je `titulek` a `od` (začátek), hodí se `do`, `text`, `url`, `adresa`, `lat`, `lon` a atributy `druh`, `typ` a `misto`. Podrobné druhy
sloučí `kategorie: {sport: [sportovní, hokej]}`.

**Dnešní datum a šablony.** V `parametry` zdroje je `{dnes}` dnešní datum, `{dnes:%d.%m.%Y}` v jiném tvaru (kalendáře jinak vracejí i minulé
roky). V `mapovani` smí být šablona z polí položky, např. `url: "https://mesto.cz/akce?id={id}"`.

Nový zdroj nečeká na svůj rozvrh: plánovač ho poprvé stáhne sám do několika minut po uložení konfigurace.

## 12. Kalendář

`/kalendar` skládá všechno, co má den. Samo se doplňují svátky, školní prázdniny, termíny z úřední desky a zakázek. Ze zdrojů bere tři druhy:

| `druh` | Co to je | Povinné |
|---|---|---|
| `akce` | kulturní a sportovní akce (kap. 11) | `titulek`, `od` |
| `jednani` | veřejná zasedání zastupitelstva | `od` |
| `svoz` | svoz odpadu | `od` |

```yaml
  - id: zasedani-zm
    nazev: Termíny zasedání Zastupitelstva města
    druh: jednani
    rozvrh: "41 5 * * 1"
    stranka: https://…/terminy-zasedani.html
    stahovani: {url: "https://…/terminy-zasedani.html", format: html}
    mapovani: {polozky: "li", od: "."}          # položky bez data se vynechají
    doplnit: {titulek: Zasedání Zastupitelstva města, text: "Veřejné, přijít může každý."}
    min_podil: 0                                 # seznam se s novým rokem zkrátí
```

- **`doplnit`** dá položkám, co samy neuvádějí: pevný `titulek`, `text`, `url`, `adresa` nebo atribut (`atributy.sluzba: voda`).
- **Výřez z textu.** Za ` =~ ` je regulární výraz, bere se jeho první skupina: `od: 'strong =~ Datum svozu:\s*(.+)'`. Jde použít i v šabloně:
  `titulek: 'Svoz: {strong =~ ^(.+?)\s*Datum}'`.
- **Odkaz na pořadatele.** První odkaz v popisu z HTML („více zde“) se uloží do atributu `odkaz`, stránka na něj vede jako na původní zdroj. Atribut
  `vstupenky` je odkaz na prodej.

```yaml
sekce:
  kalendar:
    okres: Teplice              # jen když město není sídlem okresu; Praha 1 až 5, Praha 6 až 10
    kazdorocne:                 # dny, které se opakují
      - {den: 30. 4., nazev: Zaplatit poplatek za odpad, text: "…", odkaz: "https://…", druh: stihnout}
```

Druhy pro `kazdorocne`: `akce`, `stihnout`, `zasedani`, `odpad`, `vypadky`, `zmeny`, `volno`. Jednotlivé dny se přidávají v administraci, **Kalendář**.

## 13. Výpadky a odstávky

`/verejny-prostor/vypadky` ukazuje, kde teď neteče voda nebo nejde proud a teplo a co se chystá. Stejné výpadky jsou na stránce ulice, v pruhu na úvodu
a v Kalendáři. **Oznámení o odstávkách z úřední desky** portál pozná sám, nic se nenastavuje. Weby firem jsou zdroje s `druh: vypadek`:

```yaml
  - id: voda-havarie
    nazev: Havárie na vodovodu
    druh: vypadek
    rozvrh: "*/15 * * * *"
    citace: Severočeské vodovody a kanalizace    # tak se zdroj jmenuje u výpadku
    stahovani: {url: "https://…/havarie/", format: html}
    mapovani:
      polozky: "a.component__item, #Pager"       # druhý selektor je na stránce vždy: prázdný seznam pak není chyba
      klic: '@href =~ (\d+)/?$'
      titulek: 'Havárie vody: {h3 =~ část obce (.+)}'
      url: "@href"
      od: '. =~ (\d+\.\d+\.\d\d\d\d \d+:\d+) - '
      do: '. =~ - (\d+\.\d+\.\d\d\d\d \d+:\d+)'
      atributy: {obec: 'h3 =~ obec ([^,]+)', cast: 'h3 =~ část obce (.+)'}
    jen: {obec: "^Ústí nad Labem$"}               # zdroj je za celý kraj
    podrobnosti:                                  # co je až na stránce hlášení
      adresa: '.component__text =~ Upřesnění místa:\s*(.+)'
    doplnit: {atributy.sluzba: voda, atributy.typ: havárie}
    min_podil: 0                                  # výpadků je jednou deset, jindy žádný
```

| Pole | Co znamená |
|---|---|
| `atributy.sluzba` | `voda`, `elektrina`, `teplo` nebo `plyn` |
| `atributy.typ` | `havárie` nebo `porucha`: konec je odhad a po něm portál píše „mělo být hotovo“, dokud hlášení nezmizí (nejvýš den); cokoli jiného končí podle plánu |
| `adresa` | seznam ulic, jak ho firma napsala; portál v něm najde ulice z RÚIAN |
| `atributy.cast`, `atributy.poznamka` | čtvrť do nadpisu, věta navíc (náhradní zásobování) |

Tři možnosti fungují u každého zdroje, nejen u výpadků:

- **`jen`** uloží jen položky, kde pole nebo atribut odpovídá regulárnímu výrazu. `vynechat` je opak.
- **`podrobnosti`** (`text`, `adresa`, `atributy`) dočte údaje ze stránky položky. Stránka se čte znovu, jen když se položka změnila, nejdéle po 6 hodinách,
  nejvýš 40 stránek najednou a jen na serveru zdroje.
- **`^ h1`** hledá v celé stránce místo v položce, třeba rok, který je jen v nadpisu. Uvnitř šablony `{…}` pište `\d\d\d\d`, ne `\d{4}`.

```yaml
sekce:
  vypadky:
    kontakty:                   # kam volat; povinná je jen sluzba
      - {sluzba: voda, nazev: "Voda, havárie", telefon: 840 111 111, text: "SčVK"}
      - {sluzba: plyn, text: "Údaje nemáme.", odkaz: "https://www.gasnet.cz/", odkaz_text: Web GasNet}
    nesledujeme: "Náhlé poruchy elektřiny a odstávky, které úřad nevyvěsil. Prázdný seznam proto neznamená, že všude všechno jde."
```

Stránka je v menu, jakmile je nastavená `sekce.vypadky` nebo aspoň jeden zdroj s `druh: vypadek`. Když zdroj neodpovídá déle než dva své rozvrhy, stránka
napíše „teď nevíme“ místo „žádný výpadek“.
