# Plán: univerzální a konfigurovatelný portál

Cíl: jeden kód, který jde nasadit pro libovolné město (s obvody i bez nich, později kraj)
**jen změnou konfiguračního souboru**, a konfiguraci jde upravovat ve webovém editoru
(jako Frigate). Ústí nad Labem je první instance, Pardubice MO V druhá (kontrola, že nic
nerozbijeme).

Stav analýzy: 19. 12. 2026, commit upstreamu `42a34ce`.

---

## 1. Co je dnes napevno (analýza)

Kód má asi 19 tisíc řádků Pythonu, 13 sekcí a 26 migrací. Architektura je dobrý základ: sekce
jsou oddělené (`section.py`, registr v `sections.py`) a ADR 0001 už počítá s „obvodem jako
parametrem“. Konkrétně Pardubic se ale týká hodně míst:

| Oblast | Kde | Rozsah |
|---|---|---|
| Území a obvody | `obvody.py`: 8 obvodů Pardubic (RÚIAN kódy, názvy, římské číslice), jediný obsluhovaný `MO5`, `?obvod=` validuje proti `mo1–mo8`, chybová hláška „Pardubice I–VIII“ | 1 soubor, 23 importů, 14 použití `TOWN` |
| `"mo5"` natvrdo | `jobs.py`, `uredni_deska/*`, `cisteni/*` | 18 výskytů v 9 souborech |
| Adresy zdrojů | konstanty `FEED`, `BASE`, `LANDING`, `PAGE`, `URL`, `CITY` v `*/source.py` (pardubice.eu, smp-pce.cz, dejtip, chytrejsiparking, rozpocet.pardubice.eu) | ~20 konstant |
| Geografie | `BBOX`/`TOWN_BBOX` v `usneseni/geo.py`, `cisteni/ruian.py`; Overpass oblast `name=Pardubice` v `mista/osm.py`; mapa `pardubice.pmtiles` (10 MB) | 4 místa + mapový podklad |
| Orgány a hlasování | `usneseni/build.py`: `SEATS = {"zmo": 15, "rmo": 5}`, kvorum z toho; orgány jen `zmo`/`rmo`; `config/usneseni/members.yaml` | jádro sekce Usnesení |
| Texty a značka | „Pardubic…“, „Pětka“ v 68 Python souborech (288×) a 38 šablonách (121×): popisky, patička s autorem, meta description, MCP instrukce | rozsáhlé, ale mechanické |
| LLM prompty | `uredni_deska/digest.py` („Jsi redaktor portálu Otevřená Pětka…“), `usneseni/parse.py`, `enrich.py`, `score.py` | 5–6 promptů |
| Navigace | `nav.py`: skupiny a položky natvrdo, otázky typu „Kolik obvod utrácí“ | 1 soubor |
| Datový model | usnesení (`meetings`, `resolutions`, `votes`…) nemá sloupec území, předpokládá jeden obvod; deska má `notice_boards` (dobře), podněty/čištění/místa mají `obvod`/`obvody` s id `moN` | 3–4 migrace navíc |
| Provoz | CronJoby v `deploy/` pro k3s, rozvrhy jsou v YAML a v `docs/DATA-SOURCES.md` (hlídané testem) | nasazení jen pro Kubernetes |
| Testy | 36 testovacích souborů, fixtures z Pardubic | musí dál procházet s konfigurací Pardubic |

Závěr: přestavba je proveditelná, protože hranice sekcí jsou čisté. Většina práce je
mechanické vytažení konstant do konfigurace; jádrem je **nový model území** a **oddělení
sekce (co se ukazuje) od adaptéru zdroje (odkud se to bere)**.

---

## 2. Cílová architektura

### 2.1 Jedna instance = jedno území, popsané konfigurací

- Jedno nasazení obsluhuje jedno území (město, nebo kraj). Kopie pro další město =
  **nový konfigurační soubor**, ne nový fork kódu.
- Území je strom **územních jednotek**: `kraj → obec → obvod / část`. Město bez obvodů má
  jednu jednotku, město s obvody jednotku města a pod ní obvody.
