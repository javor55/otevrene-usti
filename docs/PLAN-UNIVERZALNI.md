# Plán: univerzální a konfigurovatelný portál

Cíl: jeden kód, který jde nasadit pro libovolné město (s obvody i bez nich, později kraj)
**jen konfigurací**, do kterého jde **přidat libovolný zdroj dat** (API, soubor, web, PDF)
bez programování, a konfiguraci jde upravovat ve webovém editoru (jako Frigate).

- **Žádné město není v kódu.** Ústí nad Labem je první instance; Pardubice MO V jsou jen jeden
  z příkladů konfigurace (a regresní test, že přestavba nic nerozbila).
- Co je specifické pro jedno město (nedokumentované API parkování, xlsx harmonogramu…), je
  **plugin** vedle jádra, ne součást jádra.

Stav analýzy: 19. 12. 2026, commit upstreamu `42a34ce`. Rozhodnutí: ADR 0003 (konfigurace
území), ADR 0004 (univerzální zdroje).

---

## 1. Co je dnes napevno (analýza)

Kód má asi 19 tisíc řádků Pythonu, 13 sekcí a 26 migrací. Sekce jsou oddělené (`section.py`,
registr v `sections.py`), ale každá je napsaná pro jeden konkrétní zdroj Pardubic:

| Oblast | Kde | Rozsah |
|---|---|---|
| Území a obvody | `obvody.py` (8 obvodů Pardubic, jen MO V) | **hotovo v F1**: z konfigurace |
| `"mo5"` natvrdo | `jobs.py`, `uredni_deska/*`, `cisteni/*` | 18 výskytů v 9 souborech |
| Adresy zdrojů | konstanty v `*/source.py` (pardubice.eu, smp-pce.cz, dejtip, chytrejsiparking, GORDIC) | ~20 konstant |
| Geografie | `BBOX` v `usneseni/geo.py`, `cisteni/ruian.py`; Overpass `name=Pardubice`; `pardubice.pmtiles` | 4 místa + mapa |
| Orgány a hlasování | `SEATS` v `usneseni/build.py` | **hotovo v F1**: z `organy` |
| Texty a značka | „Pardubic…“, „Pětka“ v 68 Python souborech (288×) a 38 šablonách (121×) | mechanické |
| LLM prompty | `uredni_deska/digest.py`, `score.py`, `photo.py`, `usneseni/parse.py`, `enrich.py` | **hotovo**: portál, obvod, obec a orgány z konfigurace (`usneseni/organy.py`, `Obvod.koho`); geokódování z RÚIAN podle kódu obce (`usneseni/geo.py`, ZDROJE.md kap. 9); zbývají texty sekce Rozpočet |
| Navigace | `nav.py` natvrdo | 1 soubor |
| Datový model | každá sekce vlastní tabulky; usnesení bez sloupce území | viz kap. 3 |
| Hledání | jen usnesení (fulltext + embeddingy), ostatní sekce zvlášť nebo vůbec | viz kap. 4 |
| Provoz | CronJoby pro k3s natvrdo | viz kap. 6 |

---

## 2. Konfigurace (hotovo v F1)

Jedno nasazení = jedno území popsané jedním YAML souborem (`petka.config`, ADR 0003):
`portal` (název, značka, texty), `uzemi` (obec, volitelně obvody, weby a domény), `organy`
(mandáty → kvorum), `sekce`, a nově `zdroje`, `hledani`, `novinky`, `ai`. Tajné hodnoty
jen jako `${PROMENNA}`. Vzory v `config/priklady/`, schéma `config/schema.json`.

---

## 3. Univerzální zdroje dat (jádro přestavby)

### 3.1 Společný model: zdroj → záznam

Každý zdroj, ať je to API, CSV nebo PDF, vyrábí **záznamy** v jedné společné tabulce.
Záznam je cokoli, co se stalo nebo platí na nějakém místě a v nějakém čase:

