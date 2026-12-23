# Slovník

Pojmy portálu. Kód, konfigurace, testy a dokumentace používají tyhle názvy. Rozhodnutí za nimi jsou v
[docs/adr/](docs/adr/).

## Území

- **Portál** – jedna instalace pro jedno město: jeden soubor konfigurace, jedna databáze, jeden nebo víc webů (domén).
- **Obec** – město, pro které portál je (`uzemi.obec`), s kódem RÚIAN a IČO.
- **Obvod** – městský obvod nebo městská část (`uzemi.obvody`). Město je mít nemusí; bez nich portál o obvodech nemluví.
- **Jednotka** (`unit`, `jednotka`) – obec nebo obvod, tedy to, čemu data patří. Stránky ukazují jednotku podle domény
  (`uzemi.weby`), API je za celé město a zužuje ho `?obvod=` (ADR 0002).
- **Vlastní** (`vlastni`, `jen_jednotka`) – oznámení nebo usnesení jednotky, které patří zobrazený web, ne celého města.
  Starší název v API je `mo5`.
- **Orgán** – zastupitelstvo, rada nebo jiný sbor, který rozhoduje (`organy`), patří jedné jednotce.

## Sekce a data

- **Sekce** – část portálu, která odpovídá na jednu otázku (Usnesení, Úřední deska, Rozpočet…). Vestavěná má vlastní kód,
  vlastní (`typ: seznam`) vznikne jen konfigurací nad záznamy.
- **Zdroj** – odkud se data berou a jak se převádějí na záznamy (`zdroje`): adresa, formát, mapování polí, rozvrh (ADR 0004).
- **Záznam** – jedna položka zdroje ve společném tvaru: název, odkaz, datum, místo, jednotka a vlastní pole.
- **Úloha** – příkaz spouštěný podle rozvrhu (`petka beh <úloha>`), její **běh** se zapíše do tabulky `beh`.
- **Hlídač** – kontrola, že všechny úlohy doběhly včas.

## Usnesení

- **Jednání** – jedno zasedání orgánu, jeden nebo víc dokumentů.
- **Usnesení** – rozhodnutí orgánu s číslem. Nepřijatý návrh usnesením není, i když číslo má.
- **Prezence** – kdo na jednání byl. Kde zápis jména hlasujících neuvádí, je hlas odhad z ní a web to říká.

## Úřední deska

- **Oznámení** – položka úřední desky (obce nebo obvodu).
- **Karta** – srozumitelné převyprávění oznámení, píše ho jazykový model a kontroluje druhý. Stavy: draft → published /
  rejected ([docs/karty-desky.md](docs/karty-desky.md)).
- **Semafor** – výsledek kontroly karty: spolehlivé, buďte obezřetní, něco je špatně.

## Rozpočet

- **Oblast** – oddíl rozpočtové skladby (první dvě číslice paragrafu), s lidským názvem.
- **Účel** – paragraf rozpočtové skladby, s lidským názvem.
- **Položka** – druhové třídění (5169 služby, 6121 stavby…).
- **Plán** – rozpočet po změnách během roku. **Utraceno** – skutečnost; u běžícího roku „utraceno zatím“.
- **Kapitola** – vlastní třídění rozpočtu úřadu; ve státním výkazu není.

## Mapa a místa

- **Místo** – bod z OpenStreetMap v exportu `/api/v1/mista` (obchod, lékárna, stojan na kola, kontejner…), licence ODbL.
- **Uzavírka** – událost z NDIC, která omezuje provoz ve městě.
