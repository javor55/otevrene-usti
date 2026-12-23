# Prompt: hloubková analýza datových zdrojů Ústí nad Labem

> **Archiv.** Jednorázové zadání výzkumu; výsledek je v [ZDROJE-USTI.md](../ZDROJE-USTI.md). Pro jiné město ho jde použít po přepsání názvů a kódů.

Zkopírujte celý text pod čarou do nástroje s hlubokým webovým výzkumem (Claude Research
nebo podobný). Výsledek pošlete zpět; zdroje z něj se přepíšou do `config/priklady/usti.yaml`.

---

Jsi analytik otevřených dat veřejné správy. Udělej **hloubkovou a ověřenou inventuru všech
veřejně dostupných datových zdrojů** pro statutární město **Ústí nad Labem** (IČO 00081531,
kód obce RÚIAN 554804) a jeho čtyři městské obvody:

| Obvod | Kód MOMC (RÚIAN) | Web (ověř) |
|---|---|---|
| Ústí nad Labem-město | 567892 | mesto-ul.cz |
| Ústí nad Labem-Neštěmice | 502081 | nestemice.eu |
| Ústí nad Labem-Severní Terasa | 501298 | severni-terasa.cz |
| Ústí nad Labem-Střekov | 502316 | strekov.cz |

Výsledek poslouží k nastavení nezávislého portálu, který občanům srozumitelně ukazuje, co
město a obvody zveřejňují. Portál umí stahovat zdroje ve formátech **JSON, GeoJSON, CSV, XLSX,
XML, RSS, HTML (výběr CSS selektory) a OFN úřední deska (JSON-LD)**. U PDF potřebujeme vědět,
kde a jak se dají najít odkazy na soubory a jak vypadá jejich obsah.

## Pravidla

1. **Ověřuj, nehádej.** Každý zdroj otevři. U API a souborů zjisti skutečnou adresu ke stažení
   (ne jen stránku s odkazem) a podívej se na skutečný obsah. Ke každému zdroji uveď stav:
   `ověřeno` (otevřel jsi data a viděl záznamy), `odkaz nalezen` (adresa existuje, obsah jsi
   neviděl) nebo `nenalezeno`.
2. **Uváděj přesné adresy URL**, žádné zkrácené. U parametrů v adrese (id, rok, strana)
   popiš, co znamenají a jak se mění.
3. **Strojově čitelný zdroj má přednost** před HTML a HTML před PDF. Když existuje víc cest ke
   stejným datům (třeba web, NKOD a API), uveď všechny a doporuč jednu.
4. U každého zdroje zjisti **licenci nebo podmínky užití** (pokud nejsou uvedené, napiš to)
   a jestli obsahuje **osobní údaje** (jména občanů, adresy, telefony).
5. Datum ověření uveď u každého zdroje. Nic nevynechávej jen proto, že to vypadá nedůležitě.
   Co jsi nenašel, napiš výslovně.

## Kde hledat (minimálně)

- weby města (usti.cz, úřední portál, mapový portál) a všech čtyř obvodů;
- **Národní katalog otevřených dat** (data.gov.cz, včetně SPARQL nebo API katalogu): datové sady
  vydavatelů města, obvodů a jejich příspěvkových a obchodních organizací;
- katalog otevřených dat města nebo Ústeckého kraje, pokud existuje (třeba ArcGIS Hub,
  CKAN, geoportál);
- **ArcGIS / mapové služby** (REST endpointy `…/arcgis/rest/services`, WMS, WFS) za mapovým
  portálem města: vypiš všechny vrstvy a jejich obsah;
- Registr smluv, Monitor státní pokladny, Hlídač státu, NEN nebo jiný profil zadavatele
  (Tender arena, E-ZAK…), Portál veřejné správy, ISVS;
- organizace města: dopravní podnik (DPmÚL), technické služby (odpady, čištění, údržba),
  městská policie, sportoviště, kultura, knihovna, ZOO, správa parkování, nemocnice;
- systémy pro hlášení závad a podnětů, participativní rozpočet, ankety;
- open data Ústeckého kraje a celostátní zdroje filtrovatelné na Ústí (ovzduší ČHMÚ, NDIC
  doprava, IREDO, jízdní řády GTFS, nabíječky, kvalita vody…).

## Oblasti, které musí analýza pokrýt

Ke každé oblasti uveď zdroje pro město i pro každý obvod zvlášť:

1. **Úřední desky** (město + 4 obvody): je k dispozici export OFN „úřední deska“ (JSON-LD)?
   Přesná `downloadURL` z NKOD. Pokud ne, popiš HTML: adresu seznamu, stránkování, CSS
   strukturu položky (název, datum vyvěšení, datum sejmutí, kategorie, odkaz na detail
   a přílohy).
2. **Usnesení, zápisy a pozvánky** zastupitelstva a rady města a orgánů obvodů:
   - stránky se seznamy a jak se v nich listuje (roky, stránkování);
   - vzor adres PDF (např. `rmzm.mag-ul.cz/sflf/get.php?id=…`): je id stálé?
   - **formát PDF**: textový, nebo sken? Je v něm číslo usnesení, název bodu, výsledek
     hlasování a **jmenovité hlasování** (kdo jak hlasoval)? Přilož 2–3 krátké doslovné ukázky
     textu z různých let (číslování usnesení, záhlaví, hlasování);
   - od kterého roku jsou dokumenty dostupné;
   - videozáznamy nebo přenosy jednání a jejich přepisy;
   - seznam členů orgánů (zastupitelé, radní, kluby) s počtem mandátů, ideálně strojově.
