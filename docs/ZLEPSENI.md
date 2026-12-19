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

**Zatím ne:** ikony PNG (favicon.ico, ikona na plochu telefonu) jsou pořád pětka; vygenerovat je
z konfigurace je další krok. Barva se nekontroluje na kontrast; tmavší odstín odkazů je výpočet,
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
