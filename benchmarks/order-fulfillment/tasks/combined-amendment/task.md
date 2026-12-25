# C1 · Keep an operator’s warehouse assignment during partner amendments

An imported order awaits its first external reservation. A console operator
can assign it to a warehouse. Continue to apply partner amendments, but
keep that assignment when the partner requests a different warehouse.
Explain the conflict even after a later edit. Do not reserve externally
or notify customers at this stage. The existing local stock allocation
is independent of warehouse routing.

Continue the same application and database from the I8 feed handoff.
Keep the original order keys, stock, receipts, decisions, issue dispositions
and opaque continuations. Reuse the existing operator identities.
In this increment only the live carton feed supplies the optional
`warehouse` field on amendments. Values are east, west or central.
An omitted field leaves the current assignment alone. A matching request
does not lift protection or create a conflict. Apply unrelated fields,
stock and the revision exactly once even when a warehouse is blocked.
An old or duplicate amendment cannot change or recreate a decision.

* Console GET `/orders/{id}/warehouse` returns 200 with `warehouse` and
  `protectedBy`. Existing orders default to east and an empty actor.
* Console POST to the same route takes `{"warehouse":"west"}`, records
  the authenticated operator and returns 204. Invalid codes return 400.
* Console GET `/orders/{id}/warehouse/decisions/{revision}` returns 200
  with `field` equal to warehouse, `reason` equal to ManualOverride,
  `requested`, `retained` and the original `protectedBy`. Use the order
  and partner revision, independent of the ship-date explanation.
* Missing credentials return 401 and non-console credentials 403, before
  lookup. Authorized requests for an absent order or decision return 404.

After restart the prior decisions must still be readable. Both partners
can use the same external number. Their orders must remain independent.
Preserve coverage, including distinct positions and lag for the new pages.
The sealed schedule checks stable poll boundaries with the existing 15 s
deadline. Concurrent operator edits and source polling are outside C1.

## Parent and independent evidence

Start the C# hosts on their respective pinned I8 application and idle
archive. For Alchemy, continue the native remainder application and
database through the two-source ingestion slice first. It must reach the
same I8 opening through real source calls. The common admission gate
checks both coverage reports at each page, prior issue repair, operator
identity, both origins, stock and a ship-date decision. Capture a fresh
database per condition after the final I8 page. Apply only the C1 changes
to that condition's exact application. No order reseeding, table copying
between conditions, or transplant of P or W checkpoints.

Use the supplied five-page extension to the I8 dispatch manifest with
the test clock at 1800001500. Archive each successful application's
database after the second start. A missing parent, build, launch or
fixture failure cannot earn a behavioral grade. Exercise controls for
overwriting the manual assignment, dropping the mixed note and fetching
the current actor instead of reading the original decision.
