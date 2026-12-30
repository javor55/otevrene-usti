# Zdroje dat pro Ústí nad Labem (F0)

Stav průzkumu: 19. 12. 2026. Ověřené = ověřeno dotazem na zdroj, ne jen z odkazu.

## Území (ověřené)

| Jednotka | Kód RÚIAN | IČO |
|---|---|---|
| Statutární město Ústí nad Labem | obec 554804 | 00081531 (ARES) |
| Ústí nad Labem-město | MOMC 567892 | doplnit |
| Ústí nad Labem-Neštěmice | MOMC 502081 | doplnit |
| Ústí nad Labem-Severní Terasa | MOMC 501298 | 06216137 (Portál veřejné správy) |
| Ústí nad Labem-Střekov | MOMC 502316 | doplnit |

Kódy RÚIAN z prohlížecí služby ČÚZK (vrstva 12 Obec, vrstva 8 MOMC).

## Sekce

| Sekce | Zdroj | Stav | Poznámka |
|---|---|---|---|
| Úřední deska města | https://www.usti.cz/cz/uredni-portal/sprava-mesta/uredni-deska/ | **jen HTML** | export OFN (JSON) na webu nenalezen; katalog NKOD při průzkumu neodpovídal, ověřit znovu. Přílohy: `components/magul/udelisa/priloha.php?did=…&pid=…`. Bez OFN je potřeba HTML adaptér. |
| Úřední desky obvodů | weby obvodů: mesto-ul.cz, nestemice.eu, severni-terasa.cz, strekov.cz | neověřeno | podle vyhledávání mají obvody v NKOD datové sady úředních desek (JSON) – ověřit downloadURL |
| Usnesení ZM | https://www.usti.cz/cz/uredni-portal/sprava-mesta/mesto-jeho-organy/zastupitelstvo-mesta/pozvanky-usneseni-zm.html | PDF | dokumenty na `https://rmzm.mag-ul.cz/sflf/get.php?id=<hash>`; název např. „25. ZM Usnesení 473/25Z/26-488/25Z/26 (31.8.2026)“. ZM má **37 členů** (uvedeno na webu). Zápisy: `.../zapisy-z-jednani-zm.html` |
| Usnesení RM | https://www.usti.cz/cz/uredni-portal/sprava-mesta/mesto-jeho-organy/rada-mesta/pozvanky-usneseni-rm.html | PDF | web uvádí 9 členů rady (ověřit počet mandátů); zápisy `.../zapisy-z-jednani-rm.html` |
| Jmenovité hlasování | https://www.usti.cz/cz/uredni-portal/sprava-mesta/mesto-jeho-organy/zastupitelstvo-mesta/zapisy-z-jednani-zm.html | PDF, **napojeno 28. 12.** | „Hlasování N. ZM“ = `usti.cz/files/rm-zm/h{NN}zm{YYYY}.pdf` od 2. zasedání 21. 11. 2022; 559 hlasování, součty sedí u všech |
| Rozpočet | https://monitor.statnipokladna.gov.cz/ucetni-jednotka/00081531/prehled | **ověřený odkaz** | město samo odkazuje na Monitor státní pokladny → obecný adaptér `statnipokladna` (použitelný pro každou obec) |
| Smlouvy | Registr smluv podle IČO 00081531 | obecné | adaptér `registr-smluv` |
| Místa | OpenStreetMap (Overpass), oblast obce 554804 | obecné | |
| Ulice, obvody | RÚIAN | obecné | |
| Uzavírky | NDIC | obecné | filtr podle polygonu obce |
| Mapa | výřez Protomaps | obecné | nový `usti.pmtiles` |
| Mapový portál města | https://www.usti.cz/mapovy-portal/mapove-aplikace.html | neprozkoumáno | možné zdroje vrstev (parkování, čištění…) |
| Podněty, parkování, čištění, odpady | – | neprozkoumáno | |

## Závěry pro plán

1. Pro start Ústí jsou hned použitelné obecné adaptéry: rozpočet (Monitor SP), smlouvy,
   místa, ulice, uzavírky, mapa.
