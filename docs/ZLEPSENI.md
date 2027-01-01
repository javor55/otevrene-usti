# Zlepšení navíc

Co přibylo nad rámec [plánu](PLAN-UNIVERZALNI.md), a proč. Cíl portálu: **konfigurovatelný web,
na kterém lidé najdou čitelně všechno důležité od města**. Každé zlepšení musí k tomu cíli vést
a mít tu jasný důvod.

## 1. Stránky webu pro celé město nepadají (19. 12. 2026)

**Co:** s konfigurací, kde web patří celému městu (Ústí), padala úvodní stránka, `/data` a
Uzavírky (chyba 500). Filtr obvodu nově chápe id města jako „celé město“, katalog dat ukazuje
jen zapnuté sekce, úvodní stránka bere počet zastupitelů z konfigurace (dřív pevně 15).

**Proč:** byla to chyba, kterou by lidé v Ústí uviděli jako první. Test
`test_usti_pages_render_for_the_whole_town` projde všechny stránky z menu proti databázi.

## 2. Stránka „Co je nového“ a RSS (19. 12. 2026)

**Co:** `/novinky` ukáže po dnech všechno, co se za posledních 14 dní objevilo v kterémkoli
zdroji, s filtrem obvodu. Stejný seznam je jako RSS (`/novinky.rss`, i s `?obvod=`). Odkaz
„Novinky“ je v hlavičce, jakmile je v konfiguraci aspoň jeden zapnutý zdroj.

**Proč:** člověk, který chce vědět, co se ve městě děje, nemá obcházet jednotlivé sekce. Jedna
stránka a jeden kanál RSS (čtečka, e-mailový nástroj, zpravodaj obce) pokryje všechny zdroje,
i ty, které přibudou jen konfigurací. Je to první část F8 (hledání a novinky).

**Zatím ne:** záznamy specializovaných sekcí (usnesení, úřední deska s kartami) mají vlastní
tabulky; do Novinek přibudou, až budou zapisovat i obecné záznamy (F5).

## 3. Texty sekcí podle toho, komu web patří (19. 12. 2026)

**Co:** otázky a nápovědy sekcí v menu, na úvodní stránce a u připravovaných sekcí („Kolik obvod
utrácí a za co?“) říkají na webu celého města „město“ místo „obvod“ (filtr šablon `|jednotka`,
`petka.obvody.pro_jednotku`). Na webu obvodu zůstávají beze změny.

**Proč:** na webu Ústí působilo „Kdo obvod vede“ jako chyba a mátlo, o čem stránka je. Texty
sekcí se tak nemusí psát dvakrát.

**Zatím ne:** popisy pardubických datových sad na `/data` (blokové čištění, Dej Tip, knihovna)
zůstávají; odejdou s pardubickým pluginem (F5).

## 4. Vlastní značka nového města (19. 12. 2026)

**Co:**
- `portal.znacka.logo` a `favicon` mají výchozí hodnotu `auto`: štít s prvním písmenem zkratky
  portálu (`/znacka.svg`), takže nové město nemá v hlavičce pardubickou „5“. Vlastní soubor jde
  nastavit jako dřív; Pardubice ho mají ve své konfiguraci.
- `portal.znacka.barva` opravdu mění barvu webu (hlavička, pásy, odkazy v tmavším odstínu 78 %).
  Dřív v konfiguraci byla, ale nic nedělala.
- Odkud jsou zápisy a usnesení („Odkud to víme“, zdroje sekce) říká `sekce.usneseni.zapisy:
  {url, web}`, dřív pevně pardubice.eu. Nápověda hledání v usneseních už nejmenuje pardubické
  Jesničánky. Patička Ústí neopakuje větu „nejde o oficiální web“ dvakrát.

**Proč:** první dojem. Web s cizím logem a odkazy na jiné město působí nedůvěryhodně, a to i
kdyby data byla správná.

Ikony PNG a obrázky pro sdílení se od 22. 12. 2026 kreslí taky z konfigurace (kap. 14).

**Zatím ne:** Barva se nekontroluje na kontrast; tmavší odstín odkazů je výpočet,
ne záruka (barvu volte tmavou, kontrast proti bílé aspoň 4,5 : 1).

## 5. Zdroje z obyčejných webových stránek (formát `html`) (19. 12. 2026)

**Co:** nový formát zdroje `html`: položky stránky (řádky tabulky, položky seznamu, karty)
vybere CSS selektor, pole položky další selektory (`a@href`, `.datum`). Odkazy se doplní na
úplné adresy, kódování se čte ze stránky. Když se stránka změní a selektor nic nenajde, běh
skončí chybou a záznamy zůstanou; selektory se kontrolují už při uložení konfigurace.

**Proč:** většina obcí (i Ústí a jeho obvody) zveřejňuje úřední desku, akce a aktuality jen jako
webovou stránku, bez JSON nebo RSS. Bez tohoto formátu by na každý takový zdroj byl potřeba kód.
Plán počítal s HTML konektorem ve F4; AI extrakce (F6) zůstává pro PDF a nestrukturované texty.
Návod a příklad: [ZDROJE.md](ZDROJE.md), kap. 2.

## 6. Zdroje v tabulkách Excelu (formát `xlsx`) (19. 12. 2026)

**Co:** formát `xlsx`: řádky zvoleného listu pod řádkem s hlavičkou (`stahovani.list`,
`radek_hlavicky`), sloupce podle názvů jako u CSV, prázdné řádky se přeskočí.

**Proč:** obce zveřejňují rozpočty, seznamy smluv, dotací a investic často jen jako sešit Excelu
s nadpisem nad tabulkou. Plán ho měl ve F4; knihovna (openpyxl) už v projektu byla.

## 7. Pryč s kódem jen pro Pardubice (20. 12. 2026)

**Co:** odstraněné sekce **Blokové čištění, Odpady, Parkování, Podněty (Dej Tip) a Knihovna**
i s jejich kódem, šablonami, daty v `data/`, úlohami a CronJoby. Co z nich používaly ostatní
části, je teď v balíčku `petka.spolecne`:

- `projekce`: rovinné souřadnice kolem města (střed z `uzemi.mapa.obec`) pro vzdálenosti a délky;
- `ruian`: RÚIAN s mezipamětí v databázi; obvody se k polygonům RÚIAN přiřazují podle
  `uzemi.obvody[].ruian_momc` z konfigurace, ne podle pardubických římských čísel v názvu;
- `slova`: české tvary (množné číslo, dny v týdnu, měsíce, pády názvu ulice), filtry šablon
  pro všechny stránky.

Úvodní stránka a stránka ulice jsou přestavěné na obecné zdroje: usnesení, úřední deska,
uzavírky (NDIC) a **záznamy ze zdrojů v konfiguraci, které ulici jmenují**. Úvod už nemá
ilustraci sídliště Dukla ani ukázkový chat o Wolkerově; nadpis je „Co se děje v <městě>?“ (tvar z konfigurace),
popis z `portal.popis`, seznam „Kde získáváme informace?“ se skládá ze zapnutých sekcí a zdrojů
a pod mapou je „Nově zveřejněno“ (posledních 6 záznamů z Novinek). Můj přehled hlídá úřední desku,
uzavírky, usnesení a nově zveřejněné záznamy; kalendář blokového čištění z něj zmizel.

**Proč:** těch pět sekcí čte formáty jedné konkrétní firmy nebo úřadu v Pardubicích (tabulky
Služeb města Pardubic, nedokumentované API Dej Tipu a ChytřejšíParking, statistiky knihovny
MO V poslané e-mailem). V jiném městě nefungují a v konfiguraci Ústí byly vypnuté. Přitom
zvětšovaly kód o desítky souborů, test sadu o stovky testů a zbytek portálu na nich závisel
(úvodní stránka, ulice, Můj přehled), takže se nové město bez nich nedalo spustit čistě.
Stejná data jiného města se dnes přidají bez programování: zdroj v konfiguraci
([ZDROJE.md](ZDROJE.md)) a vlastní sekce `typ: seznam`.

