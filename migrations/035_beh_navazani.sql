-- A run that ended because the language model's service was down (no credit, a limit, an outage)
-- continues by itself: a request that waits until `od` (petka.beh.pozadavky.navazat).
ALTER TABLE beh_pozadavky ADD COLUMN IF NOT EXISTS od timestamptz;
-- What a run used of the language model, for the sums in /admin/ulohy.
ALTER TABLE beh ADD COLUMN IF NOT EXISTS dotazu integer NOT NULL DEFAULT 0;
ALTER TABLE beh ADD COLUMN IF NOT EXISTS tokenu_vstup bigint NOT NULL DEFAULT 0;
ALTER TABLE beh ADD COLUMN IF NOT EXISTS tokenu_vystup bigint NOT NULL DEFAULT 0;