| Pole | Význam |
|---|---|
| `zdroj`, `klic` | id zdroje z konfigurace a id záznamu ve zdroji (upsert, nic se neduplikuje) |
| `druh` | např. oznameni, usneseni, smlouva, uzavirka, podnet, akce, misto |
| `titulek`, `text`, `url` | co to je, plný text, odkaz na originál (vždy) |
| `od`, `do`, `zverejneno` | platnost / termín a kdy se objevilo |
| `misto` | geometrie (bod, linie, plocha) z dat zdroje nebo geokódováním adresy (RÚIAN) |
| `jednotky` | obvody, do kterých patří (dopočítá se z místa, nebo je dané zdrojem) |
| `atributy` | jsonb: všechno ostatní, co zdroj má (částka, dodavatel, stav…) |
| `odvozeno` | jsonb: co doplnila AI (shrnutí, kategorie, místa) – vždy označené |
| `stav` | aktivní / sejmuté / zrušené; nic se nemaže, jen označí |

Na záznamy se automaticky napojí **všechno ostatní**: hledání (kap. 4), novinky a Můj přehled
(kap. 5), mapa, REST API (`/api/v1/zaznamy?zdroj=…&druh=…&obvod=…`), MCP nástroj, otevřená
data (CSV/JSON/GeoJSON s `datapackage.json`). Nový zdroj = nová data všude, bez kódu.

Specializované sekce s vlastní logikou (usnesení s hlasováním, rozpočet, parkování s
obsazeností) si vlastní tabulky ponechají, ale **navíc** zapisují své položky jako záznamy,
aby byly v hledání a novinkách.

### 3.2 Tři úrovně zdrojů

**A. Deklarativní konektor (bez kódu, jen konfigurace)** – pokrývá většinu zdrojů:

```yaml
zdroje:
  - id: deska-strekov
    nazev: Úřední deska ÚMO Střekov
    druh: oznameni
    rozvrh: "7 * * * *"
    stahovani:
      url: https://example.org/uredni-deska.json
      format: ofn-uredni-deska        # json | csv | xml | rss | xlsx | html | ofn-*
      hlavicky: {Authorization: "Bearer ${STREKOV_TOKEN}"}   # tajné jen z prostředí
      strankovani: {parametr: page, max: 20}                 # volitelně
    mapovani:                          # u formátů ofn-* není potřeba, zná ho formát
      polozky: "$.informace[*]"        # JSONPath / XPath / CSS selektor podle formátu
      klic: "$.iri"
      titulek: "$.název.cs"
      url: "$.url"
      zverejneno: "$.vyvěšení.datum"
      do: "$.relevantní_do.datum"
    jednotky: [strekov]                # pevně, nebo `z_mista: true`
    geokodovani: {pole: titulek}       # najít ulice/adresy v textu (RÚIAN)
```

Podporované formáty: JSON (JSONPath), CSV, XML (XPath), RSS/Atom, XLSX, HTML (CSS selektory),
GeoJSON a hotové profily otevřených formálních norem (OFN Úřední deska, Smlouvy, Události…).
Konektor řeší podmíněné stahování (ETag), limity a ochranu proti „poloprázdné odpovědi“
(jako dnes Místa: méně než 70 % minula → neuložit a nahlásit).

**B. AI extrakce (bez kódu, schéma v konfiguraci)** – pro zdroje, které nejsou strukturované
(PDF, odstavce na webu, skeny):

```yaml
  - id: zapisy-komise-dopravy
    druh: usneseni
    stahovani: {url: https://…/komise.html, format: odkazy, vzor: "zapis.*\\.pdf"}
    ai_extrakce:
      model: levny                     # profil z části `ai`
      pokyn: Z každého zápisu vypiš přijatá usnesení komise.
      pole:
        titulek: {typ: text, popis: Krátký název usnesení}
        text:    {typ: text, popis: Doslovné znění, nepřepisuj}
        datum:   {typ: datum}
        mista:   {typ: seznam, popis: Ulice a adresy, kterých se týká}
      kontrola: semafor                # druhé volání porovná výsledek se zdrojem (jako karty desky)
```

Výsledek je vždy `odvozeno` a s odkazem na originál; doslovné texty se vyřezávají ze zdroje,
AI je nepřepisuje (princip z dnešních usnesení).

**C. Python plugin (kód, když nic z toho nestačí)** – nedokumentovaná API, složitá logika:

- Balíček s entry pointem `petka.zdroje` (nebo složka `pluginy/`), třída s Pydantic modelem
  parametrů a metodou `fetch()`, která vrací záznamy. V konfiguraci `typ: plugin:jmeno`.
- **Všechno pardubické se přesune do pluginu `petka-pardubice`**: Dej Tip, ChytřejšíParking,
  harmonogramy Služeb města Pardubic, GORDIC. Jádro pak neobsahuje nic městského.