- Id jednotek jsou volná (z konfigurace), např. `mesto`, `nestemice`, místo pevných `mo1–mo8`.
- Obvod pro stránky se určuje jako dnes z domény (ADR 0001); nově volitelně i z cesty
  (`/nestemice/...`), aby jedna doména zvládla všechny obvody. `?obvod=` validuje proti
  jednotkám z konfigurace. Bez obvodů se filtr ani přepínač obvodu neukazuje.

### 2.2 Sekce × adaptér

```
Sekce (UI, API, MCP, DB)      Adaptér zdroje (stahování, parsování)
uredni_deska           ←──    ofn-json            (obecný, OFN Úřední deska)
usneseni               ←──    pdf-llm + scraper   (obecný; scraper = vzor odkazů na stránce)
rozpocet               ←──    statnipokladna      (obecný, Monitor SP)  | gordic (Pardubice)
smlouvy                ←──    registr-smluv       (obecný, podle IČO)
mista                  ←──    overpass            (obecný, oblast z RÚIAN kódu obce)
ulice / obvody         ←──    ruian               (obecný)
uzavirky               ←──    ndic                (obecný, filtr podle polygonu území)
podnety                ←──    dejtip              (více měst, parametr `city`)
cisteni / odpady       ←──    smp-xlsx …          (specifické pro Pardubice)
parkovani              ←──    chytrejsiparking    (specifické)
```

- Adaptér je třída se jménem, Pydantic modelem svých parametrů a metodou `fetch()`.
  Registr adaptérů funguje jako registr sekcí.
- Sekce v konfiguraci říká, jestli je zapnutá, který adaptér používá, s jakými parametry,
  pro které jednotky a v jakém rozvrhu.
- Pardubické adaptéry zůstávají v kódu (nic se nemaže), jen se zapínají konfigurací.
  Díky tomu půjde dál přebírat změny z upstreamu.

### 2.3 Konfigurační soubor

YAML (čitelnější na ruční úpravy než JSON; editor umí obojí). Tajné hodnoty (API klíče,
tokeny) zůstávají v proměnných prostředí a konfigurace se na ně jen odkazuje (`${ANTHROPIC_API_KEY}`).

Náčrt pro Ústí (kódy jsou k ověření v RÚIAN):

```yaml
portal:
  nazev: Otevřené Ústí
  zkratka: Ústí
  url: https://otevreneusti.cz
  popis: Co se děje v Ústí nad Labem, srozumitelně a s odkazem na zdroj.
  provozovatel: "…"            # patička: kdo projekt dělá
  znacka: { logo: icons/brand.svg, barva: "#0b5cad" }

uzemi:
  obec: { id: usti, nazev: Ústí nad Labem, ruian: 554804, ico: "00081531" }   # ověřit
  obvody:                       # prázdné nebo vynechané = město bez obvodů
    - { id: mesto,     nazev: Ústí nad Labem-město,  ruian_momc: 0 }   # doplnit z RÚIAN
    - { id: nestemice, nazev: Ústí nad Labem-Neštěmice, ruian_momc: 0 }
    - { id: terasa,    nazev: Ústí nad Labem-Severní Terasa, ruian_momc: 0 }
    - { id: strekov,   nazev: Ústí nad Labem-Střekov, ruian_momc: 0 }
  domeny: { otevreneusti.cz: usti, localhost: usti }
  mapa: { pmtiles: map/usti.pmtiles }        # bbox se spočítá z polygonu obce

organy:
  - { id: zm, nazev: Zastupitelstvo města, jednotka: usti, mandatu: 37 }   # ověřit
  - { id: rm, nazev: Rada města, jednotka: usti, mandatu: 11 }

sekce:
  uredni_deska:
    zapnuto: true
    rozvrh: "7 * * * *"
    desky:
      - { id: mm, jednotka: usti, adapter: ofn-json, url: "https://…", stranka: "https://…" }
  usneseni:
    zapnuto: true
    adapter: pdf-llm
    zdroje:
      - { organ: zm, stranka: "https://…", vzor_odkazu: "usneseni.*\\.pdf" }
  mista:    { zapnuto: true, adapter: overpass }
  smlouvy:  { zapnuto: true, adapter: registr-smluv }
  rozpocet: { zapnuto: false }
  parkovani: { zapnuto: false }

navigace:                       # volitelné; bez ní se menu sestaví ze zapnutých sekcí
  - { skupina: Radnice, polozky: [uredni_deska, usneseni, zastupitele] }
```

