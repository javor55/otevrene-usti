-- Records of configured data sources (petka.zdroje, ADR 0004): one table for every source,
-- whatever its format. Nothing is deleted: a record gone from its source is marked `sejmuto`.
CREATE TABLE IF NOT EXISTS zaznamy (
  zdroj       text NOT NULL,                  -- the source's id in the configuration
  klic        text NOT NULL,                  -- the item's id in the source
  druh        text NOT NULL,                  -- oznameni, smlouva, akce…
  titulek     text NOT NULL,
  text        text,
  url         text,
  zverejneno  timestamptz,
  plati_od    timestamptz,                    -- validity or date of the event (mapping `od`)
  plati_do    timestamptz,                    -- (mapping `do`; DO is a reserved word)
  lat         double precision,
  lon         double precision,
  adresa      text,
  jednotky    text[] NOT NULL DEFAULT '{}',   -- obvody (or the town) it concerns; {} = the whole town
  atributy    jsonb NOT NULL DEFAULT '{}',
  odvozeno    jsonb NOT NULL DEFAULT '{}',    -- what AI added (always shown as derived)
  stav        text NOT NULL DEFAULT 'aktivni',  -- aktivni | sejmuto
  prvni       timestamptz NOT NULL DEFAULT now(),   -- first seen
  zmeneno     timestamptz NOT NULL DEFAULT now(),   -- last changed
  videno      timestamptz NOT NULL DEFAULT now(),   -- last seen in the source
  -- full text without diacritics, like usnesení (f_unaccent, 001_init)
  hledani     tsvector GENERATED ALWAYS AS (
                to_tsvector('simple', f_unaccent(coalesce(titulek, '') || ' ' || coalesce(text, '') || ' ' || coalesce(adresa, '')))
              ) STORED,
  PRIMARY KEY (zdroj, klic)
);
CREATE INDEX IF NOT EXISTS zaznamy_cas ON zaznamy (coalesce(zverejneno, prvni) DESC);
CREATE INDEX IF NOT EXISTS zaznamy_druh ON zaznamy (druh, stav);
CREATE INDEX IF NOT EXISTS zaznamy_hledani ON zaznamy USING gin (hledani);

-- Every download of a source: when, how many records, what went wrong.
CREATE TABLE IF NOT EXISTS zdroje_behy (
  id          bigserial PRIMARY KEY,
  zdroj       text NOT NULL,
  zacatek     timestamptz NOT NULL DEFAULT now(),
  konec       timestamptz,
  ok          boolean,
  pocet       int,                            -- records in the source
  nove        int,
  zmenene     int,
  sejmute     int,
  chyba       text,
  etag        text,
  last_modified text
);
CREATE INDEX IF NOT EXISTS zdroje_behy_zdroj ON zdroje_behy (zdroj, zacatek DESC);
