-- Služby u vás (petka.okoli): the schools of a catchment area by address, rebuilt by `petka okoli-update`.

CREATE TABLE okoli_skoly (
  id       text PRIMARY KEY,              -- a hash of the name and address
  nazev    text NOT NULL,
  adresa   text,
  web      text
);

CREATE TABLE okoli_adresy (
  kod      text PRIMARY KEY,              -- RÚIAN address code
  ulice    int NOT NULL,                  -- RÚIAN street code
  cisla    text NOT NULL,                 -- 1466/80, or 1466
  lat      double precision NOT NULL,
  lon      double precision NOT NULL,
  skoly    jsonb NOT NULL DEFAULT '{}'    -- {"0.0": okoli_skoly.id}: by the group and the layer in the configuration
);
CREATE INDEX okoli_adresy_ulice ON okoli_adresy (ulice);
