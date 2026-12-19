# 0004 – Univerzální zdroje a společný model záznamů

Datum: 19. 12. 2026 · Stav: přijato (směr) · Navazuje na 0003

## Kontext

Každá sekce převzatá z Otevřené Pětky je napsaná pro jeden konkrétní zdroj Pardubic. Portál má
jít nasadit pro libovolné město a správce má přidávat libovolné zdroje (API, soubory, weby,
PDF) bez programování ([plán, kap. 3](../PLAN-UNIVERZALNI.md#3-univerzální-zdroje-dat-jádro-přestavby)).

## Rozhodnutí

- Každý zdroj vyrábí **záznamy** ve společné tabulce (druh, titulek, text, odkaz, čas, místo,
  obvody, atributy, odvozeno). Hledání, novinky, mapa, API, MCP a otevřená data pracují nad
  záznamy, takže nový zdroj se v nich objeví bez kódu.
- Tři úrovně zdrojů: **A** deklarativní konektor (formát + mapování polí v konfiguraci),
  **B** AI extrakce (schéma polí v konfiguraci, výsledek vždy `odvozeno`, kontrola semaforem),
  **C** Python plugin (entry point `petka.zdroje`) pro to, co A ani B nezvládnou.
- Jádro neobsahuje nic specifického pro jedno město. Pardubické zdroje se přesunou do pluginu
  `petka-pardubice`; Pardubice jsou jen příklad konfigurace.
- Specializované sekce (usnesení, rozpočet, parkování) si ponechají vlastní tabulky, ale své
  položky zapisují i jako záznamy.
- Obecné sekce (seznam, mapa, kalendář, tabulka) nad vybranými zdroji jdou vytvořit v konfiguraci.

## Důsledky

- Nová migrace s tabulkou záznamů a indexem pro hledání (fulltext + embedding).
- Admin potřebuje „Vyzkoušet zdroj“ (náhled záznamů před uložením).
- Rozdíl oproti upstreamu výrazně roste (viz rizika v plánu).
