-- Several organs of one type in one deployment (the city's assembly and the districts' ones):
-- meetings and resolutions carry the organ's id (petka.config.Organ.id) besides its type `body`.
ALTER TABLE meetings ADD COLUMN IF NOT EXISTS organ text;
UPDATE meetings SET organ = body WHERE organ IS NULL;
ALTER TABLE resolutions ADD COLUMN IF NOT EXISTS organ text;
UPDATE resolutions r SET organ = m.organ FROM meetings m WHERE m.id = r.meeting_id AND r.organ IS NULL;
CREATE INDEX IF NOT EXISTS resolutions_organ ON resolutions (organ);
