-- What readers tell the administrator (petka.ohlasy): a report that something on a page is wrong,
-- and the words a search found nothing for. Neither says who it was.
CREATE TABLE IF NOT EXISTS hlaseni (
  id        bigserial PRIMARY KEY,
  stranka   text NOT NULL,                       -- the path of the page, e.g. /radnice/uredni-deska/deska-123
  nazev     text,                                -- what the page was called then
  druh      text NOT NULL,                       -- chyba | termin | osobni | jine
  text      text,
  vytvoreno timestamptz NOT NULL DEFAULT now(),
  vyrizeno  timestamptz,
  vyridil   text
);
CREATE INDEX IF NOT EXISTS hlaseni_ceka ON hlaseni (vytvoreno) WHERE vyrizeno IS NULL;
CREATE TABLE IF NOT EXISTS nenalezeno (
  slovo     text NOT NULL,
  den       date NOT NULL,
  pocet     integer NOT NULL DEFAULT 1,
  PRIMARY KEY (slovo, den)
);
