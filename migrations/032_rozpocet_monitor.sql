-- Rozpočet from Monitor státní pokladny (petka.rozpocet.monitor): the state publishes whole crowns and
-- haléře; thousands of Kč with five decimals keep them exactly. `zdroj_etag` is the state's file the
-- year was read from: 24 MB for the whole country, downloaded again only when it changes.
ALTER TABLE budget_totals
  ALTER COLUMN approved TYPE numeric(17,5), ALTER COLUMN revised TYPE numeric(17,5), ALTER COLUMN actual TYPE numeric(17,5);
ALTER TABLE budget_lines
  ALTER COLUMN approved TYPE numeric(17,5), ALTER COLUMN revised TYPE numeric(17,5), ALTER COLUMN actual TYPE numeric(17,5);
ALTER TABLE budget_years ADD COLUMN IF NOT EXISTS zdroj_etag text;
