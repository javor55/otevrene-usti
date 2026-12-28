-- Zastupitelé (petka.zastupitele): who sits in the organs and how they vote. Everything is rebuilt
-- from the downloaded documents by `petka zastupitele-update`.

CREATE TABLE zast_osoby (
  id       text PRIMARY KEY,              -- jan-novak
  jmeno    text NOT NULL,                 -- Ing. Jan Novák
  razeni   text NOT NULL                  -- novak jan: the order in lists and what a search looks in
);

CREATE TABLE zast_mandaty (
  osoba    text NOT NULL REFERENCES zast_osoby(id) ON DELETE CASCADE,
  organ    text NOT NULL,                 -- organy[].id
  obdobi   text NOT NULL,                 -- 2026-2030
  skupina  text,                          -- the party (an assembly) or the function (a council)
  nadpis   text,                          -- the heading on the town's page the person is under
  poradi   int NOT NULL DEFAULT 0,        -- as the town lists them
  soucasny boolean NOT NULL,              -- on the organ's page now
  jednani  int,                           -- meetings held during the mandate, by the town's table
  ucast    int,
  PRIMARY KEY (osoba, organ, obdobi)
);

CREATE TABLE zast_vybory (
  osoba    text NOT NULL REFERENCES zast_osoby(id) ON DELETE CASCADE,
  organ    text NOT NULL,
  vybor    text NOT NULL,
  funkce   text NOT NULL,
  url      text NOT NULL,
  PRIMARY KEY (osoba, organ, vybor)
);

CREATE TABLE zast_zasedani (
  id       text PRIMARY KEY,              -- zm-2026-06-15-24
  organ    text NOT NULL,
  obdobi   text NOT NULL,
  cislo    int NOT NULL,
  datum    date NOT NULL,
  url      text NOT NULL,
  video    text,
  poznamka text,                          -- why there are no votes, in the document's words
  vynechano int NOT NULL DEFAULT 0        -- votes whose names don't add up to the totals: not shown
);
CREATE INDEX zast_zasedani_datum ON zast_zasedani (datum DESC);

CREATE TABLE zast_hlasovani (
  id         text PRIMARY KEY,            -- <zasedani>-<poradi>
  zasedani   text NOT NULL REFERENCES zast_zasedani(id) ON DELETE CASCADE,
  poradi     int NOT NULL,
  bod        text,
  nazev      text NOT NULL,
  navrh      text,                        -- the wording voted on, where the document has it
  prijato    boolean NOT NULL,
  procedurni boolean NOT NULL,            -- the programme, the end of a debate, …
  pro        int NOT NULL,
  proti      int NOT NULL,
  zdrzel     int NOT NULL,
  hledani    text NOT NULL
);
CREATE INDEX zast_hlasovani_zasedani ON zast_hlasovani (zasedani, poradi);

CREATE TABLE zast_hlasy (
  hlasovani text NOT NULL REFERENCES zast_hlasovani(id) ON DELETE CASCADE,
  osoba     text NOT NULL REFERENCES zast_osoby(id) ON DELETE CASCADE,
  klub      text NOT NULL,                -- at that vote; people change clubs
  -- „bez“: the document has a name and no vote, and doesn't say why
  hlas      text NOT NULL CHECK (hlas IN ('pro', 'proti', 'zdrzel', 'nehlasoval', 'nepritomen', 'bez')),
  PRIMARY KEY (hlasovani, osoba)
);
CREATE INDEX zast_hlasy_osoba ON zast_hlasy (osoba);
