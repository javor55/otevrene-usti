# Technický audit a seznam ticketů

Stav repozitáře: commit `fc8d1b6`, 22. 12. 2026. Audit nic v kódu nezměnil.

**Hotové tickety (doplněno po auditu):** ID-001 až ID-044, tedy všechny (P0 až P3). Část 1 popisuje stav před opravami.

**Jak se ověřovalo.** Čtení kódu, testy (čtyři souběžné části s databází, jeden běh bez ní), spuštění
webu se všemi čtyřmi konfiguracemi z `config/priklady/`, průchod 90–119 adres u každé z nich nad
prázdnou databází, web Ústí za `deploy/compose/Caddyfile` (Caddy 2.6.2, HTTP na localhostu, jen
s upravenou adresou webu), hledání nepoužitého kódu (`vulture`, `ruff`). U ticketů, kde se závada
podařila vyvolat, je napsáno **Ověřeno spuštěním**; ostatní vycházejí z přečteného kódu.

**Co ověřit nešlo.** Stav GitHub Actions (API vrátilo 0 běhů, další dotazy proxy odmítla), stahování z
`rmzm.mag-ul.cz`, Overpass, NDIC, skutečné služby AI a certifikát Let's Encrypt.

---

# Část 1: Exekutivní souhrn (stav aplikace)

| Oblast | Stav | Hlavní důvod |
|---|---|---|
| 1. Celkový stav a funkčnost | **Částečně** | aplikace běží, ale redakce karet jde otevřít podvrženou hlavičkou a několik chyb kazí data |
| 2. Pozůstatky z původního forku | **Částečně** | texty stránek jsou zobecněné, ikony, sdílecí obrázky a odkazy jsou pořád „Otevřená Pětka“ |
| 3. Administrace | **Částečně** | editor konfigurace funguje; redakce, úlohy a restart v něm chybí, přihlášení je slabé |
| 4. Dokumentace | **Částečně** | nasazení je popsané dobře; README je zastaralé, část proměnných a dokumentů neodpovídá |

**Závěr:** před zpřístupněním na internetu je nutné opravit **ID-001**. Pro pilot jsou potřeba i ostatní
tickety P1. Zbytek pilotu nebrání.

## 1. Celkový stav a funkčnost: Částečně

Funguje:

- Všechny čtyři konfigurace projdou `petka config validate` a web s nimi naběhne. Při průchodu nevznikla
  žádná chyba 500. Odpovědi 404 a 503 dávaly jen soubory a API bez dat (ID-038).
- S databází a předem založenými rozšířeními prošlo 766 testů, 1 se přeskočil.
- V kódu nejsou žádné `TODO` ani `FIXME`, `config/schema.json` odpovídá modelům v `src/petka/config.py`.
- Tok dat zdroj → databáze → web je ošetřený: transakce, ochrana proti výpadku zdroje (`min_podil`),
  záznam běhů (`beh`, `zdroje_behy`), hlídač (`src/petka/beh/hlidac.py`).

Nefunguje:

- **Kritické:** `/radnice/uredni-deska/navrhy` pustí každého, kdo pošle hlavičku `X-Auth-User`
  (`src/petka/uredni_deska/web.py`, `_reviewer`). `deploy/compose/Caddyfile` ji neodstraňuje (ID-001).
- Bez databáze, tedy tak, jak testy pouští `.github/workflows/docker.yml`, padají 2 testy a obraz se
  nesestaví. Na čisté databázi testy skončí chybou hned při přípravě (ID-002).
- Úloha `deska-karty` čte data přes veřejnou adresu portálu; heslo v Caddy ji shodí (ID-003).
- Časy ze zdrojů se ukládají posunuté o 1–2 hodiny (ID-004), změna mapování zdroje se nemusí
  projevit (ID-005), odkaz `javascript:` ze zdroje se dostane na web (ID-006),
  záznamy odebraného zdroje na webu zůstanou (ID-013).
- Mapy mají podklad jen pro Pardubice (ID-010), rozpočet umí jen Pardubice (ID-021).

## 2. Pozůstatky z původního forku: Částečně

- Viditelné: `src/petka/web/static/icons/og.png`, `favicon.ico`, `apple-touch-icon.png`, `icon-192.png`,
  `icon-512.png` (ID-007), odkazy na cizí repozitář ve třech šablonách a v exportu dat (ID-011), texty
  upozornění „Pětka“ v `sw.js` a `upozorneni.js` (ID-014).
- Funkční: ruční seznam úřadů Pardubic `data/mista/hodiny.json` platí pro každé město (ID-019), bez
  `PETKA_CONFIG` se portál spustí jako Pardubice (ID-020).
- Balast: 93 MB pardubických dat a 10 MB mapy v obrazu (ID-022), 12 nepoužitých tabulek (ID-031), mrtvý
  kód Dej Tipu a čištění (ID-030), závislosti `olefile` a `icalendar` (ID-032).
- Názvosloví: `mo5` v API, databázi a MCP, balík `petka`, projekt `otevrena-petka` (ID-033, ID-034).

## 3. Administrace: Částečně

- Existuje (`src/petka/web/admin.py`) a bez `ADMIN_TOKEN` je vypnutá (404).
- **Zabezpečení:** jeden sdílený token. Cookie je `HttpOnly` a `SameSite=Strict`, zápisy kontrolují `Origin`.
  Chybí omezení pokusů. Cookie je u všech přihlášení stejná a po odhlášení platí dál (ID-008).
- **Lze spravovat:** celý soubor `portal.yaml` (portál, území, orgány, sekce, úlohy, zdroje) s kontrolou při
  psaní, historií verzí a tlačítkem „Vyzkoušet zdroj“.
- **Vyžaduje příkazovou řádku nebo zásah na serveru:** schválení karet (ID-009), restart po změně
  (ID-017), spuštění úloh a dokumenty, které selhaly (ID-018), členové zastupitelstva
  (`members.yaml`), mapový podklad, klíče v `.env`.
- Ovládání mate po vypršení přihlášení a po uložení (ID-015), dva správci si přepíšou změny (ID-016).

## 4. Dokumentace: Částečně

- **Dobré:** `docs/NASAZENI.md` (od serveru po kontrolní seznam), `docs/PROVOZ.md`, `docs/NOVE-MESTO.md`,
  `docs/ZDROJE.md`, `config/schema.json`.
- **Zastaralé:** `README.md` uvádí „začátek vývoje“ a pro příkazy odkazuje na původní README (ID-024).
  `docs/DATA-SOURCES.md`, `GLOSSARY.md` a další popisují Pardubice (ID-035).
- **Neúplné:** 11 proměnných čtených v kódu nemá popis nikde, další chybí v `.env.example` (ID-025).
- **Nepravdivé:** stránky Soukromí a Přístupnost tvrdí věci, které pro nové nasazení neplatí (ID-012).
- **CI/CD:** workflow není popsané, manifesty v `deploy/` jsou pardubické a bez webu a databáze (ID-036).

---

# Část 2: Rozřazené tickety pro další agenty

Společné pro všechny tickety:

- Konfigurace se čte z YAML (`PETKA_CONFIG`), vzory jsou v `config/priklady/`. Nic nového nesmí natvrdo
  předpokládat konkrétní město.
- Testy: `TEST_DATABASE_URL=postgresql://… uv run pytest -q`, stačí prázdný Postgres
  s pgvectorem (README, „Lokální běh“).
- Po změně modelů v `src/petka/config.py` přegenerovat schéma: `uv run petka config schema > config/schema.json`.
- Texty pro lidi česky, tajné hodnoty nikdy do gitu ani do konfigurace.

## P0 – Blocker

### [ID-001] Zavřít redakci karet, která věří hlavičce X-Auth-User
- **Stav:** Hotovo 22. 12. 2026. Zapnutí redakce popisuje `docs/NASAZENI.md`, krok 6.
- **Kategorie:** `Security`
- **Priorita:** `P0 - Blocker`
- **Dotčené soubory:** `src/petka/uredni_deska/web.py`, `deploy/compose/Caddyfile`, `.env.example`, `docs/NASAZENI.md`, `tests/test_deska_cluster.py`
- **Popis problému:** `_reviewer()` pustí na `/radnice/uredni-deska/navrhy` každého, kdo pošle neprázdnou hlavičku `X-Auth-User`. Spoléhá na ingress v Kubernetes, který ji zvenku odstraňuje. `docker-compose.yml` ani `deploy/compose/Caddyfile` to nedělají. Kdokoli tak může číst nevydané návrhy, včetně těch zadržených kvůli osobním údajům, a přes `POST /navrhy/{nid}/vydat` a `/zahodit` je vydat nebo zahodit. `_same_site()` nepomůže, `Origin` si útočník nastaví. **Ověřeno spuštěním** za Caddyfilem z repozitáře: bez hlavičky 404, s hlavičkou 200, `POST …/vydat` 303.
- **Navrhované řešení:** (1) V `_reviewer()` hlavičku přijmout jen tehdy, když je nastavená nová proměnná `REVIEW_PROXY_SECRET` a požadavek nese shodnou hlavičku `X-Review-Secret` (porovnat přes `hmac.compare_digest`). Výchozí stav bez proměnné: vždy 404. (2) V Caddyfile uvnitř `reverse_proxy web:8080 { … }` přidat `header_up -X-Auth-User` a `header_up -X-Review-Secret`. (3) Proměnnou popsat v `.env.example` a v `docs/NASAZENI.md`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Bez `REVIEW_PROXY_SECRET` vrací GET i POST pod `/radnice/uredni-deska/navrhy` 404 s jakoukoli hlavičkou `X-Auth-User`.
  - [x] Se správným tajemstvím a uživatelem redakce funguje, se špatným vrací 404; obojí kryje test.
  - [x] Caddyfile obě hlavičky od klienta odstraňuje a projde `caddy validate`.
- **Závislosti:** Žádné

## P1 – High