Varianta **bez obvodů** se liší jen tím, že `obvody` chybí. Varianta **Pardubice MO V**
(`config/priklady/pardubice-mo5.yaml`) popisuje dnešní stav a slouží jako regresní test.

### 2.4 Administrace: webový editor konfigurace (jako Frigate)

- Stránka `/admin/config`: editor kódu (Monaco nebo CodeMirror 6, servírovaný z vlastního
  serveru, protože projekt nic nenačítá od třetích stran) se zvýrazněním YAML.
- **JSON Schema** se generuje z Pydantic modelů konfigurace (`petka config schema`). Editor
  z něj nabízí doplňování, popisky polí a podtrhává chyby už při psaní (monaco-yaml /
  codemirror-json-schema).
- Tlačítka **Uložit** (validace, zápis, nic se nerestartuje), **Uložit a použít** (validace,
  zápis, znovunačtení konfigurace za běhu) a **Zahodit**. Neplatná konfigurace se nikdy
  neuloží, server vrátí seznam chyb s řádky.
- **Historie verzí**: každé uložení jde do tabulky `config_versions` (kdo, kdy, diff),
  s možností vrátit předchozí verzi.
- **Přihlášení**: heslo nebo token z proměnné `ADMIN_TOKEN`, session cookie jen pro `/admin`
  (zbytek webu zůstává bez cookies). Alternativně admin vypnout a nechat ho za reverzní proxy.
- Doplňkové stránky v adminu: stav úloh (kdy naposledy běžely, chyby; tabulka `beh` už existuje)
  a tlačítko „spustit teď“ u každé úlohy.
- Kde konfigurace leží: soubor na zapisovatelném svazku (`CONFIG_PATH`, výchozí
  `config/portal.yaml`). Kubernetes ConfigMap je jen pro čtení, proto PVC, nebo varianta
  „konfigurace v DB, soubor jen jako výchozí stav“ (rozhodnout v F6).

### 2.5 Provoz bez Kubernetes

Nová instance pro jiné město nemá mít povinně k3s. Přidat:
- `docker-compose.yml`: web, Postgres s pgvectorem, volitelně embeddingy,
- `petka scheduler`: proces, který spouští úlohy podle `rozvrh` z konfigurace. CronJoby
  v `deploy/` se pak z konfigurace generují (`petka deploy k8s`), místo aby se psaly ručně.

---

## 3. Fáze

Každá fáze končí zelenými testy s konfigurací Pardubic a funkční instancí. Odhady jsou
hrubé, pro jednoho vývojáře s pomocí Claude.

| # | Fáze | Obsah | Odhad |
|---|---|---|---|
| F0 | Průzkum zdrojů Ústí | Pro každou sekci zjistit, co Ústí a obvody zveřejňují: deska OFN (NKOD), zápisy a usnesení (formát PDF, jmenovité hlasování?), rozpočet v Monitoru SP, registr smluv, podněty. Výstup: `docs/ZDROJE-USTI.md` s rozhodnutím, které sekce zapnout. Dá se dělat souběžně s F1. | 1–2 dny |
| F1 | Jádro konfigurace | Pydantic modely (`portal`, `uzemi`, `organy`, `sekce`), načítání a validace, `petka config validate`/`schema`, globální `get_config()`. `obvody.py` přepsat na čtení z konfigurace (volná id, 0..n obvodů, ADR 0003). `config/priklady/pardubice-mo5.yaml`, testy beze změny chování. | 3–4 dny |
| F2 | Značka, texty, mapa | Šablony a meta texty z konfigurace (`SITE_NAME` už existuje), patička, ikony; `mapa.pmtiles`; bbox z polygonu obce (RÚIAN) místo konstant; skript na výřez pmtiles pro nové město. | 2–3 dny |
| F3 | Sekce a navigace z konfigurace | Zapnutí/vypnutí sekcí, `nav.py` z konfigurace (nebo automaticky), úvodní stránka, `/data`, MCP nástroje jen ze zapnutých sekcí, texty „obvod/město“ podle typu území. | 2 dny |
| F4 | Vrstva adaptérů | Rozhraní adaptéru a registr; přesun konstant ze `source.py` do parametrů. Obecné adaptéry: `ofn-json`, `overpass`, `ruian`, `ndic`, `pdf-llm` (scraper odkazů podle vzoru). Pardubické adaptéry jen obalit. | 4–6 dnů |
| F5 | Datový model a usnesení | Migrace: jednotka u jednání/usnesení, orgány z konfigurace (`mandatu` → kvorum), id obvodů ze konfigurace u podnětů/čištění/míst. LLM prompty jako šablony s názvem portálu a území. | 3–4 dny |
| F6 | Administrace | `/admin/config` s editorem a schématem, přihlášení, historie verzí, znovunačtení za běhu, stav úloh a ruční spuštění. | 4–5 dnů |
| F7 | Provoz | `petka scheduler`, `docker-compose.yml`, generování k8s CronJobů z konfigurace, `.env.example`. | 2 dny |
| F8 | Spuštění Ústí | `config/usti.yaml`, mapa, nové adaptéry podle F0 (`registr-smluv`, `statnipokladna` pro rozpočet), naplnění dat, nasazení. | 1–2 týdny podle zdrojů |
| F9 | Dokumentace | „Jak spustit portál pro další město“ krok za krokem; popis konfigurace generovaný ze schématu. | 1 den |

