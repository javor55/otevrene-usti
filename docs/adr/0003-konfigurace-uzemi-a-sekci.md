# 0003 – Konfigurace území a sekcí

Datum: 19. 12. 2026 · Stav: přijato · Navazuje na 0001 a 0002

## Kontext

Portál vznikl pro MO Pardubice V a území (obvody, kódy RÚIAN, domény), počty mandátů, název
a zdroje měl zapsané v kódu. Fork Otevřené Ústí chce jeden kód pro libovolné město: s obvody,
bez nich, později kraj ([plán](../PLAN-UNIVERZALNI.md)).

## Rozhodnutí

- Jedno nasazení = jedno území popsané jedním YAML souborem (`petka.config`). Soubor:
  `PETKA_CONFIG`, jinak `config/portal.yaml`, jinak `config/priklady/pardubice-mo5.yaml`.
- Modely konfigurace (Pydantic) jsou jediný zdroj pravdy; JSON Schema se z nich generuje
  (`petka config schema` → `config/schema.json`) pro webový editor a editory s YAML LSP.
- Území: `obec`, volitelně `obvody` (id volí konfigurace, ne `moN`), `weby` (domény a o které
  jednotce web je; web může být o obvodu i o celé obci). `?obvod=` se validuje proti `obvody`.
- Orgány (`organy`) nesou počet mandátů; kvorum = nadpoloviční většina.
- `sekce.<slug>`: zapnutí, adaptér, rozvrh a parametry zdroje. Parametry obvodu pro adaptéry
  (`deska_district_id`, `gordic`) jsou v `obvody[].parametry`, ne v modelu území.
- Tajné hodnoty nejsou v souboru; `${NAZEV}` se nahradí proměnnou prostředí.
- Testy běží s konfigurací Pardubic: ta je regresní kontrolou, že se chování nezměnilo.

## Důsledky

- `obvody.py` už nemá konstanty Pardubic; `obvody.MO5` nahrazuje `obvody.BY_ID["mo5"]`.
- Sekce zatím přepínač `zapnuto` nečtou a adresy zdrojů mají v kódu: to je fáze F3 a F4.