2. Úřední deska města potřebuje buď nalezený export OFN, nebo HTML adaptér.
3. Usnesení: zdroj je jasný (PDF přes `rmzm.mag-ul.cz`), náročnost určí formát hlasování.

---

## Inventura 20. 12. 2026 (hloubkový webový výzkum)

Výzkum podle [PROMPT-ANALYZA-USTI.md](archiv/PROMPT-ANALYZA-USTI.md). Stavy: **ověřeno** = výzkum
viděl data, **odkaz** = adresa doložená, obsah neviděl, **nenalezeno**. Ve sloupci *Konfigurace*
je, co z toho je v `config/priklady/usti.yaml`.

### Opravy a upozornění k výsledku

- **NKOD `00277819/998413780` není deska Severní Terasy**, ale Dvora Králové nad Labem (výzkum
  to sám cituje). Nepoužívat. OFN export desky se nenašel u města ani u žádného obvodu.
- **Zrušení městských obvodů – ověřeno.** Výpis usnesení ZM 12/2Z/26 ze 14. 12. 2026 (sken na
  desce magistrátu, rubrika Různé, vyvěšeno 15. 12. 2026, zdroj `deska-ruzne` ho sám stáhl): ZM
  rozhodlo zrušit všechny čtyři obvody **ke dni 30. 4. 2027**. Zrušení padá, bude-li do 30 dnů od
  zveřejnění podán návrh na místní referendum v obvodu. Do 31. 3. 2027 má primátor předložit
  stav převodu agend, případně návrh jiného termínu. Postup v konfiguraci: do 30. 4. 2027 nic
  neměnit; potom z `uzemi.obvody` obvody odebrat (portál umí obec bez obvodů) a jejich zdroje
  `deska-*` a `zpravy-*` obvodů vypnout (`zapnuto: false`), stažené záznamy zůstanou.
- Obvody nemají vlastní IČO (všechny 00081531); Registr smluv a Monitor je slučují s městem.
  IČO 06216137 u Severní Terasy v konfiguraci je třeba ověřit.