### [ID-002] Opravit testy bez databáze a na čisté databázi, aby prošlo CI
- **Stav:** Hotovo 22. 12. 2026, první běh na GitHubu prošel a publikoval obraz.
- **Kategorie:** `Bug`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `.github/workflows/docker.yml`, `tests/conftest.py`, `tests/test_konfigurace_sekci.py`, `README.md`
- **Popis problému:** Workflow pouští `uv run pytest -q` bez Postgresu. **Ověřeno spuštěním:** bez databáze skončí 2 testy chybou (`test_brand_of_a_new_town_is_its_own`, `test_original_portal_keeps_its_brand`), protože čtou `/radnice/usneseni`, která bez databáze vrátí chybovou stránku. Krok sestavení obrazu se pak nespustí. Druhá závada: na nové databázi skončí všechny testy chybou `text search dictionary "public.unaccent" does not exist`. `conftest.py` nastaví `search_path=petka_test,public`, takže `CREATE EXTENSION` z `migrations/001_init.sql` založí rozšíření v testovacím schématu a funkce `f_unaccent` hledá `public.unaccent`.
- **Navrhované řešení:** (1) V `_own_database()` před `db.migrate()` založit `vector`, `unaccent` a `pg_trgm` příkazem `CREATE EXTENSION IF NOT EXISTS … SCHEMA public`. (2) Ve workflow přidat službu `pgvector/pgvector:pg17` s healthcheckem a proměnnou `TEST_DATABASE_URL`. (3) V obou testech kontrolu stránky usnesení bez databáze přeskočit. (4) Testy spouštět i pro `pull_request`, sestavení a push obrazu jen pro `main`. (5) Ověřit, že jsou v repozitáři zapnuté Actions.
- **Akceptační kritéria (Definition of Done):**
  - [x] `uv run pytest -q` projde bez databáze (0 failed).
  - [x] Testy projdou proti čerstvému kontejneru `pgvector/pgvector:pg17` bez ruční přípravy.
  - [x] Workflow proběhne zeleně s databází a na `main` publikuje obraz.
- **Závislosti:** Žádné

### [ID-003] Karty úřední desky číst z databáze, ne přes veřejnou adresu
- **Stav:** Hotovo 22. 12. 2026.
- **Kategorie:** `Bug`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/uredni_deska/digest.py`, `src/petka/uredni_deska/queries.py`, `tests/test_deska_digest.py`
- **Popis problému:** `notices()` a `_group_of()` stahují oznámení z `{PUBLIC_URL}/api/v1/uredni-deska/notices`. Úloha `deska-karty` proto spadne, když doména ještě nemíří na server, když se používá jen `localhost` nebo když je v Caddy zapnuté `basic_auth` pro uzavřený pilot, který doporučuje `docs/NASAZENI.md`. **Ověřeno spuštěním** proti adrese, která vrací 401: běh skončil kódem 1 a v tabulce `beh` je `HTTPStatusError … 401`. Pokud na doméně běží jiná instance, karty by se psaly z jejích dat.
- **Navrhované řešení:** Pokud je nastavené `DATABASE_URL`, číst přímo z databáze přes `queries.search()` (po stránkách) a `queries.notice()`, ve stejném tvaru jako API. Cestu přes HTTP ponechat jen bez databáze nebo s výslovným přepínačem `--z-webu`.
- **Akceptační kritéria (Definition of Done):**
  - [x] S `DATABASE_URL` neudělá `deska-auto` žádný požadavek na `PUBLIC_URL` (test s nedostupnou adresou).
  - [x] Seznam oznámení z databáze je shodný s odpovědí API (test).
  - [x] Odpojené psaní karet přes HTTP funguje dál.
- **Závislosti:** Žádné

### [ID-004] Časy ze zdrojů bez časového pásma ukládat jako místní
- **Stav:** Hotovo 22. 12. 2026. `--force` není potřeba: po nasazení se každý zdroj jednou stáhne celý (viz ID-005).
- **Kategorie:** `Bug`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/zdroje/formaty.py`, `src/petka/db.py`, `src/petka/zdroje/web.py`, `src/petka/uredni_deska/digest.py`, `src/petka/uredni_deska/source.py`, `tests/test_zdroje.py`
- **Popis problému:** `when()` vrací čas bez pásma („Naive times stay naive (local)“) a sloupce tabulky `zaznamy` jsou `timestamptz`. Kontejner databáze běží v UTC, takže se místní čas uloží jako UTC. **Ověřeno spuštěním:** akce „22. 12. 2026 18:00“ se uloží jako 18:00 UTC, v Praze 19:00 (v létě 20:00); API vrací `2026-12-22T18:00:00+00:00`. `dt.date.today()` v `zdroje/web.py` a `digest.py` navíc v kontejneru mezi půlnocí a 1:00 (v létě 2:00) vrací včerejší den.
- **Navrhované řešení:** V `record()` doplnit časům bez pásma `ZoneInfo(config.get().portal.casove_pasmo)`; časy s pásmem neměnit. Zavést pomocnou funkci `dnes()` v pásmu portálu a použít ji místo `date.today()` tam, kde jde o dnešek pro lidi. Ověřit stejné chování u `uredni_deska/source.py`. Existující záznamy opraví stažení s `--force`; zapsat to do dokumentace.
- **Akceptační kritéria (Definition of Done):**
  - [x] „22. 12. 2026 18:00“ se uloží jako 17:00 UTC a „22. 7. 2026 18:00“ jako 16:00 UTC (test).
  - [x] Samotné datum se na webu ukáže jako stejný den při databázi v UTC i v pásmu Europe/Prague (test).
  - [x] ISO čas s pásmem a RFC 822 zůstanou beze změny.
- **Závislosti:** Žádné

### [ID-005] Po změně konfigurace zdroje nepoužít starý ETag
- **Stav:** Hotovo 22. 12. 2026, stejně i pro úřední desky (`notice_boards.otisk`).
- **Kategorie:** `Bug`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/zdroje/jobs.py`, `migrations/` (nový soubor), `tests/test_zdroje.py`
- **Popis problému:** `stahnout()` posílá `If-None-Match` a `If-Modified-Since` z posledního běhu bez ohledu na to, zda se mezitím změnila definice zdroje. Server odpoví 304 a nové mapování se nepoužije, dokud se nezmění data. **Ověřeno spuštěním:** po změně `mapovani.titulek` z pole `a` na `b` vrátil druhý běh `nezmeneno=True` a v databázi zůstal starý titulek. Správce v administraci vidí správný náhled („Vyzkoušet zdroj“), ale web se nezmění.
- **Navrhované řešení:** Do `zdroje_behy` přidat sloupec `otisk` (sha256 z JSON definice zdroje bez `nazev`, `rozvrh`, `citace`, `licence`, `stranka`). Hlavičky ETag a Last-Modified poslat jen při shodě otisku s posledním úspěšným během. Při jiném otisku přeskočit i kontrolu `min_podil`, protože počet se mohl změnit záměrně. Otisk nepočítat z rozbalených tajných hodnot `${…}`, nebo je z něj vynechat.
- **Akceptační kritéria (Definition of Done):**
  - [x] Po změně `mapovani`, `stahovani`, `jednotky` nebo `neukladat` se zdroj stáhne celý a záznamy se přepíšou (test).
  - [x] Bez změny se dál využívá 304 (test).
  - [x] Migrace projde na existující databázi.
- **Závislosti:** Žádné

### [ID-006] Nepustit na web odkazy ze zdrojů s jiným schématem než http(s)
- **Stav:** Hotovo 22. 12. 2026, uložené odkazy vyčistí migrace 029.
- **Kategorie:** `Security`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/zdroje/formaty.py`, `src/petka/uredni_deska/source.py`, `src/petka/web/templates/zdroje/novinky.html`, `src/petka/web/templates/zdroje/seznam.html`, `tests/test_zdroje.py`
- **Popis problému:** Pole `url` se z cizího zdroje ukládá bez kontroly a šablony ho vypisují jako `href="{{ r.url }}"`. Escapování HTML proti `javascript:` nechrání. **Ověřeno spuštěním:** záznam s adresou `javascript:alert(document.domain)` se na `/novinky` vypsal jako funkční odkaz. Napadený nebo chybný zdroj tak může spustit skript v doméně portálu. Relativní adresy z JSON a RSS se navíc nepřevádějí na úplné (u HTML ano).
- **Navrhované řešení:** Přidat funkci `bezpecna_url(value, base)`: doplní relativní adresu podle `stahovani.url` a vrátí jen `http` a `https` (případně `mailto`), jinak `None`. Použít ji v `record()` na `url` i na `atributy.dokumenty[].url` a stejně v `uredni_deska/source.py`. Existující data vyčistí nové stažení s `--force`.
- **Akceptační kritéria (Definition of Done):**
  - [x] `javascript:`, `data:` a `vbscript:`, i s velkými písmeny a mezerami na začátku, skončí jako `None` (test).
  - [x] Relativní odkaz z RSS a JSON se uloží jako úplná adresa (test).
  - [x] Záznam bez adresy se zobrazí bez odkazu.
- **Závislosti:** Žádné

