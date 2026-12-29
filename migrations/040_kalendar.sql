-- Kalendář (petka.kalendar): days added by hand in the administration. Everything else in it is computed or
-- comes from the sources.

CREATE TABLE kalendar_rucne (
  id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  druh      text NOT NULL,                -- a key of petka.kalendar.nastaveni.DRUHY
  nazev     text NOT NULL,
  text      text,
  odkaz     text,
  od        date NOT NULL,
  "do"      date,                         -- the last day of a longer one
  cas       text,                         -- „17:30“
  kazdy_rok boolean NOT NULL DEFAULT false,
  kdo       text,
  vytvoreno timestamptz NOT NULL DEFAULT now(),
  zmeneno   timestamptz NOT NULL DEFAULT now(),
  CHECK ("do" IS NULL OR "do" > od)
);
