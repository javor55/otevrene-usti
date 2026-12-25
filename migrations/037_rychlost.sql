-- Pages whose time grew with the number of cards and records (docs/ZLEPSENI.md, 38).

-- The words of a card, kept ready: a search used to work them out for every card at every question.
ALTER TABLE notice_digests ADD COLUMN IF NOT EXISTS hledani tsvector GENERATED ALWAYS AS (
  to_tsvector('simple', f_unaccent(lower(coalesce(data->>'headline', '') || ' ' || coalesce(data->>'summary', '') || ' '
                                         || coalesce(data->>'where', ''))))) STORED;
CREATE INDEX IF NOT EXISTS notice_digests_hledani ON notice_digests USING gin (hledani);

-- When a source was first downloaded (novinky asks it about every record), and its counts.
CREATE INDEX IF NOT EXISTS zaznamy_prvni ON zaznamy (zdroj, prvni);