3. **Rozpočet a hospodaření**: Monitor státní pokladny (API nebo soubory), rozpočet a
   závěrečný účet města i obvodů (XLSX, PDF), rozpočtová opatření, dotace a granty
   (komu, kolik).
4. **Smlouvy a zakázky**: Registr smluv (město, obvody, organizace), profil zadavatele,
   objednávky, faktury.
5. **Doprava**: uzavírky a omezení (NDIC i místní zdroje), stavby a investiční akce,
   parkování (zóny, ceník, obsazenost, API), MHD (GTFS, polohy vozů v reálném čase),
   blokové čištění ulic, zimní údržba.
6. **Životní prostředí a služby**: svoz odpadu (harmonogramy, sběrné dvory, kontejnery na
   objemný odpad, stanoviště tříděného odpadu), ovzduší, zeleň, kácení.
7. **Investice a stavby**: plán investic, probíhající akce, územní plán a jeho změny, stavební
   řízení, projekty EU.
8. **Akce, kultura, sport**: kalendáře akcí města, obvodů a organizací (RSS, iCal, API).
9. **Zprávy a komunikace**: aktuality města a obvodů (RSS?), zpravodaje a noviny (PDF),
   tiskové zprávy, sociální sítě se strojovým přístupem.
10. **Participace**: hlášení závad a podnětů (aplikace, API, veřejná mapa), participativní
    rozpočet, ankety.
11. **Prostorová data**: hranice obvodů, katastr, místa (úřady, školy, hřiště, toalety,
    defibrilátory…) z mapového portálu města, jejich vrstvy a formáty.
12. **Cokoli dalšího**, co město nebo jeho organizace zveřejňují (školy a školky, sociální
    služby, byty, prodej a pronájem majetku, volná místa, statistiky).

## Formát výsledku

### A. Souhrn

Tabulka všech zdrojů s těmito sloupci: oblast, jednotka (město nebo obvod), název, typ
(API, soubor, RSS, HTML, PDF), formát, adresa ke stažení, stav ověření, aktualizace (jak
často), licence, osobní údaje (ano/ne), doporučení (použít / záložní / nepoužitelné).

### B. Detail každého použitelného zdroje

Pro každý zdroj s formátem, který portál umí stáhnout, napiš návrh konfigurace v YAML přesně
v tomto tvaru (cesty v `mapovani` musí odpovídat skutečné struktuře dat, kterou jsi viděl):

```yaml
- id: deska-strekov                 # krátké, malá písmena a pomlčky
  nazev: Úřední deska ÚMO Střekov
  druh: oznameni                    # oznameni, usneseni, smlouva, zakazka, akce, zprava, uzavirka, investice, dotace…
  rozvrh: "17 * * * *"              # cron; jak často se zdroj mění
  jednotky: [strekov]               # mesto, nestemice, terasa, strekov; prázdné = celé město
  stranka: https://…                # stránka pro lidi
  licence: CC BY 4.0                # nebo „neuvedena“
  stahovani:
    url: https://…                  # přímá adresa dat
    format: ofn-uredni-deska        # json | geojson | csv | xlsx | xml | rss | html | ofn-uredni-deska
    # csv: oddelovac, kodovani; xlsx: list, radek_hlavicky; parametry, hlavicky podle potřeby
  mapovani:                         # u ofn-uredni-deska a rss není potřeba
    polozky: "data.items[*]"        # JSON cesta | XML cesta (.//item) | CSS selektor (table tr)
    klic: id
    titulek: nazev.cs
    text: popis
    url: url                        # HTML: "a@href"
    zverejneno: datum_vyveseni
    od: platnost_od
    do: platnost_do
    lat: …                          # jen pokud zdroj má souřadnice
    lon: …
    adresa: …                       # místo slovy, pokud je
    atributy: {castka: castka, dodavatel: dodavatel.nazev}
```

Pod YAML přilož **ukázku 1–2 skutečných záznamů** ze zdroje (zkrácenou).

### C. PDF a dokumenty bez struktury

Pro usnesení, zápisy, zpravodaje, rozpočty v PDF uveď:
- jak najít seznam dokumentů (adresa, struktura stránky, CSS selektor odkazů, stránkování);
- vzor adres souborů;
- jestli je PDF textové, nebo sken, a jak je uspořádané (doslovné ukázky);
- co z něj lze vytěžit (čísla usnesení, data, hlasování, částky).

### D. Mezery a doporučení

- Co se nepodařilo najít nebo je dostupné jen jako sken nebo obrázek.
- Kde by pomohla žádost podle zákona 106/1999 Sb. nebo dotaz na město, a co konkrétně žádat
  (třeba zveřejnění desky ve formátu OFN).
- Seřazený seznam: co nasadit hned (strojově čitelné a ověřené), co potom a co vynechat.

Piš česky, věcně, bez domněnek vydávaných za fakta.
