# 0005 – Projekt je `otevrene-mesto`, balíček zůstává `petka`

Datum: 23. 12. 2026 · Stav: přijato

## Kontext

Portál vznikl jako Otevřená Pětka (MO Pardubice V). Dnes je pro kterékoli město, ale balíček v kódu, příkaz a část názvů
v databázi se pořád jmenovaly podle ní.

## Rozhodnutí

- Projekt (`pyproject.toml`) a to, čím se portál představuje cizím serverům, je `otevrene-mesto`.
- Příkaz jde spustit jako `otevrene-mesto` i `petka` (a původní `usneseni`), dokumentace píše kratší `petka`.
- Balíček v kódu zůstává `petka` (`src/petka`).

## Důvod

Přejmenování balíčku by změnilo stovky importů bez užitku pro lidi, znemožnilo by přebírat opravy z původního projektu
(`git cherry-pick`) a rozbilo by skripty a rozvrhy, které příkaz volají. Jméno je zároveň uznání původu.

## Důsledky

Návštěvník ani správce se slovem „petka“ potká jen v příkazové řádce. Nové názvy v konfiguraci, API a databázi se podle
původního portálu nepojmenovávají.
