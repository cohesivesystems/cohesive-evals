# I7 · Preserve an operator's ship date

[Product request](task.md) · [I6 reference](../partner-corrections/README.md) · [SDK audit and executable probes](SDK-AUDIT.md)

A partner changes a date, a note and the quantity together. Both applications
keep the operator's date, apply the other two changes and record the rejected
proposal in the same transaction. The original order history layout stays intact.

## Implementations

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Protect the date, even on confirmation | [Authenticated row update](conventional/Rescheduling.cs) | [Atomic Process and transition](cohesive/Rescheduling.cs) |
| Advance origin, adjust stock and record the decision | [Locked row and Npgsql batch](conventional/binding.patch) | [Atomic intake Process and entity creation](cohesive/binding.patch) |
| Preserve progress across the release | Reuse the source cursor under the existing key | [Declare compatible contracts](cohesive/IntakeUpgrade.cs) and let the SDK migrate under the ledger lock |
| Explain an earlier revision | Query by order and revision | Point-read the decision entity by order and revision |

Both persist a stable operator ID. The decision records the proposed and
retained dates and the operator at that time. The [public DTO](common/Delivery.cs)
gives this specific decision its field and reason codes. Only the label
changes on restart. Delivery fields live on the intake receipt. Existing
receipt quantity still means the quantity accepted on the original push.

## Checkpoint migration

The [first SDK build](https://github.com/cohesivesystems/cohesive/commit/5dc4e2de)
rejected I7 before source I/O. The optional fields changed the acquisition
and publication fingerprints as well as the command. The [published update](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-7e54b993)
accepts explicitly reviewed pairs. The bindings pin the I6 command and
the old and new request fingerprints for each page format. The host rebuilds
the expected old feed and checks the stored definition, position, isolation
and revision. A metadata receipt advances the ledger revision without
consuming a page. The old receipts remain available.

To regenerate the pins, compile both releases' feeds with the same flow
names and read the ingestion definition from each compilation. Use
`PublicationTarget.Process` from I6 and `CursorPageUpgrade.Between(old, next)`
for each pair. Review the wire semantics before accepting a new pair.
Keep the same partner, paths, cursor format and normalization rules.
Drain old workers before rollout. An in-flight external call cannot be
revoked by fencing its checkpoint. The extra contract inventory is specific
to the Cohesive upgrade. The I7 handoff exercises live GET and POST.
Archive recovery is covered separately in the retained suites.

The [migration probe](migration_probe.py) isolates the POST scope on a
fresh I6 restore. A kill at the metadata commit left all six original
receipts and all three issues intact, with no POST observed. After the
next boot it received the exact continuation and appended one metadata
receipt. Another kill and restart added none. See [evidence](migration-results.json).

## Checkpoint

Start each condition on its own I6 binary and restore the I5 snapshot used by I6.
A replay of the original push creates a saved GET cursor. Drive the final correction
and repeat. Save the database, identities, latest source tokens and public
history. Capture both local IDs for `ext-17`. The carton order is at revision
3 with three units. The other partner has a separate order. There are zero
free units, two open issues and one resolved issue. Preserve those receipts.
Retire earlier carton pages and record every GET cursor. The first request
must present the exact continuation. Never reseed the order or its history.

## Independent checks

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

The [oracle](override_checks.py) checks physical versions on retries and
uses a deferred database trigger to stop at commit. The [GET source](live.py)
records its own cursor sequence. The [POST source](amendments.py) refuses
retired pages and repeats the interrupted page. Neither supplies the
oracle's expected order state.

## Qualification

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

Both references passed both schedules and all 14 planted defects failed at
their required assertions. The interrupted acknowledgement
produces carton pages `0, 1, 1, 2, 3, 4, 5, 6`. The extra fetch of page 1
does not repeat the stock release. The final state has two protected orders,
three skipped dates and zero free units. The separate rollback restore ends
at revision 5 with one free unit.

| Planted change in each reference | Required failure |
|---|---|
| Overwrite a protected date, or suppress its sibling note | `committed/delivery` |
| Report success without applying the amendment | `committed/revision` |
| Insert a second decision under another key | `committed/decision-count` |
| Share a decision across orders | `committed/other/decision-5` |
| Read today's date to explain an earlier revision | `second/decision-5` |
| Derive field identity from the translated label | `renamed/decision-5` |

An early conventional control inserted two rows in one command. The
application's row-count check rolled it back, so the grader missed its
commit barrier. That setup failure earned no credit. The final control
uses two commands and requires the grader to observe both committed rows.

Both references also passed I1–I6, history, attribution and the five
cancellation schedules (310 observations per condition). Separate I6
[issue-write probes](../partner-corrections/loss_checks.py) on I5 snapshots
saw pages `1, 1, 2, 3, 3` in both cases. All 19 I2–I7 grader tests passed.

The retained suites run on separate restores of the same application sources.
The recorded development run checked source hashes before combining the I7
and retained results. The command below runs them in sequence. This evaluates
reference behavior and recovery. It does not measure independent authors,
throughput or a rolling deployment.

## Reproduce

Complete the [I6 instructions](../partner-corrections/README.md#reproduce).
Keep the same checkout, shell, Python path and scratch directory.
The runner verifies the parent application, original database and package
hashes. Each invocation needs a fresh output directory.

```sh
gh release download eval-sdk-7e54b993 --repo cohesivesystems/cohesive --dir "$scratch/overrides-sdk"
python3.11 -m unittest discover -s "$tasks/partner-overrides"
python3.11 "$tasks/partner-overrides/qualify_overrides.py" \
    "$scratch/corrections-conventional" "$scratch/conventional" "$scratch/overrides-conventional"
python3.11 "$tasks/partner-overrides/qualify_overrides.py" \
    "$scratch/corrections-cohesive" "$scratch/postgres" "$scratch/overrides-cohesive" --sdk "$scratch/overrides-sdk"
python3.11 "$tasks/partner-overrides/migration_probe.py" "$scratch/overrides-cohesive"
```
