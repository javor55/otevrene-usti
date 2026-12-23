-- „Týká se jednotky tohoto webu“ under a name every town understands (is_mo5 came from the
-- original portal of MO Pardubice V). The API keeps is_mo5 as a deprecated copy.
ALTER TABLE notices RENAME COLUMN is_mo5 TO vlastni;