### [ID-007] Generovat ikony a sdílecí obrázky podle značky portálu
- **Stav:** Hotovo 22. 12. 2026: kreslí `src/petka/web/ikony.py` a `og.py`. Vlastní soubory jsou ve složce `portal.znacka.ikony` (ve `static/` nebo vedle konfigurace); pardubické obrázky zůstaly bajt po bajtu stejné. Na světlé barvě je písmo tmavé, `theme-color` stránek se řídí konfigurací.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/web/og.py`, `src/petka/web/app.py`, `src/petka/web/static/icons/`, `src/petka/web/templates/base.html`, `src/petka/config.py`, `tests/test_og.py`
- **Popis problému:** Logo v hlavičce a `/znacka.svg` se řídí konfigurací, soubory pro sdílení a mobil ne. **Ověřeno spuštěním** s `usti.yaml`: `/og/soukromi.png` má nahoře logo a nápis „Otevřená Pětka“, dole „Otevřená data městského obvodu“ a červenou barvu, protože `og.py` maluje přes `static/icons/og.png` a barvu má v konstantě `RED`. `/favicon.ico`, `/apple-touch-icon.png` a ikony manifestu ukazují štít s „5“. Každý odkaz sdílený na sociální síti tak nese cizí značku.
- **Navrhované řešení:** `og._base()` nakreslit v Pillow od základu: pozadí `portal.znacka.barva`, štít s písmenem jako ve `znacka()`, název portálu, vpravo dole `obvod.label`; barvu textu zvolit podle kontrastu. Stejnou kreslicí funkcí vydávat `/favicon.ico`, `/apple-touch-icon.png`, `/icons/192.png`, `/icons/512.png` a obecný sdílecí obrázek pro chybové stránky. Pro `znacka.logo` jiné než `auto` povolit v konfiguraci cestu k vlastním souborům, `pardubice-mo5.yaml` nastavit na ty dosavadní.
- **Akceptační kritéria (Definition of Done):**
  - [x] S `usti.yaml` nevrací žádná z těchto adres obrázek z `static/icons/`.
  - [x] Obrázky používají `portal.nazev`, písmeno ze `zkratka` a `znacka.barva` (test na barvu bodu a na různý výstup pro dvě konfigurace).
  - [x] Pardubická konfigurace vypadá jako dosud.
- **Závislosti:** Žádné

### [ID-008] Přihlášení do administrace: omezit pokusy a zavést skutečné relace
- **Stav:** Hotovo 22. 12. 2026: relace jsou v tabulce `admin_relace` (`src/petka/web/relace.py`), pokusy se počítají v paměti. V databázi je HMAC cookie s klíčem `ADMIN_TOKEN` místo prostého sha256: změna tokenu tak zneplatní všechny relace bez dalšího sloupce. Cookie má `SameSite=Lax` (dřív `Strict`), aby odkaz z upozornění našel přihlášeného správce; zápisy dál hlídá kontrola `Origin`.
- **Kategorie:** `Security`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/web/admin.py`, `src/petka/cli.py`, `migrations/` (nový soubor), `docs/NASAZENI.md`, `tests/test_admin.py`
- **Popis problému:** `_sig()` je HMAC z tokenu a konstanty, takže cookie je při každém přihlášení stejná a neobsahuje čas. **Ověřeno spuštěním:** dvě přihlášení dají totožnou cookie a po `/admin/odhlaseni` stará cookie dál vrací `/admin` 200. Dvanáct hodin platnosti hlídá jen prohlížeč. Pokusy nejsou nijak omezené; jedinou brzdou je `time.sleep(1)`, který navíc drží vlákno společné pro celý web (při 120 souběžných pokusech trvala běžná stránka 2,4 s). `serve()` má `forwarded_allow_ips="*"`, takže klient může při přímém přístupu na port 8080 podvrhnout svou adresu.
- **Navrhované řešení:** Tabulka `admin_relace` (hash náhodného id, vytvořeno, vyprší, naposledy). Cookie nese náhodné id (`secrets.token_urlsafe(32)`), v databázi je jen jeho sha256; odhlášení řádek smaže, změna `ADMIN_TOKEN` zneplatní všechny. Omezení: například 5 neúspěchů za 15 minut na adresu a celkový strop, odpověď 429 s `Retry-After` místo `sleep`. Důvěryhodné proxy nastavit proměnnou `TRUSTED_PROXIES` (výchozí `127.0.0.1`, v HTTPS sestavě síť Dockeru). Krátký `ADMIN_TOKEN` (pod 16 znaků) odmítnout s hlášením v logu.
- **Akceptační kritéria (Definition of Done):**
  - [x] Dvě přihlášení mají různou cookie; po odhlášení a po 12 hodinách server cookie odmítne (test).
  - [x] Šestý chybný pokus dostane 429 a běžné stránky se nezpomalí.
  - [x] Podvržené `X-Forwarded-For` od nedůvěryhodného klienta omezení neobejde (test).
- **Závislosti:** Žádné

### [ID-009] Redakce karet úřední desky v administraci
- **Stav:** Hotovo 22. 12. 2026: stejné stránky slouží administraci (`/admin/deska`) i proxy (`/radnice/uredni-deska/navrhy`). Schvalovatel je jméno zadané při přihlášení, na kartě v poli `approved_by`; web ani API ho neukazují. Při tom opraveno: obrázky karet s id z otisku adresy (desky Ústí) vracely 404.
- **Kategorie:** `Admin`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/uredni_deska/web.py`, `src/petka/uredni_deska/cli.py`, `src/petka/web/admin.py`, `src/petka/web/templates/uredni_deska/navrhy.html`, `src/petka/web/templates/uredni_deska/notice.html`, `docs/deska-pilot.md`, `tests/test_deska_cluster.py`
- **Popis problému:** Karta, kterou kontrola nepustí, čeká na člověka. V sestavě docker-compose k ní ale nevede žádná poctivá cesta: stránka `/navrhy` čeká na hlavičku od ingressu, který v compose není. Zbývají příkazy `deska-cekajici`, `deska-publish` a `deska-reject` a potom `deska-load`. Upozornění z `cli.auto()` odkazuje správce na adresu, která mu vrátí 404.
- **Navrhované řešení:** Do `_reviewer()` přidat jako druhou možnost platnou relaci administrace. Cookie má `path=/admin`, proto redakci vystavit na `/admin/deska` (seznam, náhled, vydat, zahodit) a stávající pohledy z `web.py` znovu použít. Schvalovatele zapsat ke kartě. Na `/admin` přidat odkaz s počtem čekajících. `PREVIEW` v `cli.py` nasměrovat na novou adresu.
- **Akceptační kritéria (Definition of Done):**
  - [x] Přihlášený správce v compose kartu zobrazí, vydá i zahodí; web se změní bez restartu.
  - [x] Nepřihlášený dostane přesměrování na přihlášení a obrázky návrhů nevidí.
  - [x] Odkaz v upozornění vede na funkční stránku; test pokrývá vydání i zahození.
- **Závislosti:** Vyžaduje dokončení ID-001 a ID-008

### [ID-010] Mapový podklad pro libovolné město bez sestavení obrazu
- **Stav:** Hotovo 22. 12. 2026: `src/petka/web/podklad.py`, příkazy `petka mapa stahnout` a `petka mapa stav`, nástroj `pmtiles` je v obrazu. Nový soubor web použije hned, bez restartu; poškozený nebo neúplný přeskočí a ohlásí. Výřez Ústí ověřen naostro z build.protomaps.com (12,6 MB za 11 s) i v prohlížeči.
- **Kategorie:** `Improvement`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/web/app.py`, `src/petka/web/render.py`, `src/petka/cli.py`, `src/petka/config.py`, `src/petka/web/static/petkamap.js`, `src/petka/web/static/map/map.js`, `docs/NASAZENI.md`, `docs/NOVE-MESTO.md`
- **Popis problému:** Repozitář obsahuje jen `static/map/pardubice.pmtiles`. Konfigurace Ústí, Teplic i vzoru bez obvodů odkazují na soubory, které neexistují, takže mapy nemají podklad a web to návštěvníkovi neřekne. Správce musí soubor vyříznout ručně, nakopírovat do zdrojového kódu a sestavit obraz znovu.
- **Navrhované řešení:** (1) `uzemi.mapa.pmtiles` hledat nejdřív v `DATA_DIR/map/`, potom ve `static/`, a vydávat ho na `/mapa/podklad.pmtiles` s podporou Range (stejná výjimka z gzipu jako dnes). (2) Příkaz `petka mapa stahnout`, který podle `uzemi.mapa.max` spustí `pmtiles extract` a výsledek uloží do `DATA_DIR/map/`. (3) Když podklad chybí, neposílat prohlížeči neplatnou adresu: vykreslit body bez podkladu a napsat „Mapový podklad zatím není k dispozici“.
- **Akceptační kritéria (Definition of Done):**
  - [x] Soubor nakopírovaný do datového svazku se na mapě ukáže po restartu webu, bez sestavení obrazu.
  - [x] Bez podkladu zůstanou body i seznam použitelné a konzole prohlížeče je bez chyb.
  - [x] `petka config validate` hlásí skutečný stav podle obou míst.
- **Závislosti:** Žádné

