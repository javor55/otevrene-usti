# Úřední deska „pro lidi“ – autonomní karty se semaforem

Každé oznámení, které se týká území portálu, dostane kartu v běžné češtině: co se děje, kde,
kdy, koho se to týká a co s tím můžete udělat do kdy, s obrázkem tam, kde pomůže (výkres nebo
fotka z přílohy, letecký snímek ČÚZK s vyznačeným místem, mapa, značky, graf rozpočtu). Karta jde
ven bez člověka, pokud obstojí v kontrole. Kód: `src/petka/uredni_deska/digest.py` a `score.py`.

## Denní běh

Úloha `deska-karty` (`petka deska-auto`) běží čtyřikrát denně ([rozvrh](PROVOZ.md#úlohy)). Potřebuje klíč k jazykovému modelu
([NASAZENI.md](NASAZENI.md#která-ai)); bez něj deska ukazuje oznámení v úředním znění. Které desky karty dostanou, určuje
`sekce.uredni-deska.zdroje`. Kartu píše model `LLM_DESKA_MODEL`, kontroluje ji silnější `LLM_REVIEW_MODEL`.

Karty leží v datovém svazku (`uredni_deska/` v `DATA_DIR`), ten je zdroj pravdy; na konci běhu se načtou do databáze a hned jsou na
webu. Karty přiložené k obrazu (`sekce.uredni-deska.karty`) jen naplní prázdný svazek při nové instalaci a nikdy nepřepíšou kartu, která už tam je.

Po každém běhu přijde upozornění (ntfy, když je nastavené): kolik karet vyšlo, které čekají a co selhalo. Čekající jsou v
**/admin/deska**, z příkazové řádky `petka deska-cekajici`.

Stav `pripojeno` znamená, že druhá úřadovna (město nebo obvod) vyvěsila kopii oznámení, které už vydanou kartu má. Kopie se
připojí ke kartě a nová nevznikne.

## Semafor

Kontroluje silnější model než ten, který kartu napsal, protože kontrola rozhoduje, co vyjde bez člověka. Kartu po napsání přečte druhý, nezávislý běh modelu a porovná ji s originály i s obrázky z karty.
Známkuje 0–5 přesnost, úplnost, srozumitelnost a obrázky podle předem popsaných stupňů. Kód z toho
udělá jeden ze tří stavů (`score.py`):

| stav | kdy | co se stane |
|---|---|---|
| Spolehlivé | nic z níže uvedeného | karta vyjde sama |
| Buďte obezřetní | úplnost do 3, srozumitelnost nebo obrázky do 2 | čeká na člověka, důvod je u ní |
| Něco je špatně | přesnost pod 4; některý jiný rozměr do 1; osobní údaje v textu nebo na obrázku; špatné datum; neověřená lhůta; zavádějící tvrzení; obrázek jiného místa; oznámení mimo obvod; pokyny pro model v dokumentu | čeká na člověka |

Když karta není zelená a jde to napravit, model ji přepíše podle výtek a znovu se ohodnotí, karta se
napíše nejvýš třikrát (`MAX_ATTEMPTS`) a výtky se sčítají. Kontrola není úplně stálá, proto přepsaná karta
musí projít dvěma samostatnými čteními po sobě, aby neprošla náhodou. Pak buď vyjde, nebo čeká na **/admin/deska** v administraci portálu i s důvodem. Doručení
písemností jsou pevná šablona bez modelu, takže semafor nemají.

Semafor je na webu u každé karty. Po najetí nebo klepnutí bublina vysvětlí, že text přepsala a zkontrolovala AI, a ukáže výsledek po rozměrech. Pod kartou je věta, jestli
ji pustil člověk, nebo jen kontrola. Když kartu schválí člověk, semafor je zelený. Staré karty ohodnotí
`petka deska-score`; ty prošly člověkem, takže se u nich nic jiného nezmění a červený stav
se u nich na webu neukazuje, jen ho dostane redaktor ve výpisu. `deska-improve` je přepíše podle výtek: zelený
přepis kartu nahradí, jinak vydaná karta zůstane beze změny.

Doplňující poznámky:

- `deska-auto` vezme vyvěšená oznámení z databáze (bez `DATABASE_URL` nebo s `--z-webu` z veřejného
  API na `PUBLIC_URL`), sloučí balíčky (směrnice + přílohy,
  změna rozpočtu + tabulky) a stáhne přílohy. Hotové obrázky vznikají deterministicky.
- Kartu dostane každé oznámení, které na desce visí. Co už proběhlo, karta popíše v minulém čase;
  dlouhodobě vyvěšené dokumenty (rozpočet, závěrečný účet, směrnice) podle obsahu.

## Obrázky u úprav provozu

- **Fotka z ulice**: nejbližší 360° snímek z Panoramaxu do 40 m (CC BY-SA, autor uveden). Model
  vybere ze tří pohledů ten, na kterém místo opravdu odpovídá výkresu, a určí, kde stojí rušené
  značky a kam patří nové. Když si není jistý (nízká shoda), fotka „po změně“ nevznikne. Do fotky
  se značky jen kreslí (rušené přeškrtnuté, nové v panelu se šipkou ke sloupu), nic se negeneruje.
  V náhledu je u fotky zdůvodnění – ověřit, že sedí s výkresem.
- **Schéma stání** jen tam, kde výkres řadu stání opravdu ukazuje a dají se spočítat; model uvádí,
  podle čeho počty určil, a bez výkresu se schéma nikdy nekreslí. V náhledu je hned nad výkresem.
- 3D pohledy ani generované obrázky se nepoužívají.

## Co dělá člověk

Jen karty, které čekají, a případné stížnosti. Na stránce ukázky
**/admin/deska/<id>** (po přihlášení do administrace, [NASAZENI.md](NASAZENI.md), krok 8; vede na ni i
upozornění) jsou tlačítka **Vydat** a **Zahodit**: změní kartu na svazku, hned ji načtou do databáze a přejdou na další návrh.
Zahozené zůstanou jako `rejected` a znovu se nenavrhují. Kdo kartu vydal, je v jejím `digest.json`
(`approved_by`), na webu ani v API ne. Stejné stránky jsou i na `/radnice/uredni-deska/navrhy` pro
redaktory, které přihlašuje proxy (NASAZENI.md, krok 6).

Úpravu textu karty zatím dělá člověk s přístupem na server (úprava `digest.json` na svazku nebo
`petka deska-drafts <id>` a pak `deska-publish`, `deska-load`).

## Pravidla, která hlídá kontrola

- Žádné osobní údaje soukromých osob: jména žadatelů a adresátů, SPZ, čísla průkazů ZTP,
  data narození. Kontrola hledá jméno žadatele z textu („Žadatel: … – fyzická osoba“), SPZ
  a zmínky o narození. Fotky z příloh čte druhý běh modelu (čitelné SPZ, obličeje).
- Data a lhůty doslova z dokumentu. Dopočtené datum (konec lhůty pro připomínky) kontrola
  označí a druhý běh modelu výpočet zopakuje.
- Obrázky: jen výkresy/fotky z příloh úřadu, ortofoto ČÚZK (CC BY 4.0, uvedeno u obrázku),
  mapa OpenStreetMap a značky z Wikimedia Commons (`config/uredni_deska/znacky.yaml`).
  Žádné snímky z Mapy.com ani Google Street View (licence to nedovolují) a žádné generované
  obrázky.
