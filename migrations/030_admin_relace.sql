-- Signed-in administrators (petka.web.relace). `otisk` = HMAC-SHA256 of the cookie's random value
-- keyed with ADMIN_TOKEN: a copy of the database signs nobody in, and a changed token ends every session.
CREATE TABLE IF NOT EXISTS admin_relace (
  otisk     text PRIMARY KEY,
  jmeno     text,                                -- who, as they gave it at sign-in (shown on cards they publish)
  vytvoreno timestamptz NOT NULL DEFAULT now(),
  vyprsi    timestamptz NOT NULL,
  naposledy timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS admin_relace_vyprsi ON admin_relace (vyprsi);
