-- What the source's configuration was at a download (petka.zdroje.jobs.otisk): once it changes, the
-- saved ETag must not be used, or the server answers 304 and the new mapping never takes effect.
-- NULL (runs before this migration) = unknown: the next run downloads everything once.
ALTER TABLE zdroje_behy ADD COLUMN IF NOT EXISTS otisk text;
ALTER TABLE notice_boards ADD COLUMN IF NOT EXISTS otisk text;

-- Links other than http(s) (`javascript:`…) stored before they were checked (petka.zdroje.formaty.bezpecna_url).
UPDATE zaznamy SET url = NULL WHERE url !~* '^https?://';
UPDATE notices SET url = '' WHERE url <> '' AND url !~* '^https?://';
UPDATE notices SET attachments = (SELECT coalesce(jsonb_agg(a ORDER BY i), '[]')
                                  FROM jsonb_array_elements(attachments) WITH ORDINALITY AS x(a, i)
                                  WHERE a->>'url' ~* '^https?://')
WHERE EXISTS (SELECT 1 FROM jsonb_array_elements(attachments) a WHERE coalesce(a->>'url', '') !~* '^https?://');
