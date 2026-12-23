-- The sections podněty, blokové čištění and parkování are no longer in the application; their
-- tables were created by 009, 011 and 021 in every new database. An empty table goes; one with
-- rows (a portal that ran those sections) stays with a warning, its data are the owner's.
DO $$
DECLARE
  t text;
  used boolean;
BEGIN
  -- children before the tables they refer to
  FOREACH t IN ARRAY ARRAY['citizen_report_statuses', 'citizen_report_obvody', 'citizen_report_photos', 'citizen_reports',
                           'cleaning_dates', 'cleaning_places', 'cleaning_sources',
                           'parkovani_history', 'parkovani_lots', 'parkovani_builds', 'parkovani_now', 'parkovani_state'] LOOP
    CONTINUE WHEN to_regclass(t) IS NULL;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I)', t) INTO used;
    -- a parent whose child stayed is itself not empty, so no CASCADE is needed
    IF used THEN
      RAISE WARNING 'Tabulka % zrušené sekce obsahuje data, zůstává. Nepotřebujete-li je, smažte ji: DROP TABLE % CASCADE', t, t;
    ELSE
      EXECUTE format('DROP TABLE %I', t);
    END IF;
  END LOOP;
END $$;
