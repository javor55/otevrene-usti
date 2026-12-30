-- Podrobnosti ze stránky položky (petka.zdroje, `podrobnosti`): what the item's own page said and from which
-- version of the item, so an unchanged page is not read again. {otisk, kdy, pole}; internal, not in the API.

ALTER TABLE zaznamy ADD COLUMN podrobnosti jsonb;