- Weby obvodů 24. 12. 2026 nepřijímaly spojení z cloudových serverů, z běžného prohlížeče fungovaly (o den dřív šly stáhnout
  i z cloudu). Server portálu proto raději v Česku ([NASAZENI.md](NASAZENI.md#1-co-budete-potřebovat)).
- `nestemice.cz` **není** web obvodu (generované zprávy); oficiální je `nestemice.eu`.

### Zdroje

| Oblast | Zdroj | Formát | Stav | Konfigurace |
|---|---|---|---|---|
| Úřední deska | weby 4 obvodů `…/cz/uredni-deska/` (stejná šablona: řádky `div.news-item` Vyvěšeno, Sejmuto, Dokument) | HTML | **vyzkoušeno 20. 12.** (35–127 položek) | `deska-mesto`, `-nestemice`, `-terasa`, `-strekov` |
| Úřední deska | magistrát po rubrikách `usti.cz/…/uredni-deska/<rubrika>/` | HTML | **vyzkoušeno 20. 12.** (výběrová řízení teď prázdná) | `deska-vyhlasky`, `-prodeje`, `-rozpocet`, `-ruzne`, `-vyberova-rizeni`; dražby ne (jména dlužníků) |
| Usnesení ZM, RM | `usti.cz/…/pozvanky-usneseni-zm.html`, `…-rm.html`; PDF `rmzm.mag-ul.cz/sflf/get.php?id=<sha1>` (nové), `usti.cz/files/rm-zm/{NN}zm{YYYY}.pdf`, `z{NN}zm{YYYY}.pdf` (zápisy) | HTML + textové PDF | **sběr vyzkoušen 20. 12.** (163 dokumentů ZM a RM, pozvánky vynechány); `rmzm.mag-ul.cz` z tohoto prostředí resetuje TLS spojení, stažení PDF ověřit jinde | `organy[].zapisy` (stránky, `vzor` názvu odkazu, `cislo`); PDF bez hlasování rozdělí `split_plain` (ověřeno na 10. ZM 2023: 18 usnesení, uloženo do databáze a zobrazeno na stránkách jednání i usnesení) |
| Hlasování | ZM: v usneseních a zápisech jen součty, jména v samostatném PDF „Hlasování“; RM jmenuje zdržené a proti; ZMO bez hlasování | PDF | **napojeno 28. 12.** | `organy[].clenove` (ZM, RM) |
| Zastupitelé, rada, výbory, účast | `usti.cz/…/zastupitelstvo-mesta/`, `…/rada-mesta/`, `…/ucast-jednanich.html` (vrací PDF), videa na YouTube | HTML + PDF | **napojeno 28. 12.** | `organy[].clenove` |
| Čísla usnesení | ZM `473/25Z/26`, RM `86/6R/19` (od 2019), dříve `\d+/\d{2}` | | ověřeno | pro parser F7 |
| Usnesení obvodů | ZMO a RMO: `mesto-ul.cz/cz/zastupitelstvo/usneseni-zmo/`, `…/cz/rada/usneseni-rmo/`; stejně `nestemice.eu`; `strekov.cz/cz/zastupitelstvo/usneseni-zmo/usneseni-zastupitelstva.html`, `…/cz/rada/usneseni/usneseni-rady.html`; Severní Terasa od 11/2022 přes `rmzm.mag-ul.cz` (jako město) | textové PDF bez hlasování, čísla `187/21Z/26` | **sběr vyzkoušen 20. 12.** (8 orgánů, 694 dokumentů; Město, Neštěmice a Střekov stažení, rozdělení a zobrazení ověřeno) | `organy` `zmo-mesto` … `rmo-strekov`; členů ZMO/RMO: Město 21/7, Neštěmice 15/5, Terasa 15/5, Střekov ?/5 (složení ZMO na webu je z 2014, nastaveno 15). Neštěmice 2014 jen .docx (přeskočeno). Starší PDF Terasy (2014–2022) obsahují jména kupujících a dlužníků, vzor je nebere; Střekov anonymizuje |
| Rozpočet | Monitor státní pokladny (IČO 00081531 a IČO příspěvkových organizací) | API, CSV, XML | ověřeno 23. 12. (20. 12. byl mimo provoz) | **napojeno**: sekce Rozpočet, adaptér `monitor` ([rozpocet-reserse.md](archiv/rozpocet-reserse.md)) |
| Rozpočty obvodů | rubriky „Rozpočet…“ na deskách obvodů (přílohy PDF) | PDF | ověřeno | přijdou s deskami obvodů |
| Smlouvy | Registr smluv, dump `data.smlouvy.gov.cz/index.xml` (filtr IČO) | XML | odkaz | potřebuje filtr podle IČO (velké měsíční soubory) |
| Zakázky | město E-ZAK `zakazky.usti.cz/profile_display_2.html` (`?page=N`); ÚMO město a Střekov Tender arena; Sev. Terasa uverejnovani.cz | HTML | **vyzkoušeno 20. 12.** (město, 15 na stránce; zakázka = `<tbody>` o dvou řádcích) | `zakazky-mesto` |
| Faktury, objednávky | – | – | nenalezeno | žádost dle 106 |
| Uzavírky | NDIC (`mobilitydata.rsd.cz`), Portál krizového řízení ÚK `pkr.kr-ustecky.cz/pkr/dopravni-situace/?p=N` | DATEX II, HTML | odkaz / ověřeno | NDIC už má sekce Uzavírky; PKR je za celý kraj a zdroj zatím neumí filtrovat řádky |
| MHD | DÚK `tabule.portabo.cz/api/v1-tabule` (GTFS, GTFS-RT), DPmÚL bez vlastního GTFS | API | odkaz | později |
| Parkování | MSÚL, jen texty a ceníky | HTML | ověřeno | – |
| Čištění, zimní údržba | usti.cz dopravní portál, starší ArcGIS Online | HTML | odkaz | – |
| Ovzduší | ČHMÚ stanice UULK, UULM, UULV (`opendata.chmi.cz`) | JSON | odkaz | později |
| Odpady | `odpady.usti.cz`, kalendář OŽP; 400 stanovišť bez souřadnic | HTML, PDF | ověřeno | – |
| GIS města | ArcGIS Server `mapy.usti.cz/server/rest/services/Ostatni/Ostatni/MapServer` (50 vrstev: úřady, školy, hřiště, zastávky, zeleň 2009, cyklotrasy…), `UPD/`, `UAP/`; `…/query?where=1=1&outFields=*&outSR=4326&f=geojson`, max 2000 objektů | GeoJSON | **vyzkoušeno 20. 12.** (vrstva 23: 91 hřišť, pole NAZEV, VYBAVENI, POVRCH, PROVOZOVATEL, FOTO_1…) | `hriste` |
| Investice | mapová aplikace Významné projekty (`mapy.usti.cz/APPS/projekty/`, metadata `MetadataLegendy/SluzbyVrstvyPodklMapy.aspx?kod=82&typ=wab`) | ArcGIS | ověřeno katalog | najít REST službu v metadatech |
| Akce | kalendář `usti.cz/cz/volny-cas/kalendar-akci.html` (RSS?), Knihovna ÚK RSS | HTML, RSS | odkaz | ověřit adresu RSS |
| Voda | SčVK `scvk.cz/vodovody-a-kanalizace/odstavky-a-havarie/` (`havarie/`, `planovane-odstavky/`), celý kraj, ulice v detailu | HTML | **vyzkoušeno 30. 12.** Mapa `uap.scvk.cz` nezkoušena | `voda-havarie`, `voda-odstavky` |
| Teplo | ČEZ Teplárenská, letní odstávky po ulicích; poruchy na `…/podpora/poruchy` | HTML | **vyzkoušeno 30. 12.** Tvar poruch neznámý | `teplo-letni` |
| Elektřina | odstávky na úředních deskách; ČEZ Distribuce má banner pro obce (datovou schránkou) a API pro registrované | HTML | z desek | – |
| Zprávy | aktuality města `usti.cz/cz/rss-kanal-statutarniho-mesta-usti-nad-labem.html`, obvodů `…/cz/rss-kanal.html` (WebJET, 10 posledních) | RSS | **vyzkoušeno 20. 12.** (Střekov má v kanálu neošetřené `&`, čtečka to snese) | `zpravy-mesto`, `zpravy-umo-mesto`, `-nestemice`, `-terasa`, `-strekov`; autor (jméno, e-mail) se neukládá |
| Zprávy do mobilu | Munipolis města `usti.munipolis.cz/rss` (asi 47 zpráv za dva měsíce) | RSS | **vyzkoušeno 24. 12.** Účty obvodů (`mesto-ul.`, `strekov.munipolis.cz`) skončily 18. 12. 2026, město je sloučilo do svého | `zpravy-munipolis` |
| Podněty | Munipolis, `…/vypis-podnetu-a-zavad` | HTML | ověřeno | **ne**: v textech jména občanů; odpovědi „Vyřešili jsme pro vás“ se z RSS vynechávají |
| Volby | ČSÚ v NKOD | CSV, XML | odkaz | – |

Licence: weby města, GIS ani profil zadavatele otevřenou licenci neuvádějí. Na portálu se
proto ukazuje jen titulek, datum a odkaz na originál (jako dosud u desky); export záznamů
jako otevřených dat se bez `licence` u zdroje nedělá.

### Doporučené žádosti (106/1999 Sb.)

1. Adresa exportu úřední desky podle OFN (systém EUD) a archivace desek rušených obvodů.
2. Jmenovité hlasování ZM ze systému v sále, CSV/JSON (dnes jen PDF; prázdné hlasy rozlišit na nepřítomen a nehlasoval).
3. Faktury, objednávky a dotace jako pravidelný CSV export.
4. Otevřená licence pro služby `mapy.usti.cz` a vrstvy stanovišť odpadu, čištění, parkovacích zón.
5. Adresa XML exportu profilu zadavatele E-ZAK (VVZ 512989).

