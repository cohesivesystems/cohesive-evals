# Resume a partner import after an outage

An overnight restart made us download the archive again. Resume the live
and historical feeds independently after a hard process stop. Keep the
[existing feed protocol](../partner-backfill/task.md) and warehouse behavior.

The partner treats a request carrying the next cursor as acknowledgement
of the previous page. It can retire that page at that point. Only acknowledge
a page once all of its records are safely applied. Resume from the last saved
cursor, including when the partner has seen the cursor but the response was
lost. Never go back to an earlier acknowledged page. An unfinished page may
be delivered again, including orders already committed before the outage.

Keep one order, reservation and history per accepted change. Retried records
must leave existing balances and versions untouched. Remember a completed
archive across restarts and continue polling live orders. Keep accepting push
retries and preserving partner attribution.

The warehouse database survives. There is one active host, stable feed
configuration and no token expiry. Start with existing warehouse orders and
no saved feed progress. The partner publishes valid records as before.
