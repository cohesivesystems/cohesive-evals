-- Apply workers run with session_replication_role=replica. Enable just the inherited
-- publisher's change-capture triggers; other subscribers must not run domain side effects.
SELECT format('ALTER TABLE %s ENABLE ALWAYS TRIGGER %I', t.tgrelid::regclass, t.tgname)
FROM pg_trigger t
JOIN pg_proc p ON p.oid=t.tgfoid
JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE t.tgrelid IN (:'lines'::regclass,'pick_stock'::regclass) AND NOT t.tgisinternal
  AND n.nspname ~ '^cpi_[0-9a-f]{32}$' AND p.proname ~ '^capture_[0-9]+$'
\gexec
