# C2 · Explain and preview a blocked warehouse change

An operator wants to review a partner request that lost to an earlier
manual assignment. Explain the original decision and show what assigning
the requested warehouse **now** would do, without saving anything.

Continue on the upgraded [C1](../task.md) application and database. Only
the warehouse field is under review. Acceptance means the existing
operator assignment action with the saved requested value and the
current console identity. It does not remove protection, restore an old
order or resubmit the partner page. Stock, quantity, note, date,
decisions and feed positions stay as they are. External reservations
and customer notifications are outside this step.

## Public contract

Console GET `/orders/{id}/warehouse/decisions/{revision}/preview` returns
200 with exactly these fields.

* `orderId`, `partner`, `externalId`, `decisionRevision` and
  `currentRevision` identify the source, decision and live order.
* `decision` is the unmodified C1 warehouse explanation at that revision
  with `field`, `reason`, `requested`, `retained` and `protectedBy`.
* `before` and `after` each contain `warehouse` and `protectedBy`.
  `before` is the current assignment. The proposed owner is the
  authenticated operator, including when the warehouse already matches.
* `warehouseChanged` and `ownerChanged` are independent booleans.
  Return the preview even if neither changes.

The credential, stored decision and current order are authoritative.
Ignore actor and value hints. Missing or invalid credentials return 401.
Partners and bots get 403 before lookup. For a console user return 404
for a missing order or absent warehouse conflict, even with a date
conflict or the same external number at another partner.

## Qualification

Use settled boundaries. The grader compares the full response against
independent scheduled facts and compares each prediction with a real
C1 assignment by the same actor on its own disposable restore. The
original applications, credentials, data and grades remain sealed.

1. At the C1 handoff the current revision is 9. Review revision 7 as
   both operators. Repeat with forged hints and after restart.
2. On a **separate copy**, assign east as A using C1. Then ingest the next
   amendment for central with a new note. Review both revisions. Verify
   no change, owner-only change and a change of both fields.
3. Compare database contents and physical row versions, assignment
   histories, orders, allocations, repaired gaps, coverage and partner
   call logs around preview requests. Permit one ordinary startup poll
   per feed. Exclude only runtime cluster bookkeeping. A preview must
   never dispatch a command to test what would happen.
4. Challenge the checks with a wrong historical actor, a projection
   that uses the historical assignment as today's input, and a hidden
   write with an unchanged public value. Require specific mismatches.
   Build or fixture failures cannot establish detection.

This step does not promise a serializable view during concurrent edits.