### 3.3 Obecné sekce z konfigurace

Stránku nad záznamy jde vytvořit bez kódu:

```yaml
sekce:
  akce-mesta:
    typ: seznam            # seznam | mapa | kalendar | tabulka
    nazev: Akce ve městě
    otazka: Co se ve městě chystá?
    zdroje: [kalendar-akci, kultura-usti]
    filtry: [obvod, mesic]
    menu: {skupina: Město}
```

Specializované sekce (usnesení, rozpočet, parkování…) zůstávají jako kód a zapínají se
`typ: usneseni` atd.

### 3.4 Administrace zdrojů

Webový editor konfigurace (kap. 7) dostane u každého zdroje tlačítko **„Vyzkoušet“**:
stáhne zdroj a ukáže prvních 20 záznamů tak, jak by se uložily (a chyby mapování), **dřív
než se uloží**. Bez toho by „libovolný zdroj“ byl jen pokus-omyl. K tomu přehled zdrojů:
kdy naposledy běžel, kolik záznamů, chyby, tlačítko „spustit teď“.

---

## 4. Hledání přes celý web

- Jeden index nad všemi záznamy (a usneseními): fulltext bez diakritiky s prefixy (jako dnes)
  + embeddingy (bge-m3 nebo jiný model z konfigurace), spojené metodou RRF.
- Jedno pole na webu: výsledky seskupené podle druhu, filtry obvod / druh / zdroj / období.
- API `/api/v1/hledat` a MCP nástroj `hledej` nad vším.
- Embeddingy volitelné: bez nich hledání funguje jen podle slov (menší nasazení nepotřebují
  vlastní server s modelem).

```yaml
hledani:
  embeddingy: {zapnuto: true, url: "${EMBED_URL}", model: bge-m3}
```

## 5. Novinky

- **Co je nového**: stránka a RSS se vším novým ve městě (nebo v obvodu), z libovolných zdrojů.
- **Můj přehled** (dnes jen podle ulic): sledování ulic, obvodů, druhů a zdrojů; RSS a
  upozornění v prohlížeči (Web Push už existuje).
- **E-mailový souhrn** (volitelně): denně / týdně, odběr s potvrzením, odhlášení jedním klikem.
- **Týdenní shrnutí od AI** „Tento týden v Ústí“: z nových záznamů vybere důležité a napíše
  krátký článek s odkazy na zdroje; stejná kontrola semaforem jako karty úřední desky,
  nejisté čeká na člověka.

```yaml
novinky:
  souhrn_tydne: {zapnuto: true, den: patek, model: kvalitni, schvaluje: clovek}
  email: {zapnuto: false, smtp: "${SMTP_URL}"}
```

## 6. AI jako nastavitelná služba

```yaml
ai:
  backend: api                   # api | claude-cli | vypnuto
  klic: "${ANTHROPIC_API_KEY}"
  modely:                        # profily, na které se odkazují zdroje a úlohy
    kvalitni: claude-opus-5-5
    levny: claude-haiku-5-5
  rozpocet_mesicne_usd: 50       # strop; po jeho dosažení se AI úlohy odloží
  ulohy:
    karty_desky: {model: kvalitni, automaticky_zverejnit: spolehlive}
    shrnuti_usneseni: {model: levny}
```

Portál musí fungovat i s `backend: vypnuto` (bez karet a shrnutí, data a hledání jedou dál).

---

## 7. Administrace: editor konfigurace (jako Frigate)

- `/admin/config`: editor YAML (Monaco nebo CodeMirror 6 ze vlastního serveru) s napovídáním a
  kontrolou podle `config/schema.json` už při psaní.
- Uložit (validace, zápis) / Uložit a použít (znovunačtení za běhu) / Zahodit. Neplatná
  konfigurace se neuloží, chyby s místem v souboru.
- Historie verzí v DB, návrat k předchozí.
- „Vyzkoušet zdroj“, přehled zdrojů a úloh, ruční spuštění (kap. 3.4).
- Fronta ke schválení: karty desky a týdenní shrnutí, které AI nepustila sama.
- Přihlášení tokenem z `ADMIN_TOKEN`, cookie jen pro `/admin`.

## 8. Provoz

- `docker-compose.yml`: web, Postgres s pgvectorem, volitelně server embeddingů.
- `petka scheduler`: spouští zdroje a úlohy podle `rozvrh` z konfigurace; CronJoby pro k3s se
  z konfigurace generují (`petka deploy k8s`).
