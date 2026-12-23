-- „Spustit teď“ in the administration (/admin/ulohy): the scheduler takes a request over once
-- (petka.beh.pozadavky). At most one request per task waits.
CREATE TABLE IF NOT EXISTS beh_pozadavky (
  id        bigserial PRIMARY KEY,
  uloha     text NOT NULL,
  kdo       text,                                -- who asked, as they gave it at sign-in
  vytvoreno timestamptz NOT NULL DEFAULT now(),
  prevzato  timestamptz                          -- the scheduler started it
);
CREATE UNIQUE INDEX IF NOT EXISTS beh_pozadavky_ceka ON beh_pozadavky (uloha) WHERE prevzato IS NULL;