**Zatím ne:** pardubická data obecných sekcí (asi 100 MB) zůstávají v gitu, protože na nich stojí testy;
od 23. 12. 2026 jsou v `priklady/pardubice/` a obraz je neobsahuje (kap. 17). Tabulky smazaných sekcí v databázi zůstávají (migrace se nemění,
prázdné tabulky nevadí). Odstraněný kód je v historii gitu a v původním repozitáři Otevřené
Pětky; kdyby ho Pardubice chtěly dál, patří do samostatného pluginu (plán F5).

## 8. Nové město příkazem a návodem (20. 12. 2026)

**Co:** `petka mesto <název nebo kód obce>` vypíše z RÚIAN blok `uzemi`: kód obce, obálky
mapy a městské obvody s kódy. Návod krok za krokem je v [NOVE-MESTO.md](NOVE-MESTO.md),
šablona v `config/priklady/teplice.yaml`. Sekce Rozpočet je u Ústí a ve vzorech vypnutá.
Úloha `rozpocet` přeskočí jednotku, kterou rozklikávací rozpočet nezná, a `petka config
validate` na to upozorní.

**Proč:** ruční dohledávání kódů a obálek bylo nejpracnější a nejvíc náchylné k chybě. Obálka
z příkazu pro Ústí sedí přesně na ručně zjištěnou obálku v `usti.yaml`. Rozpočet čte jen
GORDIC Pardubic, takže Ústí by každý den stahovalo cizí rozpočet a úloha by padala.

**Zatím ne:** pády názvů (v Teplicích, Teplic) a zkratky obvodů z RÚIAN zjistit nejde, příkaz
je nechává k doplnění. Výřez mapového podkladu se dělá ručně nástrojem `pmtiles` (krok 5
návodu); v tomto prostředí není build.protomaps.com povolený, a tak nebyl vyzkoušen. Rozpočet
pro jiné město čeká na Monitor státní pokladny.

## 9. Ověřeno nasazením: docker-compose s Ústím od nuly (20. 12. 2026)

**Co:** projektový `docker-compose.yml` s konfigurací Ústí na prázdných svazcích: sestavení
obrazu, bootstrap, web a plánovač. Pak 37 stránek webu a všechny úlohy plánovače ručně
(`petka beh`). Opravy z toho běhu:

- karty úřední desky z obrazu jsou jen na výslovné nastavení (`sekce.uredni-deska.karty`),
  jako data usnesení, takže se do nového města nenakopírují pardubické;
- web celého města (bez obvodu) neměl žádné stránky ulic, protože se vybíraly jen polygonem
  obvodu. Teď má všechny ulice obce (Ústí 647);
- stránka účasti zastupitelů spadla, když ještě nebylo žádné jednání;
- odkaz na GeoJSON uzavírek posílal `?obvod=<id obce>`, a to API odmítlo (422); stejně tak
  ukázka API na /data u města bez obvodů;
- úloha `deska-karty` bez klíče k modelu padala několikrát denně, teď se přeskočí;
- `.env.example` uvádí přístup k NDIC (Doprava). Z textů zmizelo „Pardubice do kapsy“,
  „vztahy s městem Pardubice“ ve slovníku témat a zmínky o smazaných sekcích.

**Proč:** testy běží s konfigurací Pardubic, takže chyby, které se projeví jen u jiného města
nebo na prázdné databázi, nemohly odhalit. Ověřit to šlo jen skutečným nasazením.

**Zatím ne:** v tomto prostředí nešlo ověřit stažení PDF usnesení z rmzm.mag-ul.cz (server
ukončí spojení), Místa z Overpass (overpass-api.de nepovolený) ani Dopravu (chybí předplatné
NDIC). Na serveru s běžným přístupem k internetu je potřeba je spustit jednou ručně
(`petka beh update`, `petka beh mista`).

## 10. Usnesení obvodů vedle usnesení města (20. 12. 2026)

**Co:** jedno nasazení sbírá usnesení víc orgánů téhož druhu: v Ústí zastupitelstvo a radu
města a všech čtyř obvodů (10 orgánů). Orgán má vlastní id v datech (`meetings.organ`,
`resolutions.organ`, migrace 028), v adrese jednání a u cizích jednotek i v adrese usnesení;
stránky, filtry, API, MCP a otevřená data ho uvádějí. Konfigurace hlídá, že každá jednotka má
nejvýš jedno zastupitelstvo a jednu radu. Názvy odkazů mohou psát měsíc slovem. `usneseni
process` bez klíče k modelu rozdělí dokumenty bez hlasování (dřív spadl na obohacení).

**Proč:** obvody rozhodují o věcech, které lidi potkávají nejvíc (prodeje a pronájmy pozemků,
parky, akce), a jejich usnesení jsou rozházená na čtyřech webech. Jedno vyhledávání nad všemi
je to, co portál přidává. Ústí navíc obvody ke 30. 4. 2027 ruší: usnesení obvodů za 2018–2026
zůstanou na portálu jako dohledatelný archiv, i když weby obvodů zaniknou.
Pardubice V se nemění: jejich orgány mají id `zmo` a `rmo`, takže adresy zůstávají.

**Zatím ne:**
- Stránka zastupitelů a docházka jsou jen pro orgány s hlasováním; obvody Ústí je nemají
  (dokumenty hlasování neobsahují).
- ~~Vazby „ruší usnesení č. …“ jen pro pardubický formát~~ – hotovo, viz kap. 11.
- Web pro jeden obvod (vlastní doména v `uzemi.weby`) ukazuje i usnesení ostatních orgánů;
  výchozí filtr na vlastní jednotku by se hodil.
- Starší usnesení Severní Terasy (2014–2022) jsou neanonymizovaná (jména kupujících, dlužníků);
  vzor je vědomě vynechává. Pokud je chceme, je potřeba vyřešit začernění osobních údajů.
- Počet členů ZMO Střekov (15) ověřit, web obvodu ukazuje složení z let 2014–2018.

## 11. Zrušená a změněná usnesení i ve formátu Ústí (20. 12. 2026)

**Co:** vazby „revokuje / ruší / mění usnesení č. …“ se rozpoznají i u čísel s číslem jednání
(`258/16R/23`, Ústí a obvody): s názvem orgánu nebo zalomením stránky mezi slovesem a číslem,
„usn. č.“, i částečné („revokuje body B) a C) usnesení … č. 180/18Z/26“). Cíl se hledá v rámci
téže obce či obvodu (zastupitelstvo smí rušit usnesení rady; Z/R v čísle je rozliší), ne napříč
obvody, kde se čísla opakují. Mezi slovesem a číslem nesmí stát jiné číslo usnesení, jinak by
se vazba natáhla přes dvě usnesení.

**Proč:** zrušené usnesení, které se tváří jako platné, lidi mate nejvíc. Ověřeno na 84 PDF
obvodů (8 vazeb, 0 falešných) a v Dockeru: stránka usnesení 887/53R/26 RMO Ústí-město ukazuje
„Později zrušeno usnesením 982/58R/26“.

**Zatím ne:** překlepy v dokumentech zůstávají nepropojené (RMO Ústí-město 1022/60R/26 ruší
„803/48R/26“, schůze 48 byla ale v roce 2025); starší čísla Neštěmic (`Z/76/15`) a „184/mim.“
se nerozpoznají.

## 12. Připraveno k nasazení: HTTPS, pilot, hlídání konfigurace (20. 12. 2026)

**Co:**
- [NASAZENI.md](NASAZENI.md): nasazení od prázdného serveru po HTTPS, všechny proměnné
  prostředí s tím, co se stane bez nich, co v konfiguraci vyplnit, zálohy, kontrolní seznam.
- `docker-compose.https.yml` + `deploy/compose/Caddyfile`: HTTPS s automatickým certifikátem,
  web pak není vidět na portu 8080. Vyzkoušeno s Caddy 2 před webem Ústí (HTTP/2, gzip, HSTS,
  přesměrování z http).
- `portal.indexovat: false`: uzavřený pilot bez vyhledávačů (robots.txt, `noindex`).
- `sekce.usneseni.od`: od kdy brát usnesení. U Ústí od 1. 10. 2022 (512 jednání ze 857), aby
  první běh nestahoval a neplatil modelu deset let historie.