Celkem zhruba **5–7 týdnů** práce; první viditelný výsledek pro Ústí (deska, místa, mapa,
smlouvy) je reálný po F1–F4 a části F8, tedy asi za 3 týdny.

Pořadí F1 → F2/F3 → F4 → F5 je pevné (vše stojí na modelu konfigurace). F6 a F7 jdou dělat
souběžně s F4/F5, jakmile je hotová F1.

---

## 4. Rizika a rozhodnutí

1. **Vztah k upstreamu.** Přestavba se dotkne skoro každého souboru, takže pozdější přebírání
   změn z `xaralis/otevrena-petka` bude čím dál těžší. Upstream přitom sám míří k víc obvodům
   (ADR 0001, projekt Otevřené Pardubice). **Doporučení:** ozvat se autorovi a nabídnout
   konfigurační vrstvu (F1, F4) jako příspěvek upstreamu. Pokud nebude zájem, upstream bereme
   jako zdroj inspirace, ne jako větev ke slučování.
2. **Hranice konfigurace.** Konfigurace zvládne adresy, parametry, zapnutí a texty. Zdroj
   s vlastním formátem (xlsx harmonogramu, nestandardní PDF) potřebuje adaptér v kódu.
   Admin tedy nikdy nebude „přidej libovolný web“, ale „vyber adaptér a vyplň parametry“.
3. **Usnesení jsou nejcitlivější.** Parsování zápisů přes LLM je laděné na formát MO V
   (jmenovité hlasy jen menšiny, dopočet ostatních). Ústí může mít jiný formát; počítat
   s laděním promptů a s ruční kontrolou prvních jednání.
4. **Kraj** (stovky obcí, různé zdroje) až po stabilizaci města; model území s ním počítá.
5. **Jeden web pro všechny obvody, nebo web pro každý obvod?** U Ústí doporučuji jeden web pro
   celé město s přepínačem obvodu (cesta `/nestemice/...`), ne subdomény.
6. **Licence a značka.** Kód MIT (zachovat copyright upstreamu), pardubická data CC BY se
   v instanci Ústí nepoužijí. Značku „Pětka“ a patičku s autorem upstreamu odstranit (F2).

---

## 5. Stav

- F0 průzkum zdrojů Ústí: první kolo hotové, [ZDROJE-USTI.md](ZDROJE-USTI.md).
- F1 jádro konfigurace: hotové (`petka.config`, `obvody.py` z konfigurace, vzory, schéma, ADR 0003).
  Zbývá z F1: sekce zatím nečtou `zapnuto` (přesunuto do F3).

## 6. Nejbližší kroky

1. F0: průzkum zdrojů Ústí (lze hned, bez kódu).
2. F1: modely konfigurace a `pardubice-mo5.yaml`, `obvody.py` na konfiguraci, ADR 0003
   „Konfigurace území a sekcí“.
3. Rozhodnout bod 1 v rizicích (kontakt s upstreamem) dřív, než začne F4.
