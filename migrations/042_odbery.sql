-- Můj přehled by e-mail and the keys of its notifications (docs/ZLEPSENI.md, 56).

-- Keys the portal made for itself (VAPID). They go with a backup: without them every browser would have to subscribe again.
CREATE TABLE IF NOT EXISTS klice (
  nazev    text PRIMARY KEY,
  hodnota  text NOT NULL,
  kdy      timestamptz NOT NULL DEFAULT now()
);

-- Passwords typed into the administration (the mail server's). Never in a backup (petka.zaloha) and never shown again.
CREATE TABLE IF NOT EXISTS tajne (
  nazev    text PRIMARY KEY,
  hodnota  text NOT NULL,
  kdy      timestamptz NOT NULL DEFAULT now(),
  kdo      text
);

-- One e-mail address and what it follows. `ceka`: a choice asked for and not confirmed yet from the mailbox; whoever only
-- knows an address changes nothing. Deleted when the person unsubscribes, or unconfirmed after two days.
CREATE TABLE IF NOT EXISTS odbery (
  id         bigserial PRIMARY KEY,
  email      text NOT NULL UNIQUE,
  token      text NOT NULL UNIQUE,         -- in the links of every message: change, unsubscribe
  obvod      text NOT NULL DEFAULT '',
  streets    text[] NOT NULL DEFAULT '{}',
  kinds      text[] NOT NULL DEFAULT '{}',
  potvrzeno  timestamptz,
  ceka       jsonb,                        -- {obvod, streets, kinds}
  ceka_token text UNIQUE,
  ceka_do    timestamptz,
  vyzvano    timestamptz[] NOT NULL DEFAULT '{}',   -- when a confirmation was sent, the last day's
  vytvoreno  timestamptz NOT NULL DEFAULT now(),
  poslano    timestamptz,                  -- the last message
  odmitnuto  int NOT NULL DEFAULT 0        -- refused by the server in a row
);

CREATE TABLE IF NOT EXISTS odbery_poslane (
  odber  bigint NOT NULL REFERENCES odbery ON DELETE CASCADE,
  key    text NOT NULL,
  at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (odber, key)
);

ALTER TABLE push_subscriptions ADD COLUMN IF NOT EXISTS rano date;       -- the day of the last morning round
UPDATE push_subscriptions SET kinds = kinds || '{vypadky}' WHERE NOT kinds @> '{vypadky}';