- Konfigurace odmítne klíč uvedený dvakrát v jedné mapě (YAML by první tiše zahodil; stalo se
  to při psaní tohoto návodu se `sekce.usneseni`). `config validate` upozorní na prázdný
  kontakt a správce osobních údajů a na chybějící mapový podklad.

**Proč:** doteď šlo portál spustit na `localhost`; k pilotu chyběla cesta na skutečnou doménu s
HTTPS, možnost pilot skrýt a jistota, že konfigurace neobsahuje tichou chybu. Ty tři věci by
správce řešil jako první.

**Zatím ne:** mapový podklad pro Ústí
je potřeba vyříznout na serveru s přístupem k build.protomaps.com.

## 13. Jiná AI než Claude (22. 12. 2026)

**Co:** adaptér pro služby s rozhraním jako OpenAI (OpenAI, Mistral, Gemini, Ollama, vLLM),
nastavení jen v `.env`, příkaz `petka model` na vyzkoušení. PDF se posílají jako text, skeny
jako obrázky. Weby jmenují skutečně použitý model. Neznámá služba (překlep) je chyba, dokumenty
se tiše nepošlou jinam.

**Proč:** město může chtít evropskou službu nebo vlastní server a portál nemá stát na jednom
dodavateli. Stránka Soukromí musí říkat pravdu o tom, kdo dokumenty zpracovává.

**Zatím ne:** vyzkoušeno proti zkušebnímu serveru, ne proti skutečným službám (nebyly klíče ani
přístup k nim). Kvalita češtiny jiných modelů není porovnaná. Karty desky neuvádějí, který model
je psal (kap. 25).

## 14. Značka, mapa a právní stránky bez zásahu do kódu (22. 12. 2026)

**Co:**
- Ikony (`/favicon.ico`, `/apple-touch-icon.png`, `/icons/192.png`, `/icons/512.png`) a obrázky pro sdílení se
  kreslí ze zkratky, názvu a barvy portálu. Na světlé barvě je písmo tmavé. Vlastní soubory jdou dát do složky
  `portal.znacka.ikony`, i vedle konfigurace.
- Mapový podklad je v datovém svazku a stáhne ho `petka mapa stahnout`. Bez něj mapy ukazují body a říkají to.
- Stránky Soukromí a Přístupnost tvrdí jen to, co platí pro tohle nasazení (`.env`, `portal.soukromi`,
  `portal.pristupnost`). Caddy nevede přístupový log.
- Odkazy na zdrojový kód a specifikaci vedou do `portal.repozitar`.

**Proč:** nové město nemá sdílet odkazy s cizím logem, sestavovat kvůli mapě vlastní obraz ani slibovat lidem
něco, co udělal jiný provozovatel.

**Zatím ne:** Dokumentace API načítá vzhled
z cizího serveru (ID-026 v AUDIT_TICKETS.md); stránka Soukromí to do té doby přiznává.

## 15. Administrace bez příkazové řádky a provoz, který o sobě mluví pravdu (23. 12. 2026)

**Co:**
- `/admin`: tlačítko „Použít změny“, ochrana před přepsáním cizí úpravy, varování na nenastavené proměnné,
  správné hlášky po vypršení přihlášení.
- `/admin/ulohy`: co kdy běží, jak to dopadlo, „Spustit teď“, odložené dokumenty.
- Plánovač si novou konfiguraci převezme sám; úloha končí hned, dřív ještě 20 sekund čekala na uzavření spojení.
- Výpadek databáze je stránka „Data teď nejsou dostupná“ do 5 sekund a kontejner hlásí `unhealthy`.
- Bezpečnostní hlavičky (CSP) a dokumentace API bez cizích serverů.

**Proč:** portál má jít spravovat z prohlížeče. Kdo nemá přístup na server, dřív změnu uložil, ale nikdy neuviděl, a o
selhané úloze se dozvěděl jen z databáze.

**Zatím ne:** při použití nové konfigurace web pár sekund neodpovídá (jeden proces). Se dvěma kopiemi webu by se
musela restartovat každá zvlášť.

## 16. Rozpočet kterékoli obce (23. 12. 2026)

**Co:** `/finance/rozpocet` ukazuje příjmy a výdaje města po odvětvích, účelech a druzích, rok proti roku i ve vývoji, stejná
data v korunách dává `/api/v1/rozpocet`. Stačí IČO obce. U Ústí roky 2018 až říjen 2026, včetně obvodů.

**Proč:** otázka „kolik město utrácí a za co“ zůstávala bez odpovědi všude kromě Pardubic. Výkaz FIN 2-12 M posílá státu
každá obec stejně, takže jeden adaptér stačí pro všechny. Převody mezi vlastními účty vynecháváme: jinak by Ústí v roce
2024 „utratilo“ 11,3 miliardy místo 3,3.

**Zatím ne:** přepočet na obyvatele a na inflaci, srovnání s jinými městy (data na to máme, chybí rozhodnutí, s kým
srovnávat), dodavatelé (registr smluv) a nástroj pro MCP.

## 17. Obraz bez dat cizího města a dokumentace, která se kontroluje sama

**Co:** pardubická usnesení, karty desky, kapitoly rozpočtu, otevírací doby a mapa jsou v `priklady/pardubice/`. Obraz
Dockeru je neobsahuje; kdo je chce, sestaví ho s `--build-arg DATA=priklady/pardubice`. Stejně si vlastní zkontrolovaná
data přiloží kterékoli město, cesty k nim jsou v konfiguraci (i `sekce.rozpocet.kapitoly`) a `petka config validate`
řekne, když v obrazu chybí. README popisuje skutečný stav, přehled příkazů [PRIKAZY.md](PRIKAZY.md) se vytváří z kódu.

**Proč:** každé město dřív dostalo 100 MB dat Pardubic a web mu vydával mapu cizího města (aplikace v obrazu má místo
116 MB 14 MB). Dokumentace psaná ručně se od kódu rozešla: slibovala sekce, které portál nemá, a neznala nové příkazy.
Test `tests/test_dokumentace.py` teď hlídá odkazy v dokumentaci i to, že přehled příkazů odpovídá kódu.

**Zatím ne:** data zůstávají v historii gitu, takže klon repozitáře se nezmenšil. Přepsat historii může jen vlastník
repozitáře a rozbilo by to všechny existující klony.

## 18. Nastavení bez YAML a stránky, které neslibují, co nemají

**Co:** administrace má nahoře formulář „Základní nastavení“ (název, popis, provozovatel, kontakt, barva, vyhledávače a zapnuté
sekce). Editor celého souboru má čísla řádků, chyby říká česky a klepnutí na chybu skočí na její řádek. Prošli jsme vzhled
všech stránek na počítači i telefonu:

- na telefonu a tabletu se vrátilo hledání ulice na úvodní stránce;
- stránky mluví podle toho, co město zveřejňuje: kde úřad nevydává hlasování, web se na něj neptá ani ho nenabízí;
- dokud se data poprvé nestáhnou, stránka to řekne. Uzavírky dřív tvrdily „žádná uzavírka neplatí“, i když portál žádná
  data neměl;
- v novinkách není první soupis věcí bez data (91 dětských hřišť není novinka) ani odkaz na data pro programátory;
- chyba má vždy vlastní stránku s vysvětlením.

**Proč:** kontakt nebo barvu má umět změnit i ten, kdo YAML nikdy neviděl, a neměl by přitom riskovat rozbití souboru.
Formulář proto mění jen jednotlivé hodnoty v textu souboru, komentáře nechá a výsledek před uložením znovu přečte. Druhý
zápis vedle souboru nevzniká. Tvrzení „nic tu není“ je pro člověka informace; když jen chybí data, je to nepravda.

**Zatím ne:** formulář pro zdroje, orgány a obvody. Mají mnoho podob a tlačítko „Vyzkoušet zdroj“ s ukázkou
z [ZDROJE.md](ZDROJE.md) dnes poslouží líp než formulář o desítkách polí. Formulář také neumí změnit hodnotu sdílenou přes
kotvu YAML; řekne to a odkáže na editor.