- Výřez mapy pro nové město: obálka z `petka mesto` (RÚIAN), výřez nástrojem `pmtiles extract` (NOVE-MESTO.md, krok 5).

---

## 9. Fáze

| # | Fáze | Obsah | Odhad | Stav |
|---|---|---|---|---|
| F0 | Průzkum zdrojů Ústí | `docs/ZDROJE-USTI.md` | 1–2 dny | první kolo hotové |
| F1 | Jádro konfigurace | `petka.config`, území, obvody, orgány, schéma, vzory, ADR 0003 | 3–4 dny | **hotovo** |
| F2 | Značka, texty, mapa | šablony, meta, patička, ikony, bbox z RÚIAN, výřez pmtiles | 2–3 dny | **hotovo** kromě výřezu mapy Ústí (pardubická ilustrace z úvodu odstraněna) |
| F3 | Sekce a navigace z konfigurace | zapínání sekcí, `nav.py` z konfigurace, MCP jen zapnuté, texty obvod/město | 2 dny | **hotovo** (vlastní pořadí menu z konfigurace zatím ne) |
| F4 | **Model záznamů a konektory (A)** | tabulka záznamů, API, mapa, export, MCP; konektory JSON/CSV/XML/RSS/XLSX/HTML/GeoJSON, profily OFN; geokódování z RÚIAN; obecné sekce seznam/mapa/kalendář | 2–3 týdny | **jádro hotové**: záznamy, JSON/GeoJSON/CSV/XML/RSS/OFN deska, API, MCP, `petka zdroj` ([návod](ZDROJE.md)). vlastní sekce `typ: seznam` ([návod](ZDROJE.md#6-vlastní-stránka-nad-záznamy)). Formát `html` (CSS selektory). Formát `xlsx`. Zbývá: geokódování, obvod z polohy, mapa a kalendář nad záznamy, export |
| F5 | **Pluginy (C) a vyčištění jádra** | rozhraní pluginu, přesun pardubických zdrojů do `petka-pardubice`, specializované sekce zapisují záznamy | 1–2 týdny | **vyčištění hotové**: čistě pardubické sekce (čištění, odpady, parkování, podněty, knihovna) odstraněné, sdílené části v `petka.spolecne`, úvod a ulice nad obecnými zdroji ([ZLEPSENI.md](ZLEPSENI.md), 7). Rozhraní pluginu zatím ne |
| F6 | **AI vrstva (B)** | konfigurace `ai` (profily, strop, vypnutí), AI extrakce se schématem z konfigurace, semafor obecně, prompty jako šablony s názvem portálu a území | 1–2 týdny | |
| F7 | Usnesení, deska a rozpočet univerzálně | jednotka u jednání, orgány z konfigurace, scraper odkazů podle vzoru, ladění parsování pro Ústí; desky a rozpočet z konfigurace | 1–2 týdny | **deska hotová**: desky = zdroje v `sekce.uredni-deska.zdroje`, libovolný formát ([ZDROJE.md](ZDROJE.md), kap. 7); Ústí má 9 desek. **Usnesení: sběr hotový** – orgány mají `druh` a `zapisy` (stránky, podstránky, selektor odkazů, `vzor` názvu, `cislo`), pardubice.eu už v kódu není; PDF bez hlasování (Ústí) rozdělí `parse.split_plain`. Zbývá: napojit `split_plain` do `process`/`build` (jednání bez hlasování, `passed` neznámé), texty promptů a stránek z názvů orgánů, víc zastupitelstev (obvody) v jednom nasazení, filtr `?obvod=` na desce, rozpočet (Monitor SP 20. 12. nedostupný) |
| F8 | **Hledání a novinky** | jednotný index a hledání, Co je nového, Můj přehled pro obvody/druhy, e-mailový souhrn, týdenní shrnutí od AI | 2 týdny | **začato**: `/novinky` a `/novinky.rss` ze všech zdrojů ([ZLEPSENI.md](ZLEPSENI.md)) |
| F9 | Administrace | editor, schéma, historie, Vyzkoušet zdroj, přehled úloh, fronta ke schválení, přihlášení | 1,5–2 týdny | **základ hotový**: `/admin` (token), editor s kontrolou při psaní, uložení s historií, Vyzkoušet zdroj, stav zdrojů. Zbývá: editor s napovídáním (CodeMirror + schéma), restart z adminu, fronta ke schválení, spuštění úlohy |
| F10 | Provoz | `petka scheduler`, docker-compose, generování k8s, výřez mapy | 3–4 dny | **hotovo kromě generování k8s a výřezu mapy**: `petka scheduler` (úlohy sekcí, zdroje s `rozvrh`, hlídač; `ulohy:` v konfiguraci), `docker-compose.yml`, Deployment `zdroje` pro Kubernetes, [docs/PROVOZ.md](PROVOZ.md) |
| F11 | Spuštění Ústí | `config/usti.yaml`, zdroje podle F0, data, nasazení | 1–2 týdny | |
| F12 | Dokumentace | „Jak spustit portál pro další město“, katalog formátů a pluginů, popis konfigurace ze schématu | 2 dny | **návod hotový**: [NOVE-MESTO.md](NOVE-MESTO.md), `petka mesto`, šablona `teplice.yaml` |

Celkem zhruba **3–4 měsíce** práce jednoho vývojáře s pomocí Claude (rozšíření o libovolné
zdroje, hledání a novinky plán zhruba zdvojnásobilo).

**Pořadí:** F1 → F2/F3 → F4 → (F5, F6, F7 souběžně) → F8. F9 a F10 jdou souběžně od F4.
První viditelný výsledek pro Ústí (deska, smlouvy, rozpočet, mapa přes obecné konektory) je
reálný po F4, tedy zhruba za 5–6 týdnů.

---

## 10. Rizika a rozhodnutí

1. **Vztah k upstreamu.** Přestavba (hlavně F4, F5) mění skoro celý kód; přebírat změny z
   `xaralis/otevrena-petka` bude čím dál těžší. Doporučení: nabídnout autorovi konfigurační
   vrstvu a model záznamů jako příspěvek. Jinak upstream jen jako inspirace.
2. **„Libovolný zdroj“ má hranici.** Deklarativní konektor zvládne strukturovaná data, AI
   extrakce nestrukturované texty; nedokumentovaná nebo hodně zvláštní API pořád potřebují
   plugin. Admin nikdy nebude „vlož odkaz na libovolný web a ono to pochopí“.
3. **AI a správnost.** Vše od AI je `odvozeno`, s odkazem na originál, doslovné texty se
   vyřezávají ze zdroje, nejisté výsledky schvaluje člověk. Strop nákladů v konfiguraci.
4. **Licence zdrojů.** U každého zdroje v konfiguraci `licence` a `citace`; bez licence se
   záznamy neexportují jako otevřená data (jen zobrazují s odkazem).
5. **Osobní údaje.** Konektor má seznam polí, která se nikdy neukládají (`neukladat: [...]`);
   úřední deska nadále skrývá adresáty doručení.
6. **Kraj** až po stabilizaci města; model území s ním počítá.
7. **Jeden web pro všechny obvody** (cesta `/nestemice/...`) místo subdomén.

---

## 11. Otevřené úkoly z F2/F3

- **Mapový podklad Ústí** (`src/petka/web/static/map/usti.pmtiles`): výřez z buildu Protomaps
  nástrojem [go-pmtiles](https://github.com/protomaps/go-pmtiles), obálka `uzemi.mapa.max`:
  `pmtiles extract https://build.protomaps.com/<datum>.pmtiles usti.pmtiles --bbox=13.90,50.55,14.19,50.75 --maxzoom=15`
  (ověřit `--maxzoom` podle `pmtiles show pardubice.pmtiles`).
- **Ilustrace na úvodní stránce** (`ulice/home.html`, Wolkerova na Dukle) je kreslená pro Pardubice:
  pro jiné město nahradit nebo skrýt podle konfigurace.
- Texty sekcí, které jsou jen pardubické (čištění, odpady, parkování, knihovna, podněty), zůstávají;
  přesunou se s pluginem `petka-pardubice` (F5).

## 12. Nejbližší kroky

1. F2 a F3: značka, texty a sekce z konfigurace (aby instance Ústí vypadala jako Ústí).
2. F4: model záznamů a první konektory; jako první zdroje Ústí registr smluv, Monitor státní
   pokladny a desky obvodů.
3. Rozhodnout bod 1 v rizicích (kontakt s upstreamem) dřív, než začne F5.
