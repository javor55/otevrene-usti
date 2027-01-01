# Nasazení portálu: krok za krokem (pilot i ostrý provoz)

Návod vede od prázdného serveru k běžícímu portálu na vlastní doméně s HTTPS. Příklady jsou pro
Ústí nad Labem (`config/priklady/usti.yaml`), pro jiné město platí stejně, jen se konfigurace
připraví podle [NOVE-MESTO.md](NOVE-MESTO.md). Podrobnosti k plánovači:
[PROVOZ.md](PROVOZ.md).

Na konci je [kontrolní seznam před spuštěním](#10-kontrolní-seznam-před-spuštěním) a
[stav připravenosti pro Ústí](#11-stav-pro-ústí-prosinec-2026).

---

## 1. Co budete potřebovat

| Co | Doporučení | Poznámka |
|---|---|---|
| Server | Linux (Debian/Ubuntu), **2 vCPU, 4 GB RAM, 30 GB disk** | změřeno: web ~90 MB a databáze ~40 MB paměti v klidu, obraz asi 1 GB; s vlastním serverem pro vyhledávání podle významu (`EMBED_URL`) počítejte s +2–3 GB RAM |
| Docker | Docker Engine + Compose **2.24 nebo novější** | `docker compose version`; starší Compose nezná `!reset` v HTTPS sestavě |
| Doména | např. `otevreneusti.cz` | záznam A (a AAAA) na IP serveru |
| Porty | dovnitř 80 a 443 (443/udp pro HTTP/3), SSH | port 8080 ven nepouštět |
| Odchozí internet | weby města a obvodů, ČÚZK, OpenStreetMap a další zdroje | seznam v [kroku 9](#9-když-něco-nejde) |
| Klíč k AI (Claude, OpenAI, Mistral, Gemini) nebo vlastní Ollama | nepovinný | bez něj vše běží, jen chybí srozumitelné karty úřední desky a názvy či shrnutí usnesení (krok 3) |

**Kde má server stát.** Weby úřadů nemusí pouštět servery z ciziny nebo z velkých datacenter. U Ústí se 24. 12. 2026 weby
obvodů otevřely v běžném prohlížeči, ale z GitHub Codespaces a z dalšího cloudu ne. Vyberte proto raději server v Česku a
hned po přihlášení ověřte, že na zdroje dosáhne (`000` = spojení neprošlo):

```sh
for h in www.usti.cz www.mesto-ul.cz www.nestemice.eu www.severni-terasa.cz www.strekov.cz; do
  curl -s -o /dev/null -m 30 -w "$h %{http_code}\n" https://$h/cz/
done
```

**Vyzkoušet bez serveru** jde v GitHub Codespaces: na stránce repozitáře *Code → Codespaces → Create codespace*, v terminálu
postup z [README](../README.md#rychlé-spuštění) a v záložce *Ports* otevřít port 8080. Funguje i `/admin`. Hodí se na prohlídku, ne na
veřejný web: při nečinnosti se vypne a část zdrojů z něj nemusí být dostupná.

## 2. Příprava serveru

```sh
# Docker podle https://docs.docker.com/engine/install/ (balíček docker-ce + docker-compose-plugin)
sudo apt-get update && sudo apt-get install -y git
sudo usermod -aG docker $USER          # pak se odhlásit a přihlásit
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw allow 443/udp && sudo ufw enable

git clone https://github.com/javor55/otevrene-usti /srv/portal
cd /srv/portal
```

## 3. Proměnné prostředí: `.env`

```sh
cp .env.example .env
chmod 600 .env
openssl rand -hex 24      # vygeneruje heslo databáze; stejně ADMIN_TOKEN
```

`.env` obsahuje hesla, do gitu nepatří (je v `.gitignore`). Do konfigurace (`portal.yaml`) hesla
nepište: konfigurace je vidět v /admin a v historii verzí.

| Proměnná | Povinná | K čemu | Bez ní |
|---|---|---|---|
| `DB_PASSWORD` | **ano** | heslo databáze | sestava nenastartuje; **jen písmena a číslice** (jde do URL databáze), proto `openssl rand -hex` |
| `DOMENA` | pro HTTPS | doména portálu (krok 6) | HTTPS sestava nenastartuje |
| `ADMIN_TOKEN` | ne | zapne `/admin` (editor konfigurace, redakce karet úřední desky); náhodný řetězec, slouží jako heslo; aspoň 16 znaků | `/admin` je vypnutá (404); kratší token se odmítne a důvod je v logu webu |
| `TRUSTED_PROXIES` | jen s vlastní proxy | adresy nebo sítě proxy před webem, oddělené čárkou; jen od nich web převezme adresu návštěvníka (`X-Forwarded-For`) | `127.0.0.1`; s `docker-compose.https.yml` síť Dockeru |
| `REVIEW_PROXY_SECRET` | ne | zapne redakci čekajících karet úřední desky (krok 6); dlouhý náhodný řetězec, který zná jen web a proxy | redakce na webu není (404), zbývají příkazy `petka deska-cekajici`, `deska-publish`, `deska-reject` a `deska-load` |
| `ANTHROPIC_API_KEY` | ne | zpracování jazykovým modelem: karty úřední desky „lidsky“, názvy, shrnutí, témata a místa u usnesení | stránky fungují; deska ukazuje původní názvy oznámení, usnesení mají názvy z dokumentu |
| `LLM_BACKEND`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | ne | jiná AI než Claude, viz [Která AI](#která-ai); samotné `LLM_MODEL` vybere jiný model Claude | Claude, výchozí model v `src/petka/llm.py` |
| `EMBED_URL`, `EMBED_MODEL` | ne | vyhledávání podle významu: server s rozhraním `/v1/embeddings` (např. Ollama s modelem `bge-m3`, výchozí `EMBED_MODEL`); model musí vracet vektory o 1024 číslech, ověří to `petka model` | hledání jen podle slov (fulltext), funguje dobře, jen nenajde synonyma |
| `NDIC_URL`, `NDIC_USER`, `NDIC_PASSWORD` | ne | uzavírky silnic z NDIC (ŘSD), předplatné na dopravniinfo.gov.cz | sekce Uzavírky je prázdná, úloha se přeskočí |
| `SENTRY_DSN` | ne | hlášení chyb (Sentry / GlitchTip) | chyby jen v logu |
| `NTFY_URL`, `NTFY_TOKEN` | ne | upozornění na selhané úlohy (ntfy) | jen v logu a v tabulce `beh` |
| `KUMA_PUSH_URL` | ne | „jsem naživu“ pro Uptime Kuma | |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | ne | klíče upozornění v prohlížeči; obvykle nejsou potřeba, vytvoří je tlačítko v `/admin/upozorneni` | platí klíče z administrace |
| `SMTP_HESLO` | ne | heslo poštovního serveru pro ranní souhrn; obvykle se píše v `/admin/upozorneni` | platí heslo z administrace |
| `PORT` | ne | port webu bez HTTPS sestavy (výchozí 8080) | |

<details><summary>Další proměnné, které obvykle měnit nepotřebujete</summary>

| Proměnná | Výchozí | K čemu | Kdo ji nastavuje |
|---|---|---|---|
| `PUBLIC_URL` | `portal.url` z konfigurace | veřejná adresa portálu; **přebije konfiguraci** v odkazech, RSS, sitemapě, MCP i v kartách úřední desky. Nastavte jen u zkušebního nasazení na jiné adrese | správce |
| `DATABASE_URL` | `postgresql:///usneseni` | připojení k databázi | `docker-compose.yml` |
| `PETKA_CONFIG` | `config/portal.yaml` | soubor s konfigurací; když neexistuje, portál nenastartuje a řekne, co zkopírovat | `docker-compose.yml` |
| `DATA_DIR` | `data/` v repozitáři | datový svazek: stažená PDF, mezivýsledky modelu, exporty, mapa | `docker-compose.yml` |
| `CONFIG_HISTORY` | `historie/` vedle konfigurace | kam editor v `/admin` ukládá předchozí verze | správce |
| `OVERPASS_URL` | `overpass-api.de` | jiný server Overpass (místa z OpenStreetMap) | správce |
| `EMBED_QUERY_TIMEOUT` | `2` | kolik sekund hledání čeká na `EMBED_URL`, pak hledá jen podle slov | správce |
| `VAPID_SUBJECT` | adresa portálu | kontakt pro služby, které doručují upozornění do prohlížečů (`mailto:…` nebo adresa) | správce |
| `SENTRY_ENVIRONMENT` | `production` | označení prostředí v hlášení chyb, např. `pilot` | správce |
| `APP_VERSION` | prázdné | verze v hlášení chyb, např. číslo commitu | správce |
| `LLM_CLI_MODEL` | `opus` | model pro `LLM_BACKEND=claude-cli` (dávky z počítače s přihlášeným Claude Code) | vývojář |
| `DESKA_WORK` | `/tmp/petka-deska` | pracovní složka při psaní karet | vývojář |
| `ROZPOCET_NAHLED_TOKEN` | prázdné | heslo k náhledu pardubického rozpočtu | jen původní portál |

</details>

Úplnost obou tabulek hlídá test (`tests/test_deploy.py`).

### Která AI

Claude není povinný. Aplikace umí každou službu s rozhraním „chat completions“ jako OpenAI:

| Služba | `.env` |
|---|---|
| Claude (výchozí) | `ANTHROPIC_API_KEY=…` |
| OpenAI | `LLM_BACKEND=openai`, `LLM_MODEL=…`, `LLM_API_KEY=…` |
| Mistral | `LLM_BACKEND=mistral`, `LLM_MODEL=…`, `LLM_API_KEY=…` |
| Google Gemini | `LLM_BACKEND=gemini`, `LLM_MODEL=…`, `LLM_API_KEY=…` |
| Ollama (vlastní server) | `LLM_BACKEND=ollama`, `LLM_MODEL=…`, `LLM_BASE_URL=http://<server>:11434/v1` |
| vLLM a cokoli jiného | `LLM_BACKEND=openai`, `LLM_MODEL=…`, `LLM_BASE_URL=https://…/v1`, případně `LLM_API_KEY` |

**Gemini:** předplatné Google AI Pro nebo Ultra platí pro aplikaci Gemini, portál potřebuje **klíč API** z
[AI Studia](https://aistudio.google.com/apikey). K předplatnému ale Google dává měsíční kredit, který jde na placený klíč
uplatnit ([podmínky](https://aistudio.google.com/docs/google-ai-plans)). Bezplatný klíč stačí na zkoušku pár
oznámení, má ale nízké limity a [podmínky Googlu](https://ai.google.dev/gemini-api/terms) pro aplikace zpřístupněné lidem v EU
dovolují jen placenou službu. Pro veřejný portál tedy placený klíč. Model např. `gemini-3.8-flash`.

`LLM_MODEL` je název modelu, jak ho uvádí služba. Po nastavení vyzkoušet jedním dotazem:

```sh
docker compose run --rm web petka model                     # klíč, formát odpovědi, čeština
docker compose run --rm -v ./x.pdf:/x.pdf:ro web petka model --pdf /x.pdf     # i čtení přílohy
```

Další nastavení (nepovinné):

| Proměnná | K čemu |
|---|---|
| `LLM_DESKA_MODEL`, `LLM_REVIEW_MODEL` | jiný model na psaní karet úřední desky a na jejich kontrolu (u kontroly dejte ten lepší, rozhoduje o zveřejnění bez člověka) |
| `LLM_PDF` | jak posílat PDF: `text` (výchozí: text dokumentu, sken jako obrázky stránek), `obrazky` (vždy obrázky, model vidí i výkresy a mapy), `soubor` (celé PDF, jen služby, které to umí) |
| `LLM_PDF_STRAN` | nejvýš kolik stránek jako obrázky (výchozí 8) |
| `LLM_REASONING=1` | posílat hloubku přemýšlení (`reasoning_effort`), jen modely, které to umí |
| `LLM_TARIF=flex` | poloviční cena za pomalejší odpověď (u Gemini cíl 1–15 minut; umí i OpenAI, jen u některých modelů). Portálu to nevadí, model čte na pozadí. Když služba levnou kapacitu nemá, jde poslední pokus za běžnou cenu |
| `LLM_POPIS` | jak model jmenovat na stránce Soukromí: `Model\|provozovatel`, např. `Llama\|e-INFRA CZ` (v `.env` bez zpětného lomítka) |

- Každá odpověď se kontroluje proti schématu; která nesedí, na web se nedostane.
- Obrázky (skeny, karty desky s výkresem) potřebují model, který umí číst obrázky.
- **Gemini, kredit k předplatnému:** Google AI Pro a Ultra dávají každý měsíc kredit, který platí i pro placený API klíč.
  Vyzvedává se v AI Studiu ([postup](https://aistudio.google.com/docs/google-ai-plans#claim-api-credits)). Bezplatný klíč
  podmínky pro aplikace přístupné lidem v EU nedovolují.
- **Ollama:** v kontejneru není `localhost` váš server, proto `LLM_BASE_URL`. Zvyšte délku
  kontextu (`OLLAMA_CONTEXT_LENGTH=32768`), jinak se dlouhé dokumenty tiše oříznou.
- Texty na webu píšou jen „jazykový model“. Který to je a kdo ho provozuje, jmenuje podle nastavení stránka Soukromí.
- Prompty jsou odladěné na Claude. Jiný model nejdřív porovnejte na vzorku (asi 20 usnesení a
  20 oznámení), než ho pustíte bez dohledu. Už hotové výsledky se výměnou modelu nepřepočítají.

**Vyzkoušet přepis na pár oznámeních.** Klíč zapsaný v `.env` použije i plánovač: přepíše všechna vyvěšená oznámení a
zpracuje všechna usnesení. Na zkoušku ho proto dejte jen jednomu příkazu (`deska-…` je konec adresy oznámení na webu):

```sh
read -rs ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY        # vložit klíč, Enter; nikam se nezapíše
docker compose run --rm -e ANTHROPIC_API_KEY web petka deska-auto deska-ruzne-123 deska-ruzne-124
```

S jinou AI stejně, jen s proměnnými z tabulky výše (např. `-e LLM_BACKEND=gemini -e LLM_MODEL=… -e LLM_API_KEY`).

Karty, které prošly kontrolou, jsou hned na úřední desce, ostatní čekají v `/admin/deska`.

**Zapnout model natrvalo, nejdřív karty a pak usnesení.** S klíčem v `.env` se obojí rozběhne podle rozvrhu, proto napřed
v `/admin/ulohy`:

1. U *Usnesení a hlasování* (`update`) klepnout na **Pozastavit**.
2. Doplnit klíč a modely do `.env` a `dc up -d` (jediný krok v terminálu).
3. V části *Na zkoušku* spustit **Vyzkoušet jazykový model**, pak **Zkusit karty u 3 oznámení**. Výsledek řekne spotřebu
   a odhad tokenů na zbytek.
4. U *Úřední deska – karty pro lidi* **Spustit teď**. Postup a záznam jsou na stránce úlohy.
5. **Jen stáhnout usnesení**, potom **Zkusit usnesení ze 2 jednání**: zase spotřeba a odhad zbytku. Když cena vyhovuje,
   u `update` **Zapnout** a **Spustit teď**.

**Když dojde kredit** (nebo služba odmítne klíč, narazí na limit či má výpadek), úloha po pěti chybách po sobě skončí. Hotové
zůstane, dokumentům se pokus nepočítá a portál to za hodinu zkusí sám znovu, dokud služba neodpoví. Pokračuje tam, kde skončil.
Kdo dobil kredit a nechce čekat, klepne na **Spustit teď**. Upozornění přijde jen jednou za výpadek.

**Kolik stojí model.** Platí se podle spotřebovaných tokenů. První běh zpracuje všechna
usnesení od data `sekce.usneseni.od` (u Ústí od 1. 10. 2022 je to **512 jednání** města a
obvodů, řádově miliony tokenů) a napíše karty ke všem vyvěšeným oznámením (u Ústí jich 20. 12. 2026 viselo přes 350). Potom jde o pár jednání a desítky oznámení týdně. Náklady
sníží levnější model (`LLM_MODEL`), `LLM_TARIF=flex` nebo pozdější `od`. Kolik tokenů běh spotřeboval, je v jeho souhrnu v `/admin/ulohy`. První dávku lze také pustit bez klíče
a klíč doplnit později: usnesení se zobrazí hned a doplňky dostanou při příštím běhu.

## 4. Konfigurace portálu: `konfigurace/portal.yaml`

```sh
mkdir -p konfigurace
cp config/priklady/usti.yaml konfigurace/portal.yaml
```

Co v ní **před spuštěním vyplnit nebo ověřit** (u Ústí):

| Klíč | Co tam patří | Proč |
|---|---|---|
| `portal.url` | `https://<vaše doména>` | kanonické odkazy, feed, sitemap, MCP |
| `portal.kontakt` | kontaktní e-mail | patička, stránka Soukromí, `security.txt` |
| `portal.spravce` | kdo je správce osobních údajů (jméno nebo spolek) | povinná informace podle GDPR na stránce Soukromí |
| `portal.paticka`, `popis`, `o_projektu`, `nahlasit` | co web říká sám o sobě; nejsnáz v administraci na stránce **Prohlášení** | patička se složí z `provozovatel` a `oficialni` |
| `portal.indexovat` | `false` na uzavřený pilot | robots.txt zakáže vše, stránky dostanou `noindex`; před ostrým spuštěním smazat nebo dát `true` |
| `uzemi.weby[].domeny` | vaše doména (a `www.` varianta) | podle domény web pozná, o kterou jednotku jde |
| `portal.soukromi` | kde běží server, kde a jak dlouho se drží hlášení chyb, od kdy znění platí | stránka Soukromí tvrdí jen to, co je tady; ostatní bere z `.env` (`SENTRY_DSN`, `EMBED_URL`, `ADMIN_TOKEN`) |
| `portal.pristupnost` | datum a způsob posouzení přístupnosti; `povinny_subjekt: true`, když portál provozuje město | bez data stránka Přístupnost píše, že posouzení zatím neproběhlo |
| `portal.znacka` | barvy, písmo, tvar, vlastní logo a ikony; nejsnáz v administraci na stránce **Vzhled** | ikony a obrázky pro sdílení se jinak nakreslí ze zkratky a barvy |
| `uzemi.mapa.pmtiles` | jméno souboru mapového podkladu (krok 5) | jinak budou mapy bez podkladu |
| `organy[].mandatu` | počty členů, u Ústí ověřit **RM (9)** a **ZMO Střekov (15)** | počty se zobrazují v metodice |
| `sekce.usneseni.od` | od kdy brát usnesení (`2022-10-01`) | starší dokumenty se nestahují ani neposílají modelu |
| `sekce.<sekce>.zapnuto` | vypnout, co nechcete | |

Kontrola souboru (hlásí i prázdný kontakt, správce a chybějící mapu):

```sh
docker compose run --rm web petka config validate
```

Popis všech polí je v [config/schema.json](../config/schema.json) a zdroje dat v
[ZDROJE.md](ZDROJE.md). Konfiguraci lze upravovat i v `/admin` (krok 8).

## 5. Mapový podklad

Mapy (úvod, ulice, místa, usnesení na mapě) používají vlastní výřez podkladu Protomaps, který
se nestahuje z cizího serveru při každém zobrazení. Po spuštění (krok 6) ho vyřízne jeden příkaz:

```sh
docker compose run --rm web petka mapa stahnout     # výřez podle uzemi.mapa.max do svazku data
docker compose run --rm web petka mapa stav         # který soubor web použije a jestli pokrývá mapu
```

Server k tomu potřebuje přístup na `build.protomaps.com`. Soubor má kolem deseti MB (Pardubice 10 MB, Ústí 13 MB) a
uloží se do `DATA_DIR/map/`. Web ho použije hned, bez restartu a bez sestavení obrazu. Stejným příkazem se
podklad časem obnoví; dokud nový není celý, platí starý.

Bez přístupu ven se výřez udělá na jiném počítači a zkopíruje do svazku:

```sh
# nástroj: https://github.com/protomaps/go-pmtiles/releases, buildy: https://maps.protomaps.com/builds/
pmtiles extract https://build.protomaps.com/<RRRRMMDD>.pmtiles usti.pmtiles \
  --bbox=13.90,50.55,14.19,50.75 --maxzoom=15        # = uzemi.mapa.max, jméno = uzemi.mapa.pmtiles
docker compose run --rm web mkdir -p /data/map
docker compose cp usti.pmtiles web:/data/map/usti.pmtiles
```

Dokud podklad chybí, mapy ukazují body bez podkladu a píšou, že zatím není k dispozici.
Licence podkladu: © OpenStreetMap, Protomaps; uvádí je mapa sama.

## 6. Spuštění s HTTPS

```sh
echo "DOMENA=otevreneusti.cz" >> .env
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.https.yml logs -f bootstrap caddy
```

Pro pohodlí si sestavu uložte do proměnné (dál v návodu `dc`):

```sh
echo 'alias dc="docker compose -f docker-compose.yml -f docker-compose.https.yml"' >> ~/.bashrc && . ~/.bashrc
```

Co sestava obsahuje:

| Služba | Co dělá |
|---|---|
| `caddy` | HTTPS na 80/443; certifikát Let's Encrypt vyřídí sám (DNS musí mířit na server); HTTP/2 a 3, komprese, HSTS |
| `db` | Postgres 17 s pgvectorem (svazek `db`) |
| `bootstrap` | při startu: migrace databáze, data z obrazu; skončí |
| `web` | web, API (`/api/v1`), MCP (`/mcp`), `/admin` |
| `scheduler` | stahuje a zpracovává data podle rozvrhu (krok 7) |

Ověřeno: [Caddyfile](../deploy/compose/Caddyfile) před webem Ústí (HTTP/2, gzip, HSTS,
přesměrování z http, kanonické odkazy podle `portal.url`).

**Log návštěv se nevede.** Stránka Soukromí slibuje, že se neukládají IP adresy ani hledané výrazy, proto Caddy
píše do logu jen chyby, bez údajů o návštěvníkovi. S vlastní proxy vypněte přístupový log taky (nginx:
`access_log off;`), nebo stránku Soukromí upravte.

**Uzavřený pilot s heslem:** v `deploy/compose/Caddyfile` odkomentovat `basic_auth`, hash hesla
vytvoří `dc run --rm caddy caddy hash-password --plaintext '<heslo>'`, pak `dc restart caddy`. Spolu s
`portal.indexovat: false` web neuvidí nikdo bez hesla ani vyhledávače.

**Vlastní proxy místo Caddy** (nginx, Traefik, ingress): do `.env` dát `TRUSTED_PROXIES` s adresou, ze
které proxy na web přichází. U proxy na stejném stroji a webu v Dockeru to bývá brána sítě, ukáže ji
`docker network inspect portal_default -f '{{(index .IPAM.Config 0).Gateway}}'`. Bez toho web vidí všechny
návštěvníky pod jednou adresou a pět špatných pokusů kohokoli zavře na 15 minut přihlášení do
administrace všem. Proxy musí do
`X-Forwarded-For` adresu návštěvníka dát sama (nginx `$proxy_add_x_forwarded_for`), ne jen přeposlat, co přišlo.

**Redakce karet úřední desky** je v administraci na `/admin/deska` (krok 8): karty, které neprošly
kontrolou, tu člověk vydá nebo zahodí. Nic dalšího se nenastavuje.

**Redaktoři bez přístupu ke konfiguraci** (nepovinné): kdo zná `ADMIN_TOKEN`, může měnit i konfiguraci. Kdo
má jen vydávat karty, může se místo toho přihlašovat na proxy a používat
`/radnice/uredni-deska/navrhy`. Návrhy mohou obsahovat osobní údaje, proto je ta adresa bez nastavení vypnutá.
Zapnutí: do `.env` dát `REVIEW_PROXY_SECRET` (`openssl rand -hex 24`), v `deploy/compose/Caddyfile`
odkomentovat blok `@redakce` s hashem hesla a spustit znovu `dc up -d` a `dc restart caddy`.

Web pustí redaktora jen s hlavičkou `X-Auth-User` (jméno) a zároveň `X-Review-Secret` rovnou
`REVIEW_PROXY_SECRET`. Vlastní proxy nebo ingress (nginx, Traefik) musí obě hlavičky od
návštěvníka zahodit a doplnit je až po přihlášení. Samotné `X-Auth-User` nestačí.

**Bez HTTPS** (jen zkouška na vlastním počítači): `docker compose up -d --build`, web je pak na
<http://localhost:8080>.

**Server, který ještě nemá doménu:** port 8080 zveřejněný Dockerem firewall `ufw` nezastaví a heslo do `/admin` by šlo
po síti nešifrovaně. Do `.env` proto dejte `PORT=127.0.0.1:8080`, spusťte `docker compose up -d --build` a na svém
počítači otevřete tunel `ssh -L 8080:localhost:8080 root@<IP serveru>`. Web je pak u vás na <http://localhost:8080>, dokud je
tunel otevřený. S doménou se přejde na HTTPS sestavu výše, data zůstanou.

## 7. První naplnění daty

Plánovač po startu začne sám, ale první běh je lepší spustit ručně a sledovat. V `/admin/ulohy` je u každé úlohy
**Spustit teď** a po klepnutí na její název živý záznam. Stačí `deska`, `ulice`, `mista`, `update` a zdroje zpráv.
Totéž z terminálu:

```sh
dc exec scheduler petka scheduler --plan        # co kdy poběží
dc exec scheduler petka beh deska               # úřední desky města a obvodů (minuty)
dc exec scheduler petka beh ulice               # ulice z RÚIAN (jednou měsíčně; ~650 ulic)
dc exec scheduler petka beh mista               # hřiště, parky… z OpenStreetMap
dc exec scheduler petka beh update              # usnesení: stažení, rozdělení, (model), načtení
dc exec scheduler petka beh zdroj-zpravy-mesto  # libovolný zdroj z konfigurace: zdroj-<id>
```

`update` stahuje při prvním běhu stovky PDF a s klíčem k modelu poběží i hodiny. Pokud se
přeruší, další běh pokračuje tam, kde skončil (zpracované se neopakuje; dokument, který
selže dvakrát, čeká na člověka v `/admin/ulohy`). Když přestane odpovídat sama služba (došel kredit, limit,
výpadek), běh po pěti chybách skončí, pokusy se nepočítají a za hodinu to portál zkusí sám znovu.

Rozvrh u Ústí (místní čas, mění se v `ulohy:` konfigurace, viz [PROVOZ.md](PROVOZ.md#plánovač)):

| Úloha | Kdy | Co |
|---|---|---|
| `deska`, `zdroj-zpravy-*` | každou hodinu 6–22 h | úřední desky, zprávy města a obvodů |
| `zdroj-zakazky-mesto` | 7, 13, 19 h | veřejné zakázky |
| `deska-karty` | 7, 11, 14, 18 h | srozumitelné karty oznámení (jen s klíčem k modelu) |
| `update` | denně 6:15 | usnesení |
| `zastupitele` | denně 5:35 | zastupitelé, hlasování podle jmen, účast |
| `zaloha` | denně 2:30 | záloha ke stažení v `/admin/zalohy` |
| `mista` | denně 4:40 | místa z OpenStreetMap |
| `zdroj-hriste` | v pondělí | hřiště |
| `ulice` | 2. den v měsíci | ulice z RÚIAN |
| `okoli` | 3. den v měsíci | spádové školy podle adres |
| `zdroj-akce-mesto` | 5 a 13 h | kalendář akcí |
| `doprava` | každých 10 min | uzavírky (jen s NDIC) |
| `hlidac` | každých 15 min | hlídá, že úlohy proběhly; hlásí do ntfy |

## 8. Provoz

**Kontrola, že vše běží**

```sh
dc ps                                        # všechny služby "running" / "healthy"
dc logs --since 1h scheduler | grep -i error
curl -s https://<doména>/healthz              # {"ok":true}; 503, když neodpovídá databáze
```

**Administrace:** `https://<doména>/admin`, přihlášení tokenem z `ADMIN_TOKEN`. První stránka je **Přehled**:
co čeká na vás, stav portálu a co udělal za týden. Dole na ní jde dát na web vlastní **oznámení** (třeba o výpadku), které po zvoleném
dni samo zmizí. Editor je v části **Konfigurace** (`/admin/konfigurace`). Hlídá
chyby při psaní (i duplicitní klíče), každé uložení je verze v `konfigurace/historie/` a dá se
vrátit. Proměnné `${…}`, které na serveru chybí, vypíše jako varování.

- **Základní nastavení:** formulář pro název, popis, kontakt, barvu a zapnuté sekce. V souboru změní jen upravené
  hodnoty, komentáře a pořadí zůstanou. Chybná hodnota se ukáže u svého pole a nic se neuloží.
- **Celý soubor:** editor YAML pro všechno ostatní. Chyby jsou česky a s číslem řádku, klepnutí na ně skočí na místo.
- **Přidat zdroj** (`/admin/zdroj`): vložíte adresu, portál navrhne nastavení, ukáže, co by stáhl, a na potvrzení zdroj zapíše.
- **Použít změny:** po uložení tlačítko na stránce spustí web znovu s novou konfigurací (pár sekund není
  dostupný). Nejdřív ji vyzkouší; kdyby s ní web nenaběhl, běží dál se starou a řekne proč. Plánovač úloh si
  novou konfiguraci převezme sám do minuty a běžící úlohy nepřeruší. Restart na serveru není potřeba.
- **Dva správci najednou:** když soubor mezitím změnil někdo jiný, uložení se zastaví a ukáže rozdíl. Pak jde
  cizí verzi načíst, nebo přepsat (zůstane v historii).
- **Úlohy** (`/admin/ulohy`): rozvrh (jde změnit na stránce úlohy), poslední a příští běh, chyby, co čeká na člověka a kolik tokenů si úloha
  vzala. **Spustit teď** předá úlohu plánovači, ten ji spustí do pár sekund. Běžící úloha ukazuje, kolikátou položku dělá, a jde
  **Zastavit** (hotové zůstane). **Pozastavit** ji vypne v konfiguraci. Klepnutí na název otevře záznam: u běžící úlohy se
  sám doplňuje, starších deset jde stáhnout. Hodnoty klíčů a hesel se do záznamu nepíšou. Dokumenty usnesení, které se opakovaně
  nepodařilo zpracovat, tam jde pustit znovu.
- **Jazykový model** (tamtéž nahoře): služba, modely, spotřeba za 30 dní a hláška, když služba nejede. Klíč se nastavuje jen v
  `.env`, na webu není vidět. *Na zkoušku* jsou úlohy, které se samy nespouštějí: dotaz na model, pár karet, dvě jednání.
- **Novinky ze vzoru** (`/admin/konfigurace/vzor`): po aktualizaci portálu ukáže části vzorové konfigurace města, které ta vaše nemá nebo má jinak, a vybrané doplní.
- **Upozornění** (`/admin/upozorneni`): zapne upozornění Mého přehledu do telefonu a ranní souhrn e-mailem, viz [Upozornění a e-maily](#upozornění-a-e-maily).
- **Prohlášení** (`/admin/prohlaseni`): text patičky, popis webu, „Kdo za tím stojí“ a poznámka u hlášení chyb; ke vložení jsou tu vzory.
- **Vzhled** (`/admin/vzhled`): barvy, písmo, tvar záhlaví a vlastní logo s náhledem. Když je pro město připravený vzhled ve vzoru, převezme ho jedním
  tlačítkem. Nahrané soubory jsou ve složce `znacka` vedle konfigurace a jsou i v záloze.
- **Kalendář** (`/admin/kalendar`): vlastní události, i každoroční, a přehled, co se do kalendáře doplňuje samo.
- **Zálohy** (`/admin/zalohy`): viz níže.
- **Ohlasy** (`/admin/ohlasy`): co čtenáři nahlásili přes „Něco je tu špatně“ a slova, která hledali a nenašli.
- **Karty úřední desky** (`/admin/deska`, počet čekajících je v Přehledu): ukázka karty,
  tlačítka **Vydat**, **Zahodit** a **Upravit text**. Vydané karty jsou níže, jdou najít, upravit i stáhnout z webu. Změna je na webu hned, bez restartu. Upozornění na čekající kartu vede
  přímo na ni. Jméno zadané při přihlášení se uloží ke kartě; web ani API ho neukazují.
- **Přihlášení** platí 12 hodin a odhlášení ho ukončí i na serveru. Odhlásit všechny: změnit `ADMIN_TOKEN` a
  `dc up -d web`.
- **Špatné pokusy:** po pěti z jedné adresy (nebo stu ze všech dohromady) se dá další zkusit až po
  15 minutách. Kdo je přihlášený, pracuje dál. Hned to uvolní `dc restart web`.

### Upozornění a e-maily

Obojí se nastavuje v `/admin/upozorneni`, bez terminálu.

**Do telefonu a počítače.** Tlačítko Zapnout vytvoří klíče a uloží je do databáze. Doručují to Google, Apple, Mozilla a Microsoft zdarma. Server k nim musí
smět ven (HTTPS). Odběry patří k doméně: po její změně si je lidé musí zapnout znovu. Na iPhonu si člověk nejdřív přidá portál na plochu.

**Ranní souhrn e-mailem.** Potřebuje poštovní server: službu na rozesílání, nebo server města.

1. V Konfiguraci vyplňte správce osobních údajů a kontaktní e-mail. Bez nich portál adresy sbírat nezačne.
2. U domény odesílatele nastavte záznamy SPF, DKIM a DMARC, hodnoty ukáže služba.
3. V `/admin/upozorneni` vyplňte server, port, jméno, heslo a adresu odesílatele a pošlete si zkušební e-mail. Heslo se uloží do databáze, ne do
   konfigurace ani do záloh, takže po obnově ze zálohy ho zadejte znovu.
4. Zaškrtněte *Nabízet souhrn e-mailem*, uložte a použijte změny.

Adresa začne platit, až ji člověk potvrdí z e-mailu. Když rozesílací služba dovolí jen určitý počet zpráv denně, zbylé odejdou druhý den; přednost má,
kdo čekal nejdéle. Na výmaz adresy na požádání je v administraci pole.

**Zálohy.** Portál se zálohuje sám každý den ve 2:30 (úloha `zaloha`) a v `/admin/zalohy` jsou poslední zálohy ke stažení
i tlačítko **Zálohovat teď**. V jednom souboru je databáze, data (hotové karty a usnesení, za které se platilo modelu) a
konfigurace s historií. Není v něm to, co se stáhne samo (PDF zápisů, mapový podklad), a není v něm `.env`: ten si uložte zvlášť.
Jak často, se volí na téže stránce: každý den, jednou týdně, nebo vypnuto. Přesný den a hodina se nastaví na stránce úlohy. Vypnuté se dají dál spouštět ručně a Přehled na starou zálohu neupozorňuje.

Na serveru zůstává posledních 7, počet se volí tamtéž (1 až 30, `zalohy.nechat`). Jednotlivé zálohy jde zaškrtnout a smazat; stránka se předem zeptá a řekne,
kolik jich zbude. Pod nimi je, co z dat portálu zabírá místo a kolik je na disku volno.

Zálohy leží ve svazku `data` na stejném disku jako portál. Když selže disk, přijdete i o ně, proto si občas jednu stáhněte
k sobě. Pravidelně je jinam zkopíruje cron serveru, např.
`0 3 * * * cd /srv/portal && docker compose cp scheduler:/data/zalohy /srv/ && rsync -a /srv/zalohy/ <jiný stroj>:zalohy/`.

**Obnova ze zálohy** (prázdný server po kroku 2, `.env` na svém místě, portál ještě neběžel):

```sh
mkdir /srv/obnova && tar xzf zaloha-RRRRMMDD-HHMMSS.tar.gz -C /srv/obnova
cd /srv/portal && mkdir -p konfigurace && cp -r /srv/obnova/konfigurace/. konfigurace/
dc build
dc run --rm --no-deps -T --user root -v /srv/obnova:/z:ro web cp -r /z/data/. /data/
dc up -d --wait db
dc exec -T db psql -q -v ON_ERROR_STOP=1 -U app app < /srv/obnova/db.sql
dc up -d
```

Na serveru, kde už portál běžel, napřed `dc stop web scheduler` a po startu databáze ji vyprázdnit:
`dc exec db psql -U app app -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public'`. **Smaže to současná data**, proto
předtím zálohujte i je.

**Přesun na jiný server** (karty, usnesení ani nic jiného od modelu se nedělá znovu): hotové karty jsou i s obrázky ve svazku
`data`, databáze má jejich kopii a stahovaná data. Přenést je proto potřeba **obojí**, k tomu `konfigurace/` a `.env`.

Na starém serveru (web po dobu kopírování stojí, aby si oba díly odpovídaly):

```sh
cd /srv/portal
dc stop web scheduler
dc exec -T db pg_dump -U app app | gzip > db.sql.gz
dc run --rm --no-deps -T --user root web tar czf - -C /data . > data.tgz
sudo tar czf nastaveni.tgz .env konfigurace        # jsou v něm hesla a klíče
```

Všechny tři soubory zkopírovat na nový server (např. `scp`) do `/srv/portal`, kde už je naklonovaný repozitář a Docker (krok 2):

```sh
cd /srv/portal
sudo tar xzf nastaveni.tgz
dc build
dc run --rm --no-deps -T --user root web tar xzf - -C /data < data.tgz
dc up -d --wait db
gunzip -c db.sql.gz | dc exec -T db psql -q -v ON_ERROR_STOP=1 -U app app
dc up -d
```

Obnovovat před prvním spuštěním celého portálu, do prázdné databáze. Pak přesměrovat DNS, zkontrolovat karty na úřední desce,
starý portál nechat zastavený (dva plánovače by model platily dvakrát) a soubory s hesly smazat.

**Aktualizace aplikace**

```sh
cd /srv/portal && git pull
dc run --rm web petka config validate      # nová verze může přidat nebo hlídat pole
dc up -d --build                           # bootstrap provede migrace databáze
```

**Vlastní data v obrazu** (nepovinné): zkontrolovaná usnesení, karty desky nebo kapitoly rozpočtu, které má portál znát
od prvního spuštění, dejte do `priklady/<mesto>/`, cesty zapište do konfigurace a obraz sestavte s
`--build-arg DATA=priklady/<mesto>`. Výchozí obraz žádná data města neobsahuje ([priklady/README.md](../priklady/README.md)).
Portál Pardubic spuštěný před 23. 12. 2026 potřebuje tento argument a nové cesty z `config/priklady/pardubice-mo5.yaml`.

## 9. Když něco nejde

| Příznak | Příčina a řešení |
|---|---|
| `caddy` nedostane certifikát | DNS ještě nemíří na server, nebo jsou zavřené porty 80/443; `dc logs caddy` |
| `bootstrap` skončí chybou | `dc logs bootstrap`; nejčastěji neplatná konfigurace: `dc run --rm web petka config validate` |
| mapy píšou „Mapový podklad zatím není k dispozici“ | `dc run --rm web petka mapa stav` řekne, kde se soubor hledá a co mu je (krok 5) |
| `web` nebo `scheduler` je `unhealthy` | web: neodpovídá databáze (`dc logs db`); po jejím návratu se vzpamatuje sám. Scheduler: hlídač se 20 minut neozval, `dc logs scheduler` |
| úloha opakovaně selhává | důvod i celý záznam jsou v `/admin/ulohy` pod názvem úlohy; zdroj z konfigurace se dá vyzkoušet v `/admin/konfigurace` („Vyzkoušet“) |
| `update` hlásí, že jednání je potřeba zpracovat ručně | dokument dvakrát selhal a dál se nezkouší; důvod je v `/admin/ulohy`, tam je i **Zkusit znovu** |
| usnesení bez názvů a shrnutí | chybí klíč k AI nebo služba nejede (řekne to `/admin/ulohy`); po doplnění `.env` `dc up -d`, doplní se při dalším `update` |

**Kam aplikace přistupuje** (pro firewall s omezeným odchozím provozem): weby a soubory města a
obvodů (`www.usti.cz`, `rmzm.mag-ul.cz`, `www.mesto-ul.cz`, `www.nestemice.eu`,
`www.severni-terasa.cz`, `www.strekov.cz`, `zakazky.usti.cz`, `mapy.usti.cz`), ČÚZK
(`ags.cuzk.gov.cz`, RÚIAN), OpenStreetMap (`overpass-api.de`), Claude API
(`api.anthropic.com`) nebo zvolená AI, volitelně server `EMBED_URL`, NDIC, Sentry, ntfy, Let's Encrypt (Caddy). Přesný seznam pro
jiné město plyne z `zdroje:` a `organy:` v konfiguraci.

## 10. Kontrolní seznam před spuštěním

Před pilotem (uzavřeným nebo pro pár lidí):

- [ ] `petka config validate` bez „pozor“ (kontakt, správce, mapa).
- [ ] `portal.url` a `uzemi.weby[].domeny` mají skutečnou doménu.
- [ ] HTTPS funguje, `http://` přesměruje na `https://`.
- [ ] `portal.indexovat: false` a případně heslo v Caddy.
- [ ] První běhy z kroku 7 doběhly; `/radnice/usneseni/jednani` ukazuje jednání města i obvodů,
      `/radnice/uredni-deska` oznámení.
- [ ] Zálohy běží (`/admin/zalohy`) a kopie je i mimo server (zkusit i obnovu na jiném stroji).
- [ ] `ADMIN_TOKEN` je náhodný (`openssl rand -hex 24`), `.env` má práva 600.

Před ostrým (veřejným) spuštěním navíc:

- [ ] Stránky Soukromí (`/soukromi`) a Přístupnost (`/pristupnost`) přečetl a schválil provozovatel (`portal.soukromi`, `portal.pristupnost`).
- [ ] Prošli jste vzorek usnesení a karet úřední desky proti originálům (metodika `/radnice/usneseni/metodika`).
- [ ] Hlídání: ntfy nebo Uptime Kuma, hlášení chyb do Sentry/GlitchTipu.
- [ ] `portal.indexovat` zpět na `true`, heslo v Caddy odstraněné.
- [ ] Je jasné, kdo portál spravuje, opravuje chyby a odpovídá na podněty z `portal.kontakt`.

## 11. Stav pro Ústí (prosinec 2026)

**Připravené a vyzkoušené** (docker-compose od nuly s konfigurací Ústí, 37 stránek bez chyb,
752 automatických testů):

- **Usnesení** zastupitelstva a rady města a všech čtyř obvodů (10 orgánů, 857 dokumentů v
  indexu): sběr, rozdělení podle čísel, stránky jednání a usnesení, vyhledávání, filtr podle
  orgánu, vazby „zrušeno usnesením …“.
- **Úřední deska** magistrátu a obvodů (9 desek), **zprávy** města a obvodů (RSS),
  **veřejné zakázky**, **hřiště**, **ulice** (647 stránek z RÚIAN), mapy podle území.
- **Rozpočet** města od roku 2018 z Monitoru státní pokladny; součty sedí na haléř.
- Otevřená data, REST API, MCP server, administrace konfigurace, plánovač s hlídačem, HTTPS.

**Ověřit až na serveru** (z vývojového prostředí to nešlo, kód je stejný jako u ověřených částí):

- stažení PDF usnesení města a Severní Terasy z `rmzm.mag-ul.cz` (server ukončoval spojení);
- místa z OpenStreetMap (`overpass-api.de`);
- výřez mapového podkladu (krok 5).

**Chybí nebo je vypnuté:**

- **Uzavírky:** potřebují předplatné NDIC.
- **Hlasování a docházka zastupitelů:** Ústí a obvody zveřejňují jen přijatá usnesení bez
  hlasování, takže stránky zastupitelů zůstanou prázdné, dokud nebudou k dispozici zápisy s hlasováním.
- Městské obvody Ústí zanikají k 30. 4. 2027 (usnesení ZM 12/2Z/26). Do té doby konfiguraci
  neměnit, potom obvody z `uzemi.obvody` odebrat a jejich zdroje vypnout; jejich usnesení
  zůstanou na portálu jako archiv ([ZDROJE-USTI.md](ZDROJE-USTI.md)).

Co by šlo dál zlepšit a proč: [ZLEPSENI.md](ZLEPSENI.md).