## 19. Jedna cesta nasazení

**Co:** manifesty Kubernetes z původního projektu jsou pryč, spolu se skriptem `deska-sync.sh`, příkazem `deska-receive` a
přepínačem `petka scheduler --jen-zdroje`, které sloužily jen jim. V `deploy/` zůstává `compose/` pro HTTPS.

**Proč:** web se podle nich nedal spustit (chyběla databáze, web i vstup z internetu) a rozvrhy v nich neposlouchaly klíč `ulohy:`
v konfiguraci. Kdo by po nich sáhl, dostal by jen část portálu. docker-compose umí všechno a návod je jeden.

**Zatím ne:** nasazení do Kubernetes. Kdo ho potřebuje, vystačí se třemi věcmi z `docker-compose.yml`: jednou `petka bootstrap`,
trvale `petka serve` a právě jeden `petka scheduler`.

## 20. Karty úřední desky i tam, kde oznámení vede rovnou na dokument

**Co:** Přepis do běžné řeči a čtení platnosti dopravních opatření berou dokument i z odkazu samotného oznámení, když deska
přílohy zvlášť neuvádí. Typ se pozná podle obsahu souboru, ne podle adresy. Když tam není PDF ani obrázek, karta se
nepíše a oznámení zůstane v úředním znění. Dokud portál žádnou kartu nemá, stránka nenabízí přepínač „Polidštěné“ a řekne to.

**Proč:** Desky Ústí odkazují přímo na `priloha.php?did=…` a přílohy neuvádějí. Model by dostal jen název oznámení a psal by
z něj. A přepínač na portálu bez jazykového modelu sliboval něco, co tam nebylo.

**Zatím ne:** Dokumenty ve Wordu se nečtou. Na živých dokumentech Ústí to ještě ověřit: 24. 12. 2026 web města neodpovídal.

## 21. První přepis stovek oznámení je vidět průběžně

**Co:** Každá hotová karta úřední desky jde na web hned, ne až po doběhnutí celé dávky. Výpis říká, kolikátá karta se píše,
že se čeká na model a jak dlouho odpověď trvala. Po pěti chybách za sebou se dávka zastaví a zbytek zkusí příští běh.

**Proč:** Na prvním ostrém serveru s Gemini trvala jedna odpověď přes pět minut a vypadalo to jako zaseknutí. Se stovkami
oznámení by web do konce dávky neukázal nic, a po vyčerpání kreditu by se dál zkoušelo každé oznámení zvlášť.

**Zatím ne:** Psát víc karet najednou. Zrychlilo by to první běh, ale naráželo by na limity služby a hůř se hlídá útrata.

## 22. Novinky obvodu ukazují obvod

**Co:** Do Novinek (i do RSS) patří oznámení z úředních desek, s lidským názvem tam, kde je karta. Po výběru obvodu jsou nahoře
jen jeho vlastní novinky a zprávy pro celé město jsou pod nimi, sbalené s počtem. Když se zdroj naposledy nestáhl, stránka ho
jmenuje.

**Proč:** Oznámení stahuje úloha `deska` do vlastní tabulky a Novinky ji nečetly, i když slibovaly všechny zdroje. Obvody pak
ukazovaly téměř totéž, zprávy města, a přepínač působil jako rozbitý. „Nic nového“ navíc nebyla pravda, když se web obvodu
nepodařilo stáhnout.

**Zatím ne:** Oznámení magistrátu se k obvodům nepřiřazují podle ulic, jsou u celého města. Totéž oznámení vyvěšené na dvou
deskách se ukáže dvakrát.

## 23. Zprávy, které město posílá přes Munipolis

**Co:** Zdroj `zpravy-munipolis` bere veřejný RSS kanál města v aplikaci Munipolis (svoz odpadu, dopravní omezení, výpadky,
akce, otevírací doby) do Novinek a do Mého přehledu. Zdroje nově umějí `vynechat` položky podle titulku a z popisů v HTML
udělají čistý text. Jiné město s Munipolis přidá jen svou adresu `https://<obec>.munipolis.cz/rss`.

**Proč:** Část informací dává město jen tam, a kdo aplikaci nemá, se k nim nedostane. Odpovědi na jednotlivé podněty lidí
(„Vyřešili jsme pro vás“) se neukládají: zahltily by přehled a mohou obsahovat osobní údaje.

**Zatím ne:** Posílání zpráv z portálu do Munipolis. Umí si načíst RSS obce, takže by stačilo zadat adresu `/novinky.rss`, ale
nastavit to může jen správce účtu města. Nezveřejněné rozhraní aplikace (`api.munipolis.com`) portál nepoužívá.

## 24. Jazykový model za polovinu

**Co:** `LLM_TARIF=flex` v `.env` posílá dotazy v levnějším tarifu služby (Gemini, OpenAI). Když v něm není volná kapacita nebo
odpověď nepřijde včas, jde poslední pokus za běžnou cenu, takže oznámení nezůstane nepřečtené.

**Proč:** Portál čte dokumenty na pozadí a pár minut navíc nevadí, cena je ale u Gemini poloviční.

