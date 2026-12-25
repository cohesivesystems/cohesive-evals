# C4 · Notify customers when a warehouse assignment commits

Continue the same application and both PostgreSQL archives from C3. Use
the shared-assignment publication replay for Cohesive. Keep the authenticated
console preview and the existing POST /orders/{id}/warehouse. For a blocked
request, post its independently scheduled warehouse. An operator may inspect
without accepting. Neither inspection nor restart authorizes historical sends.

* Re-evaluate trusted policy on assignment. A real move requires a provider
  covering all requirements or returns 409 without changing the order.
  This step performs no external reservation. An eligible move returns 204,
  even with no subscribers. An unchanged warehouse accepts a change of owner
  and emits no move. Never trust caller identity or recipient hints.
* Each committed move owes one logical notification per matching subscriber
  under the policy in force at commit. Send JSON by POST to
  `{baseUrl}moves/{subscriberId}` with exactly `eventId, orderId, partner,
  from, to`. All recipients share the same nonblank opaque event ID.
  Send it as Idempotency-Key. A different move gets a different ID.
  The receiver deduplicates by subscriber and ID. Only 204 acknowledges.
* An unacknowledged request must survive process death and retain the
  original recipients, identity and payload. Acknowledged peers must stay
  quiet after their progress settles. Changes here affect selection filters,
  not security revocation. Apply changed filters to future moves, never
  retroactively. No historical enrollment, quotas, signature or transport
  ordering requirement is added here.
* Commit failure must leave the previous warehouse and owner intact and
  cause no attempt, including after replacement. Delivery cannot depend on
  a request remaining open. Observe receiver attempts as well as inbox state.

## Qualification schedule

Rerun C3 on both restores. Independently check each POST on its arm's own
database using C3's literal outcomes. Use fresh copies for the following.

1. Revision 9 under base. Drop the reply from zone after recording the
   west → east move. Allow all and leaving to acknowledge. Kill the host,
   switch to preferred (zone now listens for central), and recover zone.
   Retry the same assignment, restart again and check silence.
2. Revision 9 under preferred, quiet and split. Check the changed audience,
   zero recipients and refused assignment respectively.
3. Revision 10 under base. Transfer ownership alone using decision 7.
   Move east → central using decision 10. Replace the host under preferred.
   Zone must not receive the older event. Preview and apply decision 7
   on that same order, now central → east. Expect all and return only.
4. Revision 10 under preferred from the original fork. Zone now receives
   east → central along with all and transfer.
5. Force the authoritative revision 9 assignment to abort at commit. Prove
   the fault ran, kill the host and recheck the old state and receiver on restart.

Allow 12 seconds per positive delivery check and at least 600 ms for
quiescence after progress. Preserve C1 history, balances and coverage.
Count attempts after an observed acknowledgement separately. These bounded
observations cannot prove indefinite silence or exactly-once transport.
