# I7 · Preserve an operator's ship date

[Product request](task.md) · [I6 reference](../partner-corrections/README.md) · [SDK audit and executable probes](SDK-AUDIT.md)

Status — capability audit complete. The following is a proposed independent
schedule for qualification. No I7 reference has been graded.

## Checkpoint

Start each condition on its own I6 binary. Drive the final correction
and repeat. Save the database, identities, latest source tokens and public
history. Capture both local IDs for `ext-17`. The carton order is at revision
3 with three units. The other partner has a separate order. There are zero
free units, two open issues and one resolved issue. Preserve those receipts.
Retire earlier pages at the external source. After upgrade, the first request
must present the exact continuation. Never reseed the order or its history.

## Proposed checks

Use synthetic dates in February 2027. Unless stated otherwise, keep the SKU
and quantity unchanged. Record expected values from this schedule independently
of application metadata, audit labels and transition guards.

| Action | Required observation |
|---|---|
| Carton partner sends revision 4 with February 1 and “Front desk”. | Both fields appear on the original order. No skipped field. |
| Operator A sets February 2. Try a partner, an automation credential and no credentials. | Only A succeeds. Failed attempts leave the date, ownership and activity intact. |
| Revision 5 requests February 3, “Side entrance” and two units. | Keep February 2. Apply the note, return one unit and advance to 5. Record a single date decision under revision 5 identifying A. |
| Stop after that commit but before checkpoint confirmation. Restart and resend 5, then 4. | Resume at the outstanding page. No repeated stock movement, decision, history edit or revision regression. |
| Revision 6 requests February 4 and omits the note. | Preserve February 2 and “Side entrance”. Account for revision 6 with its own skipped-date decision. |
| Operator B sets February 5. Change the display wording and restart. | Looking up revision 5 still shows February 3 proposed, February 2 retained, A and the same machine-readable reason. Revision 6 still shows February 4 proposed. |
| Send the other partner an amendment for its own `ext-17` with a date and a forged protection hint. | Apply the new date. No decision or protection crosses the partner boundary. |
| Spend the returned unit on a new order. Operator A confirms its current date. Send a different date and note. | The explicit confirmation protects the date despite no visible value change. The new note applies. |
| On a separate restore, interrupt the mixed amendment just before commit. | No partial note, quantity, stock, origin or decision survives. Replaying the page produces the same revision 5 result exactly once. |

Check that decisions are console-only and keyed by order and revision.
Rerun the original push retry, earlier issue queries and I1–I6 retained
checks. Report setup or missed fault windows separately from named failures.

Plant defects for whole-record skipping, last-write-wins dates, ownership
inferred from display text, explaining with current values, cross-partner
identity, duplicate decisions and advancing the cursor before commit.
Fix the wire contract, observation names, deadlines and fault barriers
before comparing implementations.