**Zatím ne:** Střídání bezplatného a placeného klíče. Podmínky Gemini API dovolují u aplikací přístupných lidem v EU jen placenou
službu ([Use Restrictions](https://aistudio.google.com/docs/terms#use-restrictions)), portál by je tedy porušoval.

## 25. „Jazykový model“ bez značky a přesun na jiný server

**Co:** U karet úřední desky a v metodice usnesení je jen „jazykový model“. Službu jmenuje dál stránka Soukromí, a to jen když je
nějaká nastavená (dřív bez nastavení psala Claude). V [NASAZENI.md](NASAZENI.md) je vyzkoušený postup přesunu na jiný server.

**Proč:** Karty může psát každou chvíli jiný model a text u staré karty by pak neříkal pravdu. Komu dokumenty chodí, ale lidé
vědět mají. Hotové karty stály peníze, při stěhování se nesmí psát znovu.

**Zatím ne:** Přesun jedním příkazem. Dělá se zřídka a pár řádků v terminálu stačí.

## 26. Velká dávka usnesení vydrží výpadek modelu

**Co:** Když služba s modelem přestane odpovídat (došel kredit, špatný klíč, limit, výpadek), `update` po pěti chybách po sobě
skončí a dokumentům se nezapočítá neúspěšný pokus. Dlouhý běh ukazuje hotové na webu po každých 25 jednáních.

**Proč:** První běh má u Ústí přes 500 jednání. Dřív by po vyčerpání kreditu zkusil všechna a po dvou takových bězích by každé
čekalo na ruční uvolnění. Totéž umějí karty úřední desky (kap. 21).

**Zatím ne:** Strop útraty v portálu. Hlídá ho lépe sama služba, u Gemini předplacený zůstatek bez automatického dobíjení.

## 27. Usnesení přežijí výpadek webu úřadu

**Co:** Každý orgán se stahuje zvlášť. Když jeho stránka nebo PDF nejde načíst, zůstane u něj, co portál už zná, ostatní orgány
pokračují a `/admin/ulohy` řekne, co a proč chybí. Seznam stažených dokumentů se ukládá po každém orgánu.

**Proč:** 25. 12. 2026 web usti.cz odpovídal chybou 502. Jedna nedostupná stránka přitom ukončila celou úlohu: nestáhla se ani
usnesení odjinud a hotové dokumenty nečetl model. Při prvním běhu se zahodil i seznam už stažených PDF.

**Zatím ne:** Náhradní zdroj usnesení. Město je jinde než na svém webu nezveřejňuje.

## 28. Každodenní provoz bez terminálu

**Co:** V `/admin/ulohy` je u běžící úlohy vidět postup a živý záznam, jde zastavit nebo pozastavit. Nahoře je stav jazykového
modelu a jeho spotřeba. Zkoušky (dotaz na model, 3 karty, 2 jednání) mají tlačítko a po doběhnutí odhadnou tokeny na zbytek.
Zálohy se dělají samy každou noc a stahují se v `/admin/zalohy`. Když modelu dojde kredit, úloha to každou hodinu zkusí
znovu a naváže tam, kde skončila.

**Proč:** Správce portálu nemá otevírat terminál, aby zjistil, jestli úloha běží, proč spadla nebo jestli existuje záloha.
Dřív se po dobití kreditu čekalo na další termín v rozvrhu, u usnesení do druhého dne.

**Zatím ne:** Klíče a hesla v administraci, aktualizace portálu a obnova ze zálohy. Kdo by získal přihlášení, dostal by se s nimi
ke klíčům nebo k celému serveru. Obojí se dělá zřídka, zůstává proto v terminálu. Ani odesílání záloh jinam: každý má
jiné úložiště a portál by k němu musel mít přístup.

## 29. Odkud jsou data

**Co:** Stránka `/zdroje` (odkaz *Odkud jsou data* v patičce) vypisuje všechna místa, ze kterých portál stahuje: stránku pro lidi,
přesnou adresu, jak často, kdy se to naposledy povedlo a kolik toho odtud má. Skládá se z konfigurace, nový zdroj se tam objeví sám.
Čtverečky *Kde získáváme informace?* na úvodní stránce vedou na původní weby, u sekcí s více zdroji na jejich část `/zdroje`.

**Proč:** Zdroj byl dosud jen jednou větou pod každou sekcí. Kdo chce portálu věřit nebo ho zkontrolovat, potřebuje je pohromadě
a potřebuje vědět, že nějaký web zrovna neodpovídá.

**Zatím ne:** Adresy s klíčem z `.env`. Místo nich je jen stránka pro lidi, hlavičky a parametry dotazu se nevypisují nikdy.

## 30. Druhy oznámení na úřední desce

**Co:** Druh se vybírá jedním tlačítkem vedle přepínačů, seznam s počty se rozbalí až po klepnutí a *Ostatní* je poslední. Druh
se nově pozná i ze zkratek úřadů (`PÚ - DZ`, `MÚ - VP`, `JES`, `OŽP`) a z krátkých názvů (*Oznámení - batoh*). Úloha `deska`
podle pravidel přepočítá i dříve uložená oznámení. Trvalé značení (místní úprava) už mapa nenazývá přechodnou úpravou.

**Proč:** Dřív filtr zabral na mobilu osm řádků a skoro dvě třetiny vyvěšených oznámení v Ústí skončily v *Ostatní*, takže nepomáhal.
Dopravu ukazoval u 2 oznámení, ve skutečnosti jich viselo 54. Přepočet nevolá jazykový model, nic nestojí.

**Zatím ne:** Oznámení, z jejichž názvu druh poznat nejde (*Veřejná vyhláška č.j. …*, *Odbor dopravy a majetku*). Zůstávají
v *Ostatní*, hádat by bylo horší. Ani vlastní pravidla v konfiguraci: zkratky jsou v Česku společné, přidáme je, až bude město,
kterému nestačí.

## 31. Termíny: co se dá ještě stihnout

**Co:** Stránka `/radnice/terminy` má dva seznamy: do kdy jde něco připomínkovat nebo podat a co v nejbližších 60 dnech začíná
a končí (uzavírky, odstávky, akce). Každý termín jde přidat do kalendáře, celý seznam lhůt i odebírat (`/radnice/terminy.ics`),
tři dny předem připomene. Tři nejbližší lhůty jsou na úvodní stránce.

**Proč:** Lhůta byla schovaná uvnitř každé karty zvlášť a kdo desku nečte denně, zjistil ji pozdě. Připomínky k dopravnímu
značení se navíc podávají ještě po sejmutí oznámení, a to už na desce není vidět. Data jsou ta samá, model se na nic neptá.

**Zatím ne:** Lhůty dopočítané podle zákona, když je oznámení nejmenuje. Špatně spočtená lhůta je horší než žádná.

## 32. Jedno hledání přes celý portál

**Co:** Lupa v hlavičce vede na `/hledat`, které prohledá úřední desku, usnesení, zprávy a ulice najednou. Hledání na desce
nově čte i text karet v běžné řeči. Když se na úvodní stránce nenajde ulice, nabídne se hledání všude.

**Proč:** Čtenář neví, jestli je odpověď na desce, nebo v usnesení. Úřad navíc píše „stanovení místní úpravy provozu“, lidé
hledají „parkování“.

**Zatím ne:** Hledání podle významu. Vždycky by něco „našlo“, i když na portálu nic takového není. V usneseních zůstává.

Při té příležitosti se zrychlila úvodní stránka: vzory názvů ulic se dřív připravovaly při každé návštěvě znovu (na zkušebních
datech Ústí 3,7 s, teď pod 0,1 s).

## 33. Administrace začíná přehledem a karta jde opravit

**Co:** `/admin` ukazuje, co čeká na správce (nevydané karty, selhané úlohy a zdroje, výpadek modelu, stará záloha, málo místa,
nepoužitá konfigurace), stav portálu a co udělal za týden. Editor konfigurace je na `/admin/konfigurace`. Text každé karty, čekající
i vydané, jde upravit ve formuláři nebo kartu stáhnout z webu.

**Proč:** Správce musel projít čtyři stránky, aby zjistil, že nic nehoří. S kartou, ve které bylo jedno špatné datum, šlo dělat jen
dvě věci: vydat ji s chybou, nebo celou zahodit. Upravenou kartu už model nepřepíše a čtenář vidí, že ji upravil člověk.

**Zatím ne:** Úprava mapy, značek a obrázků karty. A karty o doručení písemnosti, ty mají pevný text kvůli jménům adresátů.

## 34. „Něco je tu špatně“

**Co:** Pod každým oznámením a usnesením a v patičce je odkaz na krátký formulář. Hlášení uvidí správce v přehledu a v *Ohlasech*,
u karty rovnou s tlačítkem *Upravit kartu*. Hlášení osobních údajů je první a červeně.

**Proč:** Kartu píše jazykový model a chybu nejspíš najde čtenář. Dosud ji mohl nahlásit jen na GitHubu, kde většina lidí nemá účet.

**Zatím ne:** Odpověď čtenáři. Potřebovala by jeho e-mail a s ním další osobní údaje. IP adresa se drží hodinu jen v paměti
(nejvýš 5 hlášení za hodinu), vyřízená hlášení se po 90 dnech mažou.

## 35. Co lidé hledali a nenašli

**Co:** Když hledání na celém portálu nic nenajde, uloží se slovo, den a počet. *Ohlasy* ukazují slova hledaná aspoň dvakrát.

**Proč:** Nejlevnější způsob, jak zjistit, který zdroj na portálu chybí, bez měření návštěvnosti a bez cookies.

**Zatím ne:** Všechna hledání. Ukládají se jen neúspěšná; co vypadá jako kontakt, delší číslo nebo celá věta, vůbec. Po 90 dnech se
mažou. Slovo hledané jednou správce nevidí, mohlo by to být něčí jméno.

## 36. Vlastní oznámení na webu

**Co:** Správce napíše v přehledu krátkou zprávu a poslední den, kdy má být vidět. Hned se ukáže nahoře na každé stránce a pak sama zmizí.

**Proč:** Při výpadku webu města 25. 12. 2026 nešlo čtenářům říct, proč chybí novinky. Změna konfigurace by potřebovala restart webu.

**Zatím ne:** Víc oznámení najednou a formátování. Zpráva bez konce není možná schválně (nejvýš 60 dní).

## 37. Průvodce přidáním zdroje

**Co:** *Konfigurace → Přidat zdroj*: správce vloží adresu, portál pozná RSS, stránku se seznamem, JSON, GeoJSON, CSV, Excel nebo úřední
desku jako otevřená data, navrhne nastavení a ukáže prvních deset položek. Když stránka nabízí RSS, použije ho. Tlačítko zdroj zapíše
do konfigurace, zbytek souboru se nezmění.

**Proč:** Přidat zdroj znamenalo znát YAML a CSS selektory. Pro nové město je to nejčastější práce.

**Zatím ne:** Stránky, které obsah dokreslují JavaScriptem, a zdroje s klíčem (ten patří do `.env`). Zařazení nové úřední desky do
sekce se dopisuje ručně. Návrh je odhad, proto se bez náhledu nic neuloží.

## 38. Rychlost stránek

**Co:** Měřeno na kopii s 8 000 usneseními, 4 300 oznámeními, 2 150 kartami a 4 400 zprávami (medián opakovaných načtení na serveru):

| Stránka | Dřív | Teď |
|---|---|---|
| Úvodní, první po startu | 3 972 ms | 177 ms |
| Úvodní, další | 878 ms | 202 ms |
| Zdroje | 2 253 ms | 11 ms |
| Termíny | 454 ms | 137 ms |
| Hledání „parkování“ | 506 ms | 67 ms |
| Novinky | 269 ms | 39 ms |
| Úřední deska | 143 ms | 26 ms |

- Dotazy na úřední desku neporovnávají každé oznámení s každou kartou a slova karet pro hledání jsou připravená v databázi.
- Nejdelší pauza rozvrhu (hlídač podle ní pozná vynechanou úlohu) se počítá po dnech, ne po jednotlivých bězích.
- Seznam ulic se jednou za hodinu obnovuje na pozadí, návštěvník mezitím dostane předchozí.
- Web si po startu sám otevře hlavní stránky, takže na přípravu šablon nečeká první návštěvník.

**Proč:** Stránky byly občas pomalé a podruhé rychlé: jednou za hodinu a po každém startu někdo čekal na přípravu. Doba navíc rostla
s každou vydanou kartou. Výpočet rozvrhů zabral 3 až 5 s procesoru při startu každé úlohy, takže několikrát za hodinu brzdil celý server.

**Zatím ne:** Ukládání hotových stránek (cache) a víc procesů webu. Jeden proces zvládl na zkušebním počítači asi 11 stránek za sekundu, to je
pro město dost; s mezipamětí by změna karty nebo oznámení nebyla vidět hned.

## 39. Start portálu nečeká na weby úřadu

**Co:** Příprava před startem (`petka bootstrap`) už nestahuje úřední desku, jen upraví databázi a načte data z obrazu. Desku stáhne
plánovač podle rozvrhu; nový prázdný portál si o ni řekne hned po spuštění.

**Proč:** Web se spouští, až když příprava skončí. Při výpadku usti.cz 26. 12. 2026 odpovídal web města chybou až po 25 sekundách na každý
dotaz a po aktualizaci byl portál po celou dobu stahování nedostupný (502). Teď příprava trvá asi sekundu.

**Zatím ne:** Výměna webu úplně bez přerušení. Starý kontejner se zastaví dřív, než naběhne nový, to je několik sekund.

## 40. Zastupitelé: kdo rozhoduje a jak hlasuje

**Co:** Stránka Zastupitelé v Radnici ukazuje radu podle funkcí a zastupitelstvo podle stran. U každého člověka jsou jeho hlasování (všechna, bez
procedurálních, nebo jen ta, která dopadla jinak), účast na jednáních a výbory. Každé hlasování má stránku s výsledkem a se jmény po klubech,
odkazem na původní dokument a videozáznam. Hledá se v nich slovy, i z hledání přes celý portál. Totéž je v API a pro AI asistenty (MCP).
Zdroje se popisují v konfiguraci (`organy[].clenove`, [ZDROJE.md, kap. 10](ZDROJE.md#10-zastupitelé-kdo-tam-je-a-jak-hlasuje)).

**Proč:** Původní portál to měl ze zápisů, které v Pardubicích hlasy jmenují. Ústí je v zápisech nemá, ale zveřejňuje je zvlášť, což
jsme nejdřív přehlédli a web tvrdil, že hlasování k dispozici není. Dokumenty čte program: je to přesné, nic nestojí a jména se ověřují proti
součtům. Na webu města je hlasování v desítkách PDF, kde nejde zjistit, jak hlasoval jeden člověk.

Jde o skutečné lidi ve veřejné funkci, proto stránky nikoho neřadí do žebříčku, neukazují nic mimo výkon funkce a prázdný hlas nevydávají za
nepřítomnost.

**Zatím ne:**
- hlasování rady (město ho podle jmen nezveřejňuje, usnesení jmenují jen toho, kdo byl proti nebo se zdržel) a obvodů (nezveřejňují ho);
- jistý odkaz mezi hlasováním a usnesením: dokumenty nemají společné číslo, spojí se jen při stejném dni a názvu a jediné shodě;
- fotografie (práva), kontakty (jsou na stránce města) a cokoli z veřejných registrů o soukromí lidí;
- dřívější období než 2022: město má jen tabulky účasti a u běžných jmen nejde poznat, jestli jde o téhož člověka.

## 41. Start webu bez náhodného pádu

**Co:** Příprava hlavních stránek po startu (38) načítá moduly aplikace, až když web běží.

**Proč:** Pomocné vlákno je načítalo zároveň s webem. Když se potkaly, Python start přerušil („deadlock detected“) a web naběhl až na další
pokus Dockeru. Stalo se to 28. 12. 2026 při zkoušení, na serveru to mohlo start občas prodloužit.

## 42. Kdy se úlohy spouští, jde nastavit v administraci

**Co:** Každá úloha má na své stránce (`/admin/ulohy/<úloha>`) formulář „Kdy se spouští“: každých pár minut, každou hodinu, denně, týdně nebo
měsíčně, s hodinou a dnem. Kdo potřebuje něco zvláštního, napíše cron. Ukazuje tři příští běhy a umí vrátit výchozí rozvrh. Přehled úloh
říká rozvrh slovy („denně v 6:15“) místo cronu. Na stránce Zálohy je navíc rychlá volba: každý den, jednou týdně, vypnuto.

Uloží se do konfigurace (`ulohy: {<úloha>: {rozvrh: …}}`) s historií jako každá jiná změna a plánovač ji převezme do minuty. „Zálohovat teď“
funguje i při vypnutých zálohách a Přehled hlásí starou zálohu podle zvoleného rozvrhu, při vypnutých vůbec.

**Proč:** Rozvrh šel změnit jen ručně v konfiguraci a znalostí cronu. Týdenní zálohu by navíc Přehled po třech dnech hlásil jako chybu.

**Zatím ne:** Častěji než po 5 minutách, ať portál nezahlcuje weby úřadů. Víc časů denně musí mít stejnou minutu (cron to jinak v jednom
rozvrhu neumí). Úřední desky stahuje dohromady úloha `deska`, jednotlivé desky vlastní rozvrh nemají. Počet uchovaných záloh zůstává 7.

## 43. Akce: kam dnes a o víkendu

**Co:** Stránka Akce ukazuje po dnech, co se ve městě děje: nejbližší týden, dnes, o víkendu nebo celý kalendář, s výběrem podle druhu. Výstavy a
jiné dlouhé akce jsou zvlášť. Každá akce má stránku a jde přidat do kalendáře, celý přehled odebírat. Tři nejbližší jsou na úvodu. Bere se z
kterýchkoli zdrojů s `druh: akce`; v Ústí z veřejného rozhraní kalendáře města (28. 12. 2026 v něm bylo 201 akcí dopředu).

**Proč:** Kalendář města má všechno, ale na jedné dlouhé stránce, kde se „co dnes večer“ hledá těžko. Portál odpovídal jen na to, co dělá úřad.

**Zatím ne:** Převod názvů z velkých písmen (zkomolil by jména a zkratky), fotografie (práva) a upozornění na akce ve sledované ulici.

## 44. Služby u vás

**Co:** Stránka ulice má část Služby u vás: spádová základní a mateřská škola podle čísla domu, nejbližší zastávka, lékárna, pošta, kontejnery,
hřiště a další s dnešní otevírací dobou, sběrné dvory. Číslo domu se neukládá.

**Proč:** Místa z OpenStreetMap portál stahoval, ale nikde neukazoval. Spádovou školu město vede v mapě, kde ji běžný člověk nenajde; dlouhá ulice jich
má i pět.

**Zatím ne:** Blokové čištění (na rok 2027 město termíny nemělo), termíny svozu nebezpečného odpadu (jen odkaz), mapa kontejnerů města (data z let
2017–2020) a vzdálenost po cestě.

## 45. Nový zdroj se stáhne hned

**Co:** Zdroj přidaný do konfigurace (a školy a zastupitelé) stáhne plánovač poprvé sám do několika minut, po jednom za minutu. Novinky nepíšou
„nepodařilo se stáhnout“ o zdroji, který ještě neběžel.

**Proč:** Týdenní nebo měsíční zdroj jinak čekal na svůj rozvrh a web mezitím hlásil chybu, která nenastala (dětská hřiště, 26. 12. 2026).

## 46. Novinky ze vzoru jedním klepnutím

**Co:** Když vzorová konfigurace města (`config/priklady`) obsahuje části, které konfigurace portálu nemá, administrace to napíše a na stránce
„Co má vzor navíc“ je ukáže i s textem. Vybrané se doplní na správné místo i s komentáři. Porovnávají se celé zdroje, sekce a u orgánů `zapisy` a
`clenove`. Vzor se pozná podle kódu obce v RÚIAN.

**Proč:** Každá větší novinka znamenala vložit ručně několik bloků na správná místa v YAML. Aktualizace konfiguraci portálu nemění, je správcova.

Vlastní nastavení se nemění: výsledek se znovu přečte a musí se rovnat původní konfiguraci s přidanou částí, jinak se nic neuloží. Předchozí verze
zůstane v historii.

**Zatím ne:** Města bez vzoru. (Změny uvnitř zdrojů, které už konfigurace má, umí od 49.)

## 47. Usnesení s překlepy v dokumentech

**Co:** Rozdělení dokumentu podle čísel zvládá překlepy v číslech, přílohy s číslem usnesení v záhlaví, odkazy na jiná usnesení a podobu „usnesení č.
1/1Z/22“. Dlouhý název od jazykového modelu se zkrátí, jednání se kvůli němu nezahodí. Nesouvislou řadu čísel úloha ohlásí ke kontrole.

**Proč:** Z 516 jednání (28. 12. 2026) jich 18 nemělo popisy, 4 z nich na webu chyběla úplně. Dalších 5 bylo na webu prázdných a v několika splynula dvě
usnesení v jedno, aniž by to kdo ohlásil.

Dokumenty rozdělené starší verzí pravidel se při dalším běhu rozdělí znovu, bez jazykového modelu. Porovnáno na 291 dokumentech tří obvodů: 16 vyšlo
lépe, 275 stejně.

**Zatím ne:** Oprava čísel, která dokument uvádí celá, ale chybně (259/23R/24 místo 359/23R/24): web je ukazuje, jak je úřad zveřejnil.

## 48. Mapa ulice ukazuje, co v ulici je

**Co:** Na mapě ulice jsou zastávky, hřiště a jiná místa ze zdrojů města a tři nejbližší akce. Seznam vedle už místa nevydává za novinku a akce má u
svého dne. U usnesení je zase „rada“ nebo „RMO Neštěmice“ místo „orgán“. Prohlížeč bez WebGL místo prázdné mapy ukáže proč.

**Proč:** Mapa Peškovy ulice byla prázdná, i když hned vedle v seznamu stálo dětské hřiště s přesnou polohou. S novými zdroji (28. 12. 2026) se zastávky
a akce objevily jako „zveřejněno“ i v odběru sledovaných ulic; ten je teď vynechává.

**Zatím ne:** Usnesení na mapě ulice. Polohu má jen malá část z nich (parcely a ulice celé), adresy se z textu zatím nedohledávají.

## 49. Kalendář místo Akcí

**Co:** Stránka Kalendář dává dohromady všechno, co má den: akce, termíny z úřední desky a zakázek, veřejná zasedání zastupitelstev města i
obvodů, svozy odpadu, uzavírky, poplatky, svátky a školní prázdniny. Měsíc s barevnými tečkami je vedle seznamu, druhy jde filtrovat a výběr odebírat do
vlastního kalendáře. U každé položky je původní zdroj, u akcí pořadatel a vstupenky. Vlastní události se přidávají v administraci.

**Proč:** Samotné akce opisovaly kalendář města. Termíny, zasedání a svozy jsou každé na jiném webu a jiné stránce; lhůta pro návrh na místní
referendum (14. 1. 2027) v kalendáři města není. Odkaz na akci navíc vedl na obecný seznam, protože v adrese chybělo `detail=true`.

Svátky se počítají. Školní prázdniny vydává MŠMT jen v PDF, portál proto nese tabulku pro všechny okresy na roky 2026/27 a 2027/28
(`scripts/prazdniny.py`); administrace včas napíše, že dochází. Oznámení téže věci na více deskách je v kalendáři jednou, se všemi zdroji. Vzorová
konfigurace nově nabízí i opravy zdrojů, které už konfigurace má, s rozdílem a nezaškrtnuté.

**Zatím ne:** Schůze rad (neveřejné), kulturní akce obvodů (stránky bez pevné struktury, na rok 2027 zatím prázdné), blokové čištění a čas zasedání (weby ho
u termínů neuvádějí).

## 50. Projekt města a seznam před spuštěním

**Co:** Přepínač „Portál je projekt města“ (`portal.oficialni`). Bez něj patička, hlášení chyb a prohlášení o přístupnosti říkají, že portál není webem
města. Konfigurace v administraci ukazuje, co chybí před zveřejněním: povolené vyhledávače, správce osobních údajů, kontakt, texty, které si odporují, a u
projektu města posouzení přístupnosti.

**Proč:** Ústí portál spouští jako projekt města, ale web na několika místech tvrdil opak. Pilotní nastavení (zákaz vyhledávačů) se před spuštěním
snadno přehlédne.

**Zatím ne:** Posouzení přístupnosti samo. Prohlášení píše, že nebylo, dokud ho někdo neudělá.

## 51. Usnesení u správných ulic

**Co:** Text se k ulici přiřadí, jen když ji opravdu jmenuje: velké písmeno, české tvary jména („v Masarykově“, „na Mírovém náměstí“) a okolí, ve
kterém to může být ulice. U jmen, která jsou i běžným slovem nebo datem (Nová, Hlavní, Dětská, 5. května), musí být „ulice“, číslo domu nebo jiná
jasná známka. Nepočítá se katastrální území („k. ú. Budov u Svádova“), delší jméno („Školní náměstí“ není Školní), adresa v jiném městě ani příjmení.

**Proč:** Ulice se hledala podle začátků slov bez ohledu na velikost písmen. Ulice Budov tak měla 254 usnesení o budovách a 1. máje přes 2 000. Z 20 370
přiřazení v usneseních (28. 12. 2026) jich po opravě zůstala necelá čtvrtina. Totéž platilo pro úřední desku, zprávy a upozornění sledovaných ulic.

Pravidla nejsou vázaná na město: ulice jsou z RÚIAN, jméno obce a obvodů z konfigurace. Ověřeno na usneseních Ústí a Pardubic V.

**Zatím ne:** Lidová jména ulic a překlepy v dokumentech. Zmínka nemusí znamenat, že se usnesení ulice týká: počítá se i sídlo školy nebo firmy v ní.

## 52. Výpadky a odstávky

**Co:** Stránka `/verejny-prostor/vypadky`: kde teď neteče voda nebo nejde proud a teplo, co se chystá po dnech, hledání podle ulice a kam volat. Voda je
z webu vodáren (havárie po 15 minutách, plánované odstávky po hodině), elektřina z úředních desek, teplo z přehledu letních odstávek. Když se něco děje, je
nahoře na úvodní stránce pruh a na stránce ulice rámeček. Plánované odstávky mají v Kalendáři vlastní filtr, oznámení ze dvou desek je tam jednou.

**Proč:** Je to to první, co člověk hledá, když mu neteče voda, a dosud to bylo na webech několika firem a v oznámeních na desce. Nastavuje se jen
konfigurací (docs/ZDROJE.md, kap. 13), jiné město vymění adresy a výběr údajů.

Vodárny nechávají havárii v seznamu ještě hodiny po odhadovaném konci. Portál proto po něm píše „mělo být hotovo“, a ne že voda neteče ani že teče.
Mlčení zdroje, který neodpovídá, nevydává za klid.

**Zatím ne:** Náhlé poruchy elektřiny (ČEZ Distribuce je nabízí jen přes neoficiální adresu nebo smluvní API, obcím dává banner s plánovanými), poruchy
tepla (v prosinci 2026 žádná nebyla, tvar výpisu neznáme) a plyn (web GasNet automatické čtení odmítá). Čísla domů z příloh vodáren (XLSX).

## 53. Vzhled podle grafického manuálu města

**Co:** `portal.znacka` umí vedle hlavní barvy i barvu odkazů, textu a světlých ploch, barvy Kalendáře, písmo Roboto, seříznutý roh záhlaví a patičky
a druhý řádek vedle loga. Všechno jde nastavit v administraci na stránce **Vzhled** s náhledem, i nahrát vlastní logo a ikonu do telefonu. Vzor pro
Ústí má vzhled podle manuálu města (2023); tlačítko **Převzít připravený vzhled** ho nastaví najednou. Bez nastavení web vypadá jako dřív.

**Proč:** Projekt města má vypadat jako město. Manuál předepisuje modrou `#212855`, pro weby `#3273bf` a `#00818e`, písmo Louka PRO, nebo pro weby
Roboto, které je zdarma, a seříznutí 27°. Značka městské služby je „Ú“, vedle něj název služby a pod ním „Ústí nad Labem“.

Barvu, která by se špatně četla, portál neuloží (WCAG: odkazy 4,5 : 1, text 7 : 1). Odkaz na světlé ploše dostane sám nejbližší tmavší odstín,
protože `#3273bf` je na ní málo kontrastní. Nahrané SVG nesmí mít skripty ani odkazy ven a samo otevřené nic nespustí.
Logo jde nahrát tak, jak ho grafik exportuje (SVG, PNG, WebP, JPG až 80 milionů bodů): jednobarevné pozadí a okraje portál odstraní a zmenší ho.

**Zatím ne:** Louka PRO (placená licence). Značka města v repozitáři není, nahraje ji správce, až ji město povolí. Na obrázcích pro sdílení je
s vlastním logem jen název portálu.

## 54. Prohlášení, kdo za webem stojí

**Co:** Stránka **Prohlášení** v administraci: text patičky, popis webu, „Kdo za tím stojí a proč“ a poznámka u Nahlásit chybu jako volný text
(`portal.paticka`, `popis`, `o_projektu`, `nahlasit`). Kdo nechce začínat od nuly, vloží si vzor pro nezávislý projekt, projekt s podporou města, nebo
projekt města a upraví ho. Dokud texty nikdo nenapíše, patička se skládá z `provozovatel` a `oficialni` jako dřív.

**Proč:** Portál začíná jako nezávislý, pak ho může město podpořit a nakonec převzít. Texty o tom byly na čtyřech místech a dvě věty byly v kódu.
Přepínač se dvěma stavy na to nestačil a formulace si má určit provozovatel.

Zaškrtávátko **Web provozuje město** (`portal.oficialni`) už žádný napsaný text nemění. Zůstalo kvůli stránce Přístupnost: město je povinný subjekt podle
zákona č. 99/2019 Sb.

## 55. Telefon, tablet a přístupnost

**Co:** Kontrola 36 stránek na jedenácti velikostech od 320 do 2560 bodů a podle ní:
- **Telefon:** nižší hlavička s menším nadpisem. Obvody, druhy v Kalendáři a zdroje na úvodu jsou v jednom řádku, který se posouvá prstem. Filtr usnesení
  je dva krát dva. Ulice začíná se zavřenými dlaždicemi. V grafu rozpočtu jsou celé miliony, přesná čísla po klepnutí.
- **Tablet:** seznam kalendáře je vedle měsíce, karty úřední desky na celou šířku. **Telefon na šířku:** nižší lišta i hlavička.
- **Menu:** tenké čáry mezi položkami, položka pod myší je vidět. Na telefonu má každá oblast linku a každá stránka oddělovač, na tabletu jsou dva sloupce
  a tlačítko Zavřít zůstává nahoře.
- **Klávesnice:** z otevřeného menu fokus neutíká na stránku pod ním, rámeček fokusu je všude celý.
- **Větší písmo:** web se řídí velikostí písma nastavenou v prohlížeči. Oblasti se pak dřív
  schovají do tlačítka Menu. Do dvou řádků se horní lišta neláme nikdy.

**Proč:** Hlavička a filtry na telefonu zabíraly na výšce 844 bodů až 700 z nich, takže bez posunutí nebylo vidět, co stránka říká. Velikost písma
v bodech přebíjela nastavení lidí, kteří hůř vidí. Tlačítka na telefonu zůstala vysoká 44 bodů.

Zpráva, kterou město označí budoucím datem, je v Novinkách u dne, kdy přišla. Dřív by stála nahoře až do toho data.

**Zatím ne:** zkouška s odečítačem obrazovky a s lidmi, kteří ho používají. Automatická kontrola najde jen část překážek.

## 56. Můj přehled: co se děje, co se chystá a co je nového

**Co:** Stránka po výběru ulic ukazuje tři věci: **Právě teď** (výpadky a uzavírky), **Co vás čeká** (odstávky, lhůty, akce a uzavírky na 30 dní) a **Co je
nového**. Vedle je, jak si je nechat posílat:
- **Upozornění do telefonu a počítače.** Výpadek, který běží nebo začne do 24 hodin, do půl hodiny, ostatní jednou ráno. Den před odstávkou připomínka.
  Mezi 21. a 7. hodinou nic.
- **Ranní souhrn e-mailem** (`petka.ulice.odbery`), jen když je v něm co číst. Adresa platí až po potvrzení, každý e-mail má odkaz na změnu a odhlášení.
- **RSS** zůstává pro čtečky.

Každá ulice se při rozesílání prohledá jednou, i když ji sleduje víc lidí: kolo pro 300 zkušebních odběratelů trvalo 0,7 s místo 5,2 s.

Kromě ulic jde sledovat i novinky z celého města. Obojí se zapíná v `/admin/upozorneni`, klíče vytvoří tlačítko a poštu jde předem vyzkoušet.

**Proč:** Dřív byla stránka nastavením odběru a co se v ulici děje, neukázala. Upozornění navíc šla zapnout jen z terminálu, takže je nikdo neměl. E-mail je pro ty,
kdo upozornění v prohlížeči nechtějí nebo nemůžou: na iPhonu si k nim člověk musí portál přidat na plochu.

**Jak je to s údaji:** U upozornění se ukládá adresa prohlížeče, u souhrnu e-mail, k tomu výběr a co už bylo posláno. Odhlášením se vše maže. Kdo zadá cizí adresu, nic
nezmění, dokud to její majitel nepotvrdí. Odkaz z e-mailu sám nic neprovede, potvrzuje se tlačítkem, protože odkazy v poště otevírají i antiviry. Otevření ani
klepnutí se neměří. Správce vidí jen počty.

**Zatím ne:** WhatsApp a SMS. Platí se za každou zprávu a portál by musel ukládat telefonní čísla. Čtení odražených e-mailů: adresa se smaže, až když ji server
pětkrát po sobě odmítne rovnou při odeslání.

## 57. Mazání záloh a co zabírá místo

**Co:** Na stránce Zálohy jde zálohy zaškrtnout a smazat. Portál se nejdřív zeptá, řekne, kolik se uvolní a kolik záloh zbude, a varuje, když by nezbyla žádná.
Volí se i kolik jich na serveru nechávat (`zalohy.nechat`, výchozí 7). Pod seznamem je, kolik zabírá databáze, zálohy, stažená PDF a mapa a kolik je volno.

**Proč:** Zálohu dělá portál denně a skript pro automatické nasazování před každou novou verzí. Zbavit se jich šlo jen z terminálu. Z přehledu místa je hned vidět, jestli
mazání záloh vůbec pomůže.

**Zatím ne:** úklid systému a Dockeru. Portál k nim z bezpečnostních důvodů nemá přístup, zůstává na serveru.
