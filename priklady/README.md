# Příklady dat

`pardubice/` jsou zkontrolovaná data původního portálu Otevřená Pětka (MO Pardubice V): texty a rozbor usnesení, karty
úřední desky, kapitoly rozpočtu, otevírací doby a mapový podklad. Pro jiné město nejsou potřeba a **obraz Dockeru je
neobsahuje**. Slouží testům a jako ukázka, jak data vypadají. Licence: [pardubice/LICENSE.md](pardubice/LICENSE.md).

- Spuštění původního portálu z repozitáře: `PETKA_CONFIG=config/priklady/pardubice-mo5.yaml DATA_DIR=priklady/pardubice petka serve`
- Obraz s daty: `docker build --build-arg DATA=priklady/pardubice .`; složky pojmenuje konfigurace (`sekce.usneseni.data`,
  `sekce.uredni-deska.karty`, `sekce.mista.hodiny`, `sekce.rozpocet.kapitoly`, `uzemi.mapa.pmtiles`) a `petka bootstrap`
  z nich naplní prázdný svazek.

Nové město si vlastní zkontrolovaná data (třeba ručně opravené zápisy) může přiložit stejně, do `priklady/<mesto>/`.