### [ID-011] Odkazy na původní repozitář nahradit nastavením portálu
- **Stav:** Hotovo 22. 12. 2026: odkazy vedou do `portal.repozitar`. Navíc jméno MCP serveru v návodu na `/data` podle domény portálu a příklad obvodu z konfigurace.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/web/templates/data.html`, `src/petka/web/templates/planned.html`, `src/petka/web/templates/usneseni/method.html`, `src/petka/usneseni/jobs.py`, `docs/otevrena-data.md`, `tests/test_konfigurace_sekci.py`
- **Popis problému:** Portál jiného města posílá lidi do repozitáře `xaralis/otevrena-petka`: `data.html` (řádky 22, 58, 85), `planned.html` (řádek 26, výzva k pomoci), `usneseni/method.html` (řádek 22). `jobs.py:373` stejnou adresu zapisuje do každého exportovaného `datapackage.json`. Řádek 22 v `data.html` navíc tvrdí, že historie dat je v gitu, což platí jen pro Pardubice. **Ověřeno spuštěním** u Ústí, Teplic i vzoru bez obvodů.
- **Navrhované řešení:** Všude použít `PORTAL.repozitar`, v `jobs.py` `config.get().portal.repozitar`. Větu o historii v gitu zobrazit jen tam, kde je nastavené `sekce.usneseni.data`. Pro Pardubice doplnit `portal.repozitar` do `config/priklady/pardubice-mo5.yaml`. `docs/otevrena-data.md` zobecnit, protože na něj portál odkazuje.
- **Akceptační kritéria (Definition of Done):**
  - [x] `grep -rn "xaralis" src` nic nenajde.
  - [x] Průchod webem s `usti.yaml` a `teplice.yaml` neobsahuje „xaralis“ (test).
  - [x] `datapackage.json` odkazuje na `portal.repozitar`.
- **Závislosti:** Žádné

### [ID-012] Stránky Soukromí a Přístupnost musí odpovídat skutečnému nasazení
- **Stav:** Hotovo 22. 12. 2026: stránky vycházejí z `.env`, `portal.soukromi` a `portal.pristupnost`. Navíc: Caddy v HTTPS sestavě vedl přístupový log s IP adresami a hledanými výrazy, což stránce odporovalo; log je zrušený a z chyb jsou údaje o návštěvníkovi vynechané. Znění musí před spuštěním schválit provozovatel.
- **Kategorie:** `Docs`
- **Priorita:** `P1 - High`
- **Dotčené soubory:** `src/petka/web/templates/privacy.html`, `src/petka/web/templates/accessibility.html`, `src/petka/config.py`, `config/priklady/usti.yaml`, `docs/NASAZENI.md`
- **Popis problému:** Právní texty jsou převzaté od původního provozovatele. `privacy.html` tvrdí, že se při překročení limitu dotazů drží IP adresa v paměti (žádný takový limit v aplikaci ani v Caddy není), že záznamy chyb jsou „na našem serveru“ a mažou se po 90 dnech (závisí na `SENTRY_DSN`), že vyhledávání běží „na našem serveru v Česku“ (závisí na `EMBED_URL`) a že web nenačítá nic od třetích stran (`/api/docs` načítá `cdn.jsdelivr.net`, viz ID-026). `accessibility.html` tvrdí, že proběhly testy Lighthouse a axe a ruční kontrola k 1. 11. 2026; ty se týkaly původního webu. Při prázdném `portal.kontakt` je na obou stránkách odkaz `mailto:` bez adresy.
- **Navrhované řešení:** Věty podmínit skutečným stavem (`SENTRY_DSN`, `EMBED_URL`, ID-008) a přidat do konfigurace volitelné `portal.soukromi` (umístění serveru, doba uchování chyb, datum platnosti) a `portal.pristupnost` (datum a způsob posouzení). Bez posouzení napsat, že zatím neproběhlo. Kontakt vypsat jen, je-li vyplněný. Znění má před ostrým spuštěním schválit provozovatel.
- **Akceptační kritéria (Definition of Done):**
  - [x] Bez `SENTRY_DSN` a `EMBED_URL` stránka neobsahuje tvrzení o jejich serverech (test).
  - [x] Nové nasazení netvrdí, že proběhl test přístupnosti, dokud to konfigurace neuvede.
  - [x] Prázdný kontakt nevytvoří odkaz `mailto:` (test).
- **Závislosti:** Žádné

## P2 – Medium

### [ID-013] Neukazovat jako aktuální záznamy odebraných a vypnutých zdrojů
- **Stav:** Hotovo 23. 12. 2026: dotazy pro web, RSS, API i MCP berou jen zapnuté zdroje (`zdroje/queries.py`), archiv je na `vse=true`.
- **Kategorie:** `Bug`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/zdroje/queries.py`, `src/petka/zdroje/web.py`, `src/petka/zdroje/obecne.py`, `src/petka/zdroje/jobs.py`, `docs/ZDROJE.md`, `tests/test_zdroje.py`
- **Popis problému:** `queries.hledat()` a `o_ulici()` neberou ohled na konfiguraci. Když správce zdroj smaže nebo vypne, jeho záznamy mají v tabulce `zaznamy` navždy `stav = 'aktivni'`, protože „sejmutý“ stav nastaví jen další stažení. Zůstanou tak na `/novinky`, v RSS, na stránkách ulic a v API. **Ověřeno spuštěním:** záznam zdroje, který v konfiguraci není, se na `/novinky` vypsal s id místo názvu a odkaz „data zdroje“ vrátil 422. V Ústí to nastane po zániku obvodů 30. 4. 2027.
- **Navrhované řešení:** Do dotazů pro web, RSS, API a MCP přidat ve výchozím stavu podmínku na id zdrojů, které jsou v konfiguraci zapnuté. Archiv odebraného zdroje zpřístupnit parametrem `vse=true`; neznámé id v něm nesmí vracet 422, pokud pro něj v databázi záznamy jsou. Záznamy nemazat. Chování popsat v `docs/ZDROJE.md`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Po odebrání nebo vypnutí zdroje zmizí jeho záznamy z `/novinky`, RSS, vlastních sekcí a stránek ulic (test).
  - [x] Přes `/api/v1/zaznamy?vse=true&zdroj=<id>` zůstanou dostupné.
  - [x] Po opětovném zapnutí se záznamy znovu ukážou.
- **Závislosti:** Žádné

### [ID-014] Upozornění v prohlížeči bez názvu „Pětka“
- **Stav:** Hotovo 23. 12. 2026: hlášky jmenují portál podle konfigurace, service worker má neutrální titulek.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/static/sw.js`, `src/petka/web/static/upozorneni.js`, `src/petka/web/templates/ulice/`
- **Popis problému:** `sw.js:6` má výchozí titulek „Otevřená Pětka“. `upozorneni.js:115` radí „Pak Pětku otevřete z plochy“ a řádek 124 píše „Upozornění máte pro Pětku v prohlížeči zakázaná“. Uživatel v Ústí neví, o čem je řeč.
- **Navrhované řešení:** V `upozorneni.js` číst název z atributu `data-portal` prvku na stránce (`SITE_NAME`) a věty upravit, aby název stál v 1. pádě („portál {název}“). V `sw.js` použít neutrální výchozí titulek „Upozornění portálu“.
- **Akceptační kritéria (Definition of Done):**
  - [x] `grep -rn "Pětk" src/petka/web/static/*.js` nic nenajde.
  - [x] S `usti.yaml` obsahují hlášky „Otevřené Ústí“.
- **Závislosti:** Žádné

### [ID-015] Administrace: správné hlášky po vypršení přihlášení a po uložení
- **Stav:** Hotovo 23. 12. 2026: `admin.js` rozlišuje odpovědi serveru, po uložení má nový výchozí text a hlídá odchod s neuloženými změnami. Ověřeno v Playwrightu.
- **Kategorie:** `Admin`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/static/admin.js`, `src/petka/web/templates/admin/config.html`
- **Popis problému:** Skript nečte stav odpovědi. Po vypršení přihlášení vrací server 401 s `{"detail": …}`; `check()` pak ukáže „V pořádku, neuloženo.“ a uložení „Neuloženo: konfigurace má chyby.“ bez jediné chyby. Obě hlášky jsou nepravdivé. Konstanta `original` se po uložení neaktualizuje, takže „Zahodit změny“ vrátí text z doby před uložením. Při zavření stránky s neuloženými změnami se nic nezeptá.
- **Navrhované řešení:** V `post()` rozlišit 401 (hláška „Přihlášení vypršelo, přihlaste se v nové záložce, text zůstane zde“), 403, 422 a 5xx. `original` změnit na proměnnou a po uložení ji nastavit na uložený text; doplnit nový řádek do historie. Při neuložených změnách použít `beforeunload`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Po smazání cookie ukáže kontrola i uložení hlášku o vypršení a text v editoru zůstane.
  - [x] „Zahodit změny“ po uložení vrátí poslední uloženou verzi.
  - [x] Chování ověřuje test v Playwrightu nebo popsaný ruční postup.
- **Závislosti:** Žádné

### [ID-016] Administrace: zabránit přepsání cizí změny
- **Stav:** Hotovo 23. 12. 2026: uložení posílá otisk otevřené verze; při neshodě 409 s rozdílem, zápis je pod zámkem souboru. Přepsat jde jen verzi, kterou správce viděl.
- **Kategorie:** `Admin`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/admin.py`, `src/petka/web/static/admin.js`, `src/petka/web/templates/admin/config.html`, `tests/test_admin.py`
- **Popis problému:** `save()` přepíše soubor bez kontroly, zda se od otevření editoru nezměnil. Druhý správce nebo úprava přímo na serveru se tak ztratí z aktivní konfigurace (zůstane jen v historii) a nikdo se to nedozví.
- **Navrhované řešení:** Stránka dostane sha256 načteného souboru a pošle ho při uložení. Při neshodě vrátit 409 s aktuálním textem; editor nabídne zobrazit rozdíl, načíst novou verzi nebo přepsat. Porovnání a zápis chránit zámkem souboru.
- **Akceptační kritéria (Definition of Done):**
  - [x] Uložení nad změněným souborem vrátí 409 a soubor se nezmění (test).
  - [x] Výslovné přepsání funguje a předchozí verze je v historii.
- **Závislosti:** Vyžaduje dokončení ID-015

### [ID-017] Použít novou konfiguraci bez příkazové řádky
- **Stav:** Hotovo 23. 12. 2026: jinak než v návrhu: proces se nahradí sám sebou (`os.execv`, `src/petka/prevzeti.py`) místo ukončení a restartu Dockerem. Funguje tak i bez Dockeru a nepotřebuje `ADMIN_RESTART`. Plánovač nečeká na dlouhé úlohy: převezme je do nového procesu. Nová konfigurace se nejdřív zkusí spustit stranou.
- **Kategorie:** `Admin`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/admin.py`, `src/petka/beh/scheduler.py`, `src/petka/web/templates/admin/config.html`, `src/petka/web/static/admin.js`, `docs/PROVOZ.md`
- **Popis problému:** Konfigurace se čte jednou při startu (`config.get()` s `lru_cache`). Po uložení je nutné na serveru spustit `docker compose restart web scheduler`. Kdo má jen `/admin`, změnu nikdy neuvidí a stránka mu neukáže, že běží starší verze.
- **Navrhované řešení:** (1) Na `/admin` ukázat, zda se liší otisk běžící konfigurace a souboru. (2) Tlačítko „Použít změny“: web soubor ještě jednou ověří, odpoví a ukončí se signálem SIGTERM; `restart: unless-stopped` ho spustí znovu. Zapnout jen s proměnnou `ADMIN_RESTART=1`, kterou nastaví `docker-compose.yml`. (3) Plánovač každou minutu porovná otisk souboru; při platné změně nechá doběhnout úlohy a ukončí se stejně. Při neplatném souboru běží dál se starou konfigurací a zapíše varování.
- **Akceptační kritéria (Definition of Done):**
  - [x] V compose se změna názvu portálu po kliknutí projeví na webu bez příkazu na serveru.
  - [x] Plánovač načte nový rozvrh sám, běžící úlohu nepřeruší.
  - [x] Neplatný soubor web ani plánovač neshodí (test).
- **Závislosti:** Vyžaduje dokončení ID-015

### [ID-018] Administrace: přehled a ruční spuštění úloh
- **Stav:** Hotovo 23. 12. 2026: stránka `/admin/ulohy`, tabulka `beh_pozadavky`, uvolnění odložených dokumentů. Požadavek starší než hodina propadne.
- **Kategorie:** `Admin`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/admin.py`, `src/petka/web/templates/admin/` (nová šablona), `src/petka/beh/scheduler.py`, `src/petka/beh/ulohy.py`, `migrations/` (nový soubor), `src/petka/usneseni/jobs.py`
- **Popis problému:** Tabulka `beh` obsahuje výsledek každé úlohy, souhrn, chyby i položky pro člověka, ale `/admin` ukazuje jen poslední běh zdrojů. Stav úloh správce zjistí jen dotazem do databáze (`docs/NASAZENI.md`, krok 8), spuštění jen přes `docker compose exec`. Dokumenty usnesení odložené po opakovaném selhání jsou v `attempts.json` ve svazku a uvolní je jen ruční úprava souboru.
- **Navrhované řešení:** Stránka `/admin/ulohy`: rozvrh, příští běh, poslední výsledek, chyby a položky pro člověka. Tlačítko „Spustit teď“ zapíše řádek do nové tabulky `beh_pozadavky`; plánovač ho nejpozději do minuty převezme a dodrží pravidlo, že se běžící úloha nespouští podruhé. Seznam odložených dokumentů s tlačítkem „Zkusit znovu“.
- **Akceptační kritéria (Definition of Done):**
  - [x] Stránka ukazuje všechny úlohy z `petka scheduler --plan` s posledním během.
  - [x] Požadavek z webu plánovač spustí právě jednou (test).
  - [x] Odložený dokument jde uvolnit bez přístupu k souborům.
- **Závislosti:** Vyžaduje dokončení ID-008

### [ID-019] Ruční seznam otevíracích dob místo Pardubic podle konfigurace
- **Stav:** Hotovo 23. 12. 2026: klíč `sekce.mista.hodiny`; bez něj se zdroj přeskočí. Popis v `docs/mista.md`.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/mista/doplnky.py`, `src/petka/config.py`, `config/priklady/pardubice-mo5.yaml`, `docs/mista.md`, `tests/test_mista_doplnky.py`
- **Popis problému:** Konstanta `LIST` ukazuje napevno na `data/mista/hodiny.json`, kde jsou úřady Pardubic. Úloha `mista-doplnky` ho čte v každém městě, nic nepřiřadí a ve výsledku vypíše cizí id jako `unknown_ids`. Jiné město vlastní seznam zadat nemůže.
- **Navrhované řešení:** Cestu brát ze `sekce.mista.hodiny` (relativně ke kořeni repozitáře nebo ke složce konfigurace). Bez ní `run_mesto()` vrátí prázdný výsledek. Pardubicím klíč doplnit do konfigurace, stejně jako u `sekce.usneseni.clenove`.
- **Akceptační kritéria (Definition of Done):**
  - [x] S `usti.yaml` se soubor z `data/mista` nečte a výsledek nemá `unknown_ids` (test).
  - [x] Vlastní seznam vedle `portal.yaml` funguje a je popsaný v `docs/mista.md`.
- **Závislosti:** Žádné

### [ID-020] Chybějící konfigurace nesmí spustit portál Pardubic
- **Stav:** Hotovo 23. 12. 2026: bez konfigurace nic nenastartuje a vypíše se, co zkopírovat. Nenastavené proměnné vypíše `petka config validate` i editor. `config validate <soubor>` a `mesto` fungují i bez vlastní konfigurace.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/config.py`, `src/petka/cli.py`, `README.md`, `tests/test_config.py`
- **Popis problému:** Bez `PETKA_CONFIG` a bez `config/portal.yaml` použije `path()` tiše `config/priklady/pardubice-mo5.yaml`. Kdo proměnnou zapomene, provozuje „Otevřenou Pětku“. Když `PETKA_CONFIG` míří na neexistující soubor, vypíše se neošetřený traceback `FileNotFoundError` (**ověřeno spuštěním**). `_expand()` navíc nedefinovanou `${PROMENNA}` nahradí prázdným textem bez varování, takže zdroj dostane prázdný klíč a selže až při stahování.
- **Navrhované řešení:** Pardubický vzor z `DEFAULT_PATHS` odebrat; testy si ho nastavují samy v `conftest.py`. Chybějící soubor převést na `ConfigError` s návodem, co zkopírovat a kam. `petka config validate` a kontrola v administraci mají vypsat názvy nedefinovaných proměnných (nikdy hodnoty).
- **Akceptační kritéria (Definition of Done):**
  - [x] Bez konfigurace skončí `petka serve` srozumitelnou větou a nenulovým kódem.
  - [x] Nedefinovaná `${X}` se objeví jako varování s cestou v konfiguraci (test).
  - [x] Sada testů projde beze změny chování.
- **Závislosti:** Žádné

### [ID-021] Rozpočet libovolné obce z Monitoru státní pokladny
- **Stav:** Hotovo 23. 12. 2026: adaptér `monitor` čte otevřená data výkazu FIN 2-12 M podle IČO obce, `gordic` zůstal Pardubicím. Součty Ústí 2018–2026 sedí s Monitorem na haléř.
- **Kategorie:** `Improvement`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/rozpocet/source.py`, `src/petka/rozpocet/jobs.py`, `src/petka/rozpocet/web.py`, `src/petka/rozpocet/section.py`, `src/petka/rozpocet/names.py`, `src/petka/web/templates/rozpocet/`, `src/petka/config.py`, `docs/rozpocet-reserse.md`
- **Popis problému:** Sekce umí jen rozklikávací rozpočet Pardubic: `BASE`, `UNITS` a `NAMES` v `source.py`, ruční konstanty `FROM_CITY`, `CHANGES` a `MARKS` ve `web.py`, texty a odkazy v `prehled.html`, `jak.html`, `oblasti.html`, `faktury.html`, `_layout.html`. Stránky jsou jen náhledem za `ROZPOCET_NAHLED_TOKEN`, veřejná adresa ukazuje „připravujeme“. V ostatních vzorech je sekce vypnutá, i když rozpočet patří k základním informacím o městě.
- **Navrhované řešení:** Rozhraní adaptéru se dvěma implementacemi, `gordic` (dnešní kód) a `monitor` (Monitor státní pokladny podle `uzemi.obec.ico` a `obvody[].ico`), volba v `sekce.rozpocet.adapter`. Nejdřív ověřit, která data Monitor nabízí ke stažení, a zapsat to do dokumentace; počítat jen s oddíly, paragrafy a položkami, bez faktur. Pardubické konstanty přesunout do konfigurace nebo dat. Stránky vydat na `/finance/rozpocet` a části bez dat skrýt.
- **Akceptační kritéria (Definition of Done):**
  - [x] `petka rozpocet-update` s konfigurací Ústí uloží nejméně tři roky a součty sedí s Monitorem (test na uloženém vzorku).
  - [x] `/finance/rozpocet` u Ústí ukazuje rozpočet bez zmínky o Pardubicích.
  - [x] Pardubice s adaptérem `gordic` projdou stávajícími testy.
- **Závislosti:** Žádné

### [ID-022] Pardubická data a mapu vyjmout z obrazu
- **Stav:** Hotovo 23. 12. 2026: data jsou v `priklady/pardubice/`, výchozí obraz je neobsahuje (aplikace 14 MB místo 116 MB). Oba obrazy sestavené a spuštěné s prázdnou databází. Historie gitu beze změny.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `Dockerfile`, `.dockerignore`, `data/`, `src/petka/web/static/map/pardubice.pmtiles`, `src/petka/usneseni/store.py`, `src/petka/uredni_deska/cards.py`, `tests/`
- **Popis problému:** `COPY data ./data` přidá do každého obrazu 93 MB, z toho 60 MB `data/usneseni` a 33 MB `data/uredni_deska`. Používá je jen konfigurace s klíči `sekce.usneseni.data` a `sekce.uredni-deska.karty`, tedy Pardubice. Dalších 10 MB je mapa Pardubic ve `static/`, kterou web navíc každému městu vydává. Část testů data používá jako vzorek.
- **Navrhované řešení:** Data přesunout do `priklady/pardubice/` a do obrazu je kopírovat jen s argumentem sestavení (`--build-arg DATA=priklady/pardubice`), výchozí obraz bez nich. Obecné soubory, například `data/rozpocet/ciselnik.json`, ponechat. Cesty v testech a v `pardubice-mo5.yaml` upravit. Licenci `data/LICENSE.md` přesunout s daty. Historii gitu nepřepisovat bez souhlasu vlastníka repozitáře.
- **Akceptační kritéria (Definition of Done):**
  - [x] Výchozí obraz neobsahuje pardubická usnesení, karty ani mapu a je nejméně o 90 MB menší.
  - [x] Sestavení s argumentem dá funkční portál Pardubic.
  - [x] Všechny testy projdou.
- **Závislosti:** Vyžaduje dokončení ID-010 a ID-019

### [ID-023] Rychlá a pravdivá kontrola zdraví při výpadku databáze
- **Stav:** Hotovo 23. 12. 2026: pool čeká 5 s, `/healthz` 2 s, výpadek je stránka 503. Healthcheck webu je `/healthz`, plánovače `petka zdravi`. Ověřeno zastavením a spuštěním databáze za běhu.
- **Kategorie:** `Bug`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/db.py`, `src/petka/web/app.py`, `docker-compose.yml`, `docs/NASAZENI.md`
- **Popis problému:** **Ověřeno spuštěním:** s nedostupnou databází odpoví `/healthz` až po 30 s chybou 500, což je výchozí čekání `ConnectionPool`. Stejně dlouho drží vlákno každá stránka, takže při výpadku se web rychle zahltí. Healthcheck v `docker-compose.yml` se ptá na `/robots.txt`, která databázi nepoužívá, a hlásí „healthy“ i bez ní. Plánovač healthcheck nemá.
- **Navrhované řešení:** Poolu nastavit `timeout` 5 s. `/healthz` má databázi zkusit nejvýš 2 s a vrátit 503 s `{"ok": false}`. Healthcheck webu přepnout na `/healthz`, plánovači přidat kontrolu, že hlídač zapsal běh v posledních 20 minutách. Chybu připojení zobrazit jako stránku 503 „Data teď nejsou dostupná“.
- **Akceptační kritéria (Definition of Done):**
  - [x] Bez databáze odpoví `/healthz` do 3 s kódem 503 (test).
  - [x] Po zastavení služby `db` ukáže `docker compose ps` web jako `unhealthy`.
  - [x] Po návratu databáze se web vzpamatuje bez restartu.
- **Závislosti:** Žádné

### [ID-024] Přepsat README podle skutečného stavu
- **Stav:** Hotovo 23. 12. 2026: nové README, `docs/PRIKAZY.md` se vytváří z kódu (`scripts/prikazy.py`), odkazy a přehled příkazů hlídá `tests/test_dokumentace.py`. Postup místního běhu ověřen na čistém klonu.
- **Kategorie:** `Docs`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `README.md`, `docs/UPSTREAM-README.md`, `docs/NASAZENI.md`
- **Popis problému:** README uvádí „Stav: začátek vývoje“ a „Kód je zatím převzatý“, ačkoli portál běží na konfiguraci. Popisuje se jen jako web Ústí, slibuje rozpočet a smlouvy, které zatím nejsou, chybí popis architektury a technologií a příkazy odkazuje do původního README s pardubickými sekcemi, z nichž část už v kódu není (podněty, parkování, knihovna, čištění).
- **Navrhované řešení:** Nové README: účel, co funguje a co ne (tabulka sekcí), architektura (web, plánovač, databáze, zdroje, AI) s jednoduchým schématem, technologie, rychlý start, místní vývoj a testy (včetně rozšíření databáze), odkazy na dokumentaci podle role (správce, vývojář), původ a licence. Přehled příkazů vytvořit z `petka --help` do `docs/PRIKAZY.md`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Postup místního spuštění z README projde na čistém stroji krok za krokem.
  - [x] README neslibuje sekce, které aplikace nemá.
  - [x] Všechny odkazy vedou na existující soubory.
- **Závislosti:** Vyžaduje dokončení ID-002

### [ID-025] Doplnit všechny proměnné prostředí do dokumentace a .env.example
- **Stav:** Hotovo 23. 12. 2026: úplná tabulka v `docs/NASAZENI.md`, úplnost i `.env.example` hlídá test.
- **Kategorie:** `Docs`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `.env.example`, `docs/NASAZENI.md`, `tests/test_deploy.py`
- **Popis problému:** V `docs/` ani v README nejsou `PUBLIC_URL`, `DATABASE_URL`, `DATA_DIR`, `CONFIG_HISTORY`, `APP_VERSION`, `SENTRY_ENVIRONMENT`, `VAPID_SUBJECT`, `EMBED_QUERY_TIMEOUT`, `DESKA_WORK`, `ROZPOCET_NAHLED_TOKEN` a `LLM_CLI_MODEL`. `OVERPASS_URL` je jen v původním README. V `.env.example` dále chybí `LLM_DESKA_MODEL`, `LLM_REVIEW_MODEL`, `LLM_PDF`, `LLM_PDF_STRAN`, `LLM_REASONING` a `LLM_POPIS`. Nejdůležitější je `PUBLIC_URL`: přebije `portal.url` a ovlivní odkazy i psaní karet.
- **Navrhované řešení:** Do `docs/NASAZENI.md` přidat úplnou tabulku (název, výchozí hodnota, k čemu, kdo ji nastavuje) a do `.env.example` ty, které má smysl měnit. Přidat test, který v `src/` najde názvy čtené přes `os.environ` a porovná je s dokumentací.
- **Akceptační kritéria (Definition of Done):**
  - [x] Každá proměnná čtená v `src/` je v dokumentaci; hlídá to test.
  - [x] `.env.example` neobsahuje proměnnou, kterou nic nečte.
- **Závislosti:** Žádné

### [ID-026] Dokumentace API bez knihoven z cizí CDN
- **Stav:** Hotovo 23. 12. 2026: Swagger UI 5.36.0 je ve `static/swagger/`, stránka nemá vložený skript.
- **Kategorie:** `Improvement`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/app.py`, `src/petka/web/static/`
- **Popis problému:** `/api/docs` používá výchozí Swagger UI z FastAPI, které načítá skript a styl z `cdn.jsdelivr.net` a ikonu z `fastapi.tiangolo.com`. Prohlížeč návštěvníka tak kontaktuje třetí strany, což odporuje stránce Soukromí, a bude to bránit přísné CSP.
- **Navrhované řešení:** Soubory `swagger-ui-bundle.js` a `swagger-ui.css` uložit do `static/swagger/` s licencí. Nastavit `docs_url=None` a přidat vlastní routu s `get_swagger_ui_html(swagger_js_url=…, swagger_css_url=…, swagger_favicon_url=…)`.
- **Akceptační kritéria (Definition of Done):**
  - [x] `/api/docs` funguje a neudělá žádný požadavek mimo doménu portálu (kontrola v Playwrightu).
- **Závislosti:** Žádné

### [ID-027] Bezpečnostní hlavičky odpovědí
- **Stav:** Hotovo 23. 12. 2026: middleware v `app.py`, i na chybových stránkách. Rovnou ostrá CSP: průchod 105 stránkami obou portálů v prohlížeči nehlásil porušení a mapy fungují. Vložené styly jsou povolené (kreslí se jimi grafy).
- **Kategorie:** `Security`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/app.py`, `src/petka/web/templates/`, `deploy/compose/Caddyfile`, `tests/test_sections.py`
- **Popis problému:** Odpovědi nemají `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy` ani zákaz vložení do rámce, a to ani na `/admin`. **Ověřeno spuštěním:** za Caddy přibude jen `Strict-Transport-Security`. Portál zobrazuje texty z cizích zdrojů a z jazykového modelu, takže CSP je důležitá druhá pojistka k ID-006.
- **Navrhované řešení:** Middleware s `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `frame-ancestors 'none'` a CSP `default-src 'self'` s výjimkami pro MapLibre (`worker-src blob:`, `img-src 'self' data: blob:`) a adresy obrázků, které web skutečně používá. Skripty vložené v šablonách přesunout do souborů nebo jim dát nonce. Začít v režimu `Report-Only` a po průchodu webem zapnout ostře.
- **Akceptační kritéria (Definition of Done):**
  - [x] Hlavičky má každá stránka HTML včetně chybových a `/admin` (test).
  - [x] Průchod webem v prohlížeči nehlásí porušení CSP a mapy fungují.
- **Závislosti:** Vyžaduje dokončení ID-026

### [ID-028] Manifest aplikace a security.txt podle konfigurace
- **Stav:** Hotovo 23. 12. 2026: barvy manifestu z konfigurace, `security.txt` platí vždy 11 měsíců a bez kontaktu vrací 404.
- **Kategorie:** `Bug`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/web/app.py`, `tests/test_konfigurace_sekci.py`
- **Popis problému:** V `manifest()` je `"background_color"` a `"theme_color"` omylem na konci řádku s komentářem, takže se neodešlou (**ověřeno spuštěním**); navíc je tam pardubická červená `#de091c`. `/.well-known/security.txt` vrací při prázdném kontaktu `Contact: mailto:` bez adresy a má napevno `Expires: 2027-11-01`, po tomto datu bude neplatný pro všechna města.
- **Navrhované řešení:** Barvy vrátit do slovníku a vzít z `portal.znacka.barva`. `Expires` počítat jako dnešek plus 11 měsíců. Bez `portal.kontakt` vrátit u `security.txt` 404, případně jako kontakt uvést `{repozitar}/issues/new`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Manifest obsahuje obě barvy a `theme_color` odpovídá konfiguraci (test).
  - [x] `security.txt` nemá nikdy prázdný kontakt ani prošlé datum (test).
- **Závislosti:** Žádné

### [ID-029] Počítat spotřebu tokenů i u Claude API
- **Stav:** Hotovo 23. 12. 2026: tokeny se počítají i u Claude API, včetně odmítnutých a neplatných odpovědí (platí se taky). Souhrn je v běhu každé úlohy.
- **Kategorie:** `Bug`
- **Priorita:** `P2 - Medium`
- **Dotčené soubory:** `src/petka/llm.py`, `tests/test_llm.py`
- **Popis problému:** `_add_usage()` volají `ClaudeCLI` a `OpenAICompatible`, `AnthropicAPI` ne. Výchozí a nejčastější způsob provozu tak u karet uloží `usage` s nulami a `petka model` počet tokenů nevypíše. Správce nevidí, za co platí.
- **Navrhované řešení:** V `AnthropicAPI._call()` po dokončení zprávy předat `msg.usage` (vstup, výstup, případně mezipaměť) do `_add_usage()`. Započítat i opakovaná volání po chybě. Souhrn tokenů přidat do souhrnu běhu úloh `update` a `deska-karty`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Test s podvrženým klientem ověří nenulovou spotřebu.
  - [x] Souhrn úlohy v tabulce `beh` obsahuje počet tokenů.
- **Závislosti:** Žádné

## P3 – Low

### [ID-030] Odstranit mrtvý kód podnětů (Dej Tip) a blokového čištění
- **Stav:** Hotovo 23. 12. 2026: pryč jsou podněty a čištění ve skriptech map, prázdné klíče v `ulice/web.py` a 188 nepoužitých stylů (148 → 118 kB). `cleaning()` je `useky()`. Mapy na úvodu, u ulice a v uzavírkách prošly v prohlížeči bez chyb.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/web/static/petkamap.js`, `src/petka/web/static/ulice.js`, `src/petka/web/static/aktualne.js`, `src/petka/web/static/maptip.js`, `src/petka/web/static/style.css`, `src/petka/ulice/web.py`
- **Popis problému:** Sekce podnětů a čištění v kódu nejsou, ale jejich zobrazení zůstalo. `ulice/web.py` posílá natvrdo prázdné `lines`, `reports`, `cleaning` a `anchors` (řádky 144 a 210–211). `petkamap.js` má funkce `reports()` a `reportCard()` a adresu `https://amg.dejtip.eu/pardubice/?id=`. Skripty a styly pro ně každý návštěvník stahuje zbytečně.
- **Navrhované řešení:** Odstranit `reports`, `reportCard`, `DETAIL` a větve, které je používají v `ulice.js` a `aktualne.js`, spolu s prázdnými klíči v `ulice/web.py` a nepoužitými pravidly ve `style.css`. Funkci `cleaning()` **ponechat**, používá ji `uzavirky.js` pro skutečná data; přejmenovat ji na `useky()`.
- **Akceptační kritéria (Definition of Done):**
  - [x] `grep -rn "dejtip" src` nic nenajde.
  - [x] Mapa na úvodu, na stránce ulice a v uzavírkách funguje beze změny (kontrola v prohlížeči, konzole bez chyb).
- **Závislosti:** Žádné

### [ID-031] Zrušit tabulky odstraněných sekcí
- **Stav:** Hotovo 23. 12. 2026: migrace `033_bez_zrusenych_sekci.sql`; neprázdnou tabulku nechá a napíše upozornění.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `migrations/` (nový soubor), `migrations/009_podnety.sql`, `migrations/011_cisteni.sql`, `migrations/021_parkovani.sql`
- **Popis problému:** Kód nikde nepoužívá 12 tabulek: `citizen_reports`, `citizen_report_obvody`, `citizen_report_photos`, `citizen_report_statuses`, `cleaning_dates`, `cleaning_places`, `cleaning_sources`, `parkovani_builds`, `parkovani_history`, `parkovani_lots`, `parkovani_now` a `parkovani_state`. Zakládají se v každé nové databázi.
- **Navrhované řešení:** Přidat migraci, která každou z nich zruší, jen pokud je prázdná (`DO $$ … $$` s kontrolou počtu řádků), aby se nesmazala data původního portálu. Staré migrace neměnit, jsou zapsané v `schema_migrations`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Nová databáze tabulky po migraci nemá.
  - [x] Neprázdná tabulka zůstane a migrace vypíše upozornění (test).
- **Závislosti:** Žádné

### [ID-032] Odstranit nepoužité závislosti a funkce a zapnout lint v CI
- **Stav:** Hotovo 23. 12. 2026: pryč `olefile`, `icalendar` a nepoužité funkce; `ruff check` běží v CI před testy.
- **Kategorie:** `Improvement`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `pyproject.toml`, `uv.lock`, `.github/workflows/docker.yml`, `src/petka/usneseni/queries.py`, `src/petka/usneseni/mcp_tools.py`, `src/petka/uredni_deska/mcp_tools.py`, `src/petka/rozpocet/source.py`, `src/petka/spolecne/slova.py`, `src/petka/ulice/queries.py`, `src/petka/ulice/feed.py`, `src/petka/zdroje/model.py`
- **Popis problému:** `olefile` a vývojová závislost `icalendar` se nikde neimportují. Nepoužité jsou `queries.latest_meetings`, obě funkce `register()` v `mcp_tools.py`, `source.page_url`, `slova.nbdm`, `ulice.queries.SIDE_SHORT`, `zdroje.model.FORMATY`, dva importy v `ulice/queries.py` a proměnné `ys` v `rozpocet/web.py:257` a `page` v `ulice/feed.py:80`. `requests` používá `ulice/push.py`, ale v závislostech přímo není. Projekt nemá nastavený lint.
- **Navrhované řešení:** Uvedené odstranit, `requests` přidat mezi přímé závislosti. Do `pyproject.toml` přidat `[tool.ruff]` s pravidly `E9`, `F` a `B` a do workflow krok `ruff check`. Pozor: `agent_prepare_*` a `agent_accept_*` v `pipeline.py` a `improve` a `rescore` v `digest.py` se volají přes `getattr`, ty **ponechat**.
- **Akceptační kritéria (Definition of Done):**
  - [x] `uv sync` a všechny testy projdou bez odstraněných balíků.
  - [x] `ruff check` projde v CI.
- **Závislosti:** Vyžaduje dokončení ID-002

### [ID-033] Neutrální názvy místo mo5 v API, databázi a MCP
- **Stav:** Hotovo 23. 12. 2026: `vlastni`, `jen_jednotka`, `posted_vlastni`…; starý parametr i pole v API dál fungují a jsou označené jako dřívější.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/uredni_deska/queries.py`, `src/petka/uredni_deska/web.py`, `src/petka/uredni_deska/source.py`, `src/petka/uredni_deska/jobs.py`, `src/petka/uredni_deska/measures.py`, `src/petka/uredni_deska/digest.py`, `src/petka/uredni_deska/mcp_tools.py`, `src/petka/ulice/queries.py`, `src/petka/ulice/web.py`, `src/petka/rozpocet/cli.py`, `src/petka/web/templates/home.html`, `src/petka/web/templates/uredni_deska/home.html`, `migrations/` (nový soubor)
- **Popis problému:** Sloupec `notices.is_mo5`, parametr API `?mo5=`, pole exportu `is_mo5`, `posted_mo5` a `removed_mo5`, parametr MCP `jen_mo5` a nápovědy příkazů „MO V“ znamenají „týká se jednotky tohoto webu“. V jiném městě jsou nesrozumitelné a jde o veřejné rozhraní.
- **Navrhované řešení:** Sloupec přejmenovat na `vlastni`, parametr API na `jen_jednotka`, v MCP stejně. Parametr `mo5` a pole `is_mo5` ponechat v API jako zastaralé (v OpenAPI `deprecated`), dokud je používají klienti. Karty na disku mají v `source` klíč `mo5`; při čtení přijímat oba názvy.
- **Akceptační kritéria (Definition of Done):**
  - [x] Nové názvy jsou v API, exportu, MCP i dokumentaci; starý parametr vrací stejné výsledky (test).
  - [x] Migrace zachová data a existující karty se načtou.
- **Závislosti:** Vyžaduje dokončení ID-003

### [ID-034] Název projektu, příkazu a komentáře bez Pětky
- **Stav:** Hotovo 23. 12. 2026: projekt `otevrene-mesto`, příkazy `otevrene-mesto`, `petka` i `usneseni`, jednotný User-Agent. Proč balíček zůstává `petka`: ADR 0005.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `pyproject.toml`, `uv.lock`, `Dockerfile`, `src/petka/cli.py`, `src/petka/usneseni/scrape.py`, `src/petka/web/static/style.css`, `deploy/`
- **Popis problému:** Projekt se jmenuje `otevrena-petka` s popisem o Pardubicích V. Příkaz má dvě jména (`usneseni` a `petka`), nápověda se hlásí jako `usneseni` a Dockerfile a manifesty volají `usneseni`. Cizím webům se sběr usnesení představuje jako `otevrena-petka`, zatímco obecné zdroje jako `otevrena-data-portal`.
- **Navrhované řešení:** Projekt přejmenovat na `otevrene-mesto`, přidat stejnojmenný příkaz a `petka` i `usneseni` ponechat jako aliasy. V nápovědě uvádět nový název. Jednu konstantu `USER_AGENT` použít ve všech sběračích. Python balík `petka` nepřejmenovávat, přínos neodpovídá rozsahu změn; důvod zapsat do ADR.
- **Akceptační kritéria (Definition of Done):**
  - [x] Nový i oba staré příkazy fungují; `uv.lock` je aktuální.
  - [x] Všechny sběrače posílají stejný User-Agent s adresou portálu (test).
- **Závislosti:** Žádné

### [ID-035] Oddělit dokumenty původního projektu od platných
- **Stav:** Hotovo 23. 12. 2026: rozcestník `docs/README.md`, zastaralé v `docs/archiv/`, slovník a přehled zdrojů přepsané obecně, úlohy v `docs/PROVOZ.md`. Odkazy v dokumentaci i v kódu a úplnost rozcestníku hlídá test. `ZDROJE-USTI.md` zůstává jako zdroje první instance.
- **Kategorie:** `Docs`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `docs/DATA-SOURCES.md`, `docs/ROADMAP.md`, `docs/dejtip.md`, `docs/parkovani.md`, `docs/jak-funguje-petka.html`, `docs/agent-backfill.md`, `docs/deska-pilot.md`, `docs/brand/`, `docs/deska-faze2/`, `docs/PROMPT-ANALYZA-USTI.md`, `GLOSSARY.md`, `tests/test_deploy.py`
- **Popis problému:** Platné a zastaralé dokumenty jsou ve stejné složce. `dejtip.md` a `parkovani.md` popisují odstraněné sekce, `DATA-SOURCES.md` a `GLOSSARY.md` jen Pardubice, `ROADMAP.md` je sám označený jako nahrazený, `docs/brand` jsou skici loga Pětky. Další agent nebo správce z nich snadno vyvodí nepravdu.
- **Navrhované řešení:** Vytvořit `docs/README.md` s rozcestníkem platných dokumentů. Zastaralé přesunout do `docs/archiv/` s jednou větou nahoře, proč už neplatí. Slovník zobecnit (obvod, jednotka, orgán, zdroj, záznam, karta). Tabulku úloh přesunout z `DATA-SOURCES.md` do `docs/PROVOZ.md` a upravit `tests/test_deploy.py`, který ji čte. Opravit odkazy v komentářích kódu.
- **Akceptační kritéria (Definition of Done):**
  - [x] Každý soubor přímo v `docs/` platí pro obecný portál a je v rozcestníku.
  - [x] Žádný odkaz v dokumentaci ani v komentářích kódu nevede na neexistující soubor.
  - [x] `tests/test_deploy.py` projde.
- **Závislosti:** Vyžaduje dokončení ID-024

### [ID-036] Zobecnit nebo odstranit manifesty Kubernetes
- **Stav:** Hotovo 23. 12. 2026: vlastník rozhodl manifesty odstranit. Zůstává `deploy/compose/`; s manifesty zmizel i `deska-sync.sh`, `deska-receive` a `--jen-zdroje`. Tabulku úloh v `docs/PROVOZ.md` test porovnává s kódem.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `deploy/cronjobs.yaml`, `deploy/kustomization.yaml`, `deploy/zdroje.yaml`, `scripts/deska-sync.sh`, `docs/PROVOZ.md`, `tests/test_deploy.py`
- **Popis problému:** `deploy/` obsahuje jen CronJoby a plánovač zdrojů. Web, databáze, inicializace a ingress jsou v cizím soukromém repozitáři, na který odkazují komentáře. Kdo zvolí Kubernetes, web podle nich nespustí. Rozvrhy jsou napevno, takže klíč `ulohy:` v konfiguraci na ně nemá vliv. `deska-sync.sh` má napevno namespace `otevrena-petka`.
- **Navrhované řešení:** Rozhodnout s vlastníkem. Doporučení: CronJoby zrušit a nahradit Deploymentem s `petka scheduler` stejně jako v compose, přidat Deployment webu s initContainerem `bootstrap`, Service, PVC a vzor Ingressu. Pokud Kubernetes nikdo nepotřebuje, složku odstranit (kromě `deploy/compose/`) spolu s kapitolou v `PROVOZ.md`.
- **Akceptační kritéria (Definition of Done):**
  - [x] Buď projde `kubectl kustomize deploy` a portál naběhne v kindu, nebo v repozitáři a dokumentaci nezůstane zmínka o manifestech.
  - [x] Test `tests/test_deploy.py` odpovídá zvolené variantě.
- **Závislosti:** Žádné

### [ID-037] Srozumitelné chybové stránky i pro 401, 403, 409, 422 a 503
- **Stav:** Hotovo 23. 12. 2026: stránka s vysvětlením pro všechny chybové kódy, API dál vrací JSON.
- **Kategorie:** `Improvement`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/web/app.py`, `src/petka/web/templates/error.html`, `tests/test_sections.py`
- **Popis problému:** `http_error()` vykreslí stránku jen pro 404 a 500, ostatní chyby dostane člověk jako JSON. **Ověřeno spuštěním:** `/novinky?obvod=xx` ukáže v prohlížeči `{"detail":"Neznámý obvod: xx…"}`. Stejně dopadnou chyby redakce a chyby validace FastAPI, pro které není žádný obslužný kód.
- **Navrhované řešení:** Pro cesty mimo `/api/`, `/admin/api/` a `/mcp` vracet vždy `error.html` s textem z `detail`. Přidat obsluhu `RequestValidationError` a texty pro uvedené kódy.
- **Akceptační kritéria (Definition of Done):**
  - [x] Stránka s neplatným parametrem vrátí HTML s vysvětlením a správným kódem (test).
  - [x] API dál vrací JSON.
- **Závislosti:** Žádné

### [ID-038] Datový katalog bez odkazů na neexistující soubory
- **Stav:** Hotovo 23. 12. 2026: `/data` ukazuje jen soubory, které opravdu jsou, s velikostí; jinak „Data připravujeme“.
- **Kategorie:** `Bug`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/web/templates/data.html`, `src/petka/usneseni/section.py`, `src/petka/usneseni/web.py`
- **Popis problému:** `/data` nabízí stažení souborů usnesení (`meetings`, `resolutions`, `votes`, `ballots` v CSV a JSON), i když je úloha `export` ještě nevytvořila. **Ověřeno spuštěním:** nad prázdnou databází vracejí 404 a `/api/v1/mista` 503. Nové město tak má po spuštění na stránce nefunkční odkazy; města jen s usneseními budou mít soubory hlasování vždy prázdné.
- **Navrhované řešení:** V `catalog()` sekce předat existenci, velikost a datum souborů. Bez nich napsat „Data připravujeme, první soubory vzniknou po prvním zpracování“. Hlasování nabídnout jen tehdy, když v databázi nějaké je.
- **Akceptační kritéria (Definition of Done):**
  - [x] Nad prázdnou databází nevede z `/data` žádný odkaz na 404 (test).
  - [x] Po exportu se odkazy objeví s velikostí a datem.
- **Závislosti:** Žádné

### [ID-039] Roky ve filtru usnesení podle dat, ne od roku 2018
- **Stav:** Hotovo 23. 12. 2026: roky podle prvního a posledního jednání.
- **Kategorie:** `Fork-Cleanup`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/usneseni/web.py`, `src/petka/usneseni/queries.py`
- **Popis problému:** Na řádcích 51 a 76 je `range(2018, …)`, tedy první rok dat Pardubic V. Ústí má v konfiguraci `sekce.usneseni.od: 2022-10-01`, takže filtr nabízí čtyři prázdné roky. Město se staršími daty by naopak starší roky vybrat nemohlo.
- **Navrhované řešení:** Do `queries.stats()` přidat datum prvního jednání a roky počítat od něj; bez dat nabídnout jen letošní rok.
- **Akceptační kritéria (Definition of Done):**
  - [x] Filtr obsahuje jen roky mezi prvním a posledním jednáním (test pro data od 2015 i od 2022).
- **Závislosti:** Žádné

### [ID-040] Web jednoho obvodu má nejdřív ukázat vlastní usnesení
- **Stav:** Hotovo 23. 12. 2026: web obvodu začíná vlastním zastupitelstvem a radou, `?organ=vse` ukáže všechno.
- **Kategorie:** `Improvement`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/usneseni/web.py`, `src/petka/usneseni/organy.py`, `src/petka/usneseni/search.py`, `src/petka/web/templates/usneseni/home.html`
- **Popis problému:** Nasazení může mít orgány města i obvodů. Web, jehož `uzemi.weby[].jednotka` je obvod, ale bez filtru vypíše usnesení všech orgánů a vlastní se ztratí mezi městskými.
- **Navrhované řešení:** Bez zadaného parametru `organ` omezit výpis a hledání na orgány jednotky webu a nad výsledky nabídnout „Hledat i v usneseních města a ostatních obvodů“. Web celého města beze změny. API nechat bez výchozího omezení a popsat to.
- **Akceptační kritéria (Definition of Done):**
  - [x] Web obvodu ukáže ve výchozím stavu jen usnesení svého zastupitelstva a rady (test).
  - [x] Jedním klepnutím lze zobrazit vše a volba je v adrese.
- **Závislosti:** Žádné

### [ID-041] Formulář pro základní nastavení portálu
- **Stav:** Hotovo 23. 12. 2026: formulář „Základní nastavení“ v `/admin` (`src/petka/web/formular.py`); navíc čísla řádků v editoru, chyby česky a s odkazem na řádek.
- **Kategorie:** `Admin`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/web/admin.py`, `src/petka/web/templates/admin/` (nová šablona), `src/petka/web/static/admin.js`, `src/petka/config.py`
- **Popis problému:** Vše se nastavuje úpravou YAML. Pro úředníka bez technických znalostí je nesnadné změnit i kontakt, barvu nebo zapnutí sekce. Popisy polí ve schématu existují, ale v editoru jsou jen jako odkaz na JSON.
- **Navrhované řešení:** Nad editor přidat formulář pro nejčastější pole (`portal.nazev`, `kontakt`, `spravce`, `provozovatel`, `popis`, `indexovat`, `znacka.barva`, `sekce.*.zapnuto`) s popisy ze schématu. Změnu zapisovat do textu tak, aby zůstaly komentáře a kotvy (knihovna `ruamel.yaml` nebo cílená úprava řádku), a uložit stejnou cestou přes `save()`. YAML zůstává jediným zdrojem pravdy.
- **Akceptační kritéria (Definition of Done):**
  - [x] Změna kontaktu formulářem změní v `usti.yaml` jediný řádek, komentáře zůstanou (test).
  - [x] Neplatná hodnota ukáže chybu u pole a nic se neuloží.
- **Závislosti:** Vyžaduje dokončení ID-015 a ID-016

### [ID-042] Migrace databáze chránit zámkem
- **Stav:** Hotovo 23. 12. 2026: `db.migrate()` si bere zámek databáze.
- **Kategorie:** `Improvement`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/db.py`, `tests/` (nový test)
- **Popis problému:** `migrate()` volá web při startu, `bootstrap` i každá úloha na konci běhu. Seznam hotových migrací se čte bez zámku, takže dva procesy mohou po aktualizaci spustit stejnou migraci zároveň a jeden skončí chybou. V compose to z velké části zakrývá pořadí služeb, při více instancích webu ne.
- **Navrhované řešení:** Na začátku `migrate()` vzít `pg_advisory_lock` s pevným číslem, seznam načíst až pod zámkem a na konci ho uvolnit.
- **Akceptační kritéria (Definition of Done):**
  - [x] Dva souběžné procesy nad prázdnou databází skončí oba úspěšně (test).
- **Závislosti:** Vyžaduje dokončení ID-002

### [ID-043] Kontrola rozměru embeddingů u jiného modelu
- **Stav:** Hotovo 23. 12. 2026: srozumitelná chyba, hledání přejde na slova, `petka model` rozměr ověří; popsáno v `docs/NASAZENI.md`.
- **Kategorie:** `Improvement`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `src/petka/usneseni/embed.py`, `src/petka/cli.py`, `docs/NASAZENI.md`
- **Popis problému:** Sloupce v `migrations/001_init.sql` jsou `vector(1024)`, což odpovídá výchozímu modelu `bge-m3`. `EMBED_MODEL` lze nastavit na cokoli, ale model s jiným počtem rozměrů databáze odmítne až při zápisu a dokumentace omezení neuvádí.
- **Navrhované řešení:** V `_call()` ověřit délku vektoru a při neshodě vyhodit chybu s oběma čísly; vyhledávání má v tom případě přejít na fulltext. Kontrolu přidat k příkazu `petka model`. V návodu uvést, že model musí mít 1024 rozměrů.
- **Akceptační kritéria (Definition of Done):**
  - [x] Model s jiným rozměrem dá srozumitelnou chybu a hledání slovy funguje dál (test).
  - [x] Omezení je v `docs/NASAZENI.md`.
- **Závislosti:** Žádné

### [ID-044] Nepouštět tajné soubory do kontextu sestavení
- **Stav:** Hotovo 23. 12. 2026: `.dockerignore` doplněný; zkušební obraz s `COPY . .` neobsahoval `.env`, `konfigurace/` ani historii verzí. Celý obraz sestavilo CI.
- **Kategorie:** `Security`
- **Priorita:** `P3 - Low`
- **Dotčené soubory:** `.dockerignore`
- **Popis problému:** `.dockerignore` nevynechává `.env`, `konfigurace/`, `docs/`, `.github/` ani `.ruff_cache`. Do výsledného obrazu se dnes nedostanou, protože `Dockerfile` kopíruje jen vyjmenované složky. Při sestavení na vzdáleném stroji by se ale hesla poslala s kontextem a stačí jediné `COPY . .` v budoucnu.
- **Navrhované řešení:** Doplnit `.env`, `.env.*` (s výjimkou `!.env.example`), `konfigurace`, `docs`, `.github`, `.ruff_cache`, `.pytest_cache` a `AUDIT_TICKETS.md`.
- **Akceptační kritéria (Definition of Done):**
  - [x] `docker compose build` projde.
  - [x] Zkušební obraz s `COPY . .` neobsahuje `.env` ani `konfigurace/`.
- **Závislosti:** Žádné

---

## Doporučené pořadí

1. **Před zveřejněním adresy:** ID-001, ID-002 (aby další změny hlídalo CI).
2. **Pilot:** ID-003 až ID-012. Na sobě nezávisí, kromě ID-009 (po ID-001 a ID-008).
3. **Po spuštění:** nejdřív administrace ID-015 až ID-018, potom ostatní P2.
4. **Průběžně:** P3. Přejmenování ID-033 udělat až po ID-003, protože mění stejný kód.
