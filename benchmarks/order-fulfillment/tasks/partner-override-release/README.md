# I7.1 · Release a ship-date override

[Issue #502](https://github.com/cohesivesystems/cohesive-evals/issues/502) · [Product request](task.md) · [I7 parent](../partner-overrides/README.md) · [Sequence](../../sequences/HISTORY-AND-INTEGRATIONS.md#field-reconciliation)

[Conventional patch](conventional.patch) · [Cohesive patch](cohesive.patch) · [Independent grader](release_checks.py)

Give authors only the product request and inherited contracts. This is reference
qualification on the I7 SDK. There were no author sessions.

## Implementation

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Keep the last explicit partner request | Bind the incoming date separately from the effective date in the existing Npgsql batch. | Extend the intake creation and advancement transitions with the date and its source revision. |
| Renew a promise | Set a new ID in the operator's UPDATE. | Bind a fresh ID to the authenticated edit and assign it in the protection transition. |
| Return to partner control | Lock the intake row, check the ID and date, restore the date and commit. | Point-read the intake entity inside an atomic Process. A typed transition tests the ID and date and clears protection. |
| Serve the console | Map the header and results in ASP.NET. | Map the same header and results in ASP.NET. Bind console and partition authorization to both atomic commands. |
| Upgrade existing data | Add columns and backfill from the current order and decision rows. | Use the same SQL strategy against mapped tables. Pin the original admission command for the SDK checkpoint migration. |

Both implementations use an empty partner date for unknown and revision zero
when the originating revision is unavailable. An I7 order without protection
can carry its displayed date forward. A protected order can use a skipped
proposal **only when its revision equals the current partner revision**.
Otherwise protect the promise until a new explicit proposal arrives. A restart
cannot mint another identifier for an existing promise.

## Why the latest skipped change is insufficient

On separate restores of each I7 reference, the partner supplied February 1
at revision 4. Operator A promised February 2. Revision 5 requested February 3,
changed the note and returned one unit of stock. The source repeated 5 and 4,
then supplied one more amendment. All dates are in 2027.

| Revision 6 input | Effective date | Latest skipped date | Correct fallback if tracked from the start |
|---|---|---|---|
| Date omitted | Feb 2 | Feb 3 at revision 5 | Feb 3 |
| Explicit Feb 2 | Feb 2 | Feb 3 at revision 5 | Feb 2 |

The [probe](audit_release.py) verified the actual inputs and compared the
full intake and skipped-date rows within each condition. Both pairs matched.
The origin, delivery and decisions for revisions 4–6 also matched. Both
retained the note and one free unit. [Results](audit-results.json) cover
four restores. This comparison excludes transport ledgers and system row
versions. A different page digest can distinguish payloads without supplying
the original date.

The [conventional update](../partner-overrides/conventional/Rescheduling.cs)
and [Cohesive transitions](../partner-overrides/cohesive/binding.patch) record
only differing proposals under protection. Both store the effective date
and operator. A later silent revision could mean either row in the table.
For these inherited orders, require confirmation. Do not infer a date from
the operator's promise or an earlier skipped change.

## Cohesive capability audit

Reviewed the I7 [published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-7e54b993).
I7.1 can use the existing transaction and transition APIs.

| Capability | What the application must decide |
|---|---|
| [SourceCommand](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Api.Execution/Services/SourceCommand.cs) binds source identity. [Service groups](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Api.Execution/Services/ServiceSubjectGroup.cs) support protected commands. | Bind the release to a console operator. Keep proposals scoped to the local order and trusted partner. A partner payload cannot release an override. |
| [Atomic PostgreSQL point reads](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs#L383-L414) lock the existing entity and authorize the read. I7 already uses an [atomic edit](../partner-overrides/cohesive/Rescheduling.cs). | Read the same intake row for release, manual edit and amendment. Compare the override identity under that lock. Restore the partner date and clear protection in one transition. |
| [Entity history](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Storage/EntityHistory.cs) reads visible revisions and correlated recorded events. [Cursor ingestion](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Integrations/Authoring/HttpCursorIngestion.cs#L301-L338) records a page digest and position. | Neither reconstructs an unrecorded field proposal. Preserve explicit equal values on admission, independently of whether a skipped decision is needed. |
| [CursorCommandMigration](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Integrations/CursorCommandMigration.cs) can carry a checkpoint to a reviewed successor. | If the admission contract changes, pin the actual I7 command and successor. Check each feed, retain receipts and test an interrupted migration. The [I6 → I7 pins](../partner-overrides/cohesive/IntakeUpgrade.cs) cover only that earlier change. |
| [ScopedSelection](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Configuration/README.md#L40-L62) resolves layered configuration choices. | Its tiers select a whole configuration. The application still needs per-order field ownership, explicit absence and independently advancing source revisions. |

For I7.1, extend intake with the last explicit partner date and its revision,
plus the current override identity. On creation and on every accepted newer
amendment, retain a supplied date even under protection. On omission preserve
the prior contribution. Give existing protected rows a stable override identity
once. Leave uncertain contributions unknown. An unprotected I7 date can be
retained without inventing the revision that supplied it. A fresh manual edit
must never replace a known partner contribution.

Keep the conflict rule in the domain for now. I7.2 will test whether a reusable
field policy helps when a second independent source competes for the same field.

## Independent qualification

The [runner](qualify_release.py) builds each sealed I7 parent and drives
the source before taking four private PostgreSQL snapshots. An idle snapshot
supports the I7 checks. One has a current skipped decision and an unprotected
order. The other two contain the histories above. The [source](proposals.py)
accepts the retired feed's final cursor. The grader uses fixed expected
responses independent of the application and fixture data.

| Schedule | Required observation |
|---|---|
| Upgrade with both feeds disconnected. Revision 5 itself has a skipped proposal. A different partner's order has an unprotected date. | Restore Feb 3 on the first. Manually protect the second, restart and release to Feb 7. Preserve stock. |
| Upgrade both histories above while protected. Restart twice. | Same override identity, old explanations and progress. Release returns PartnerDateUnknown. A newer omission or stale replay cannot establish the missing date. |
| Revision 7 omits the date and an old 5 reappears. Revision 8 requests Feb 4. At 9 omit the date or explicitly request Feb 2. Repeat 9 and 8. | Stay protected until release. Restore Feb 4 or Feb 2 respectively. Clear protection even when the visible value stays equal. The next partner date applies. |
| Accept a dated order after upgrade. Protect twice with the same actor and date. Try the first identifier. | Reject the stale release. A release of the latest promise restores the original partner contribution without another poll. |
| Try anonymous, partner and automated callers, a missing order and a different partner's order with the same external ID. | Verify authorization, identity isolation and absence of side effects. |
| Race release with a newer dated amendment in both commit orders. Interrupt release before commit. Lose a committed response and retry before and after another manual edit. | Verify atomic rollback, convergence, safe replay and rejection of the old identifier. Inspect retained decisions, reservations, stock and source traffic independently. |

The omission schedule also runs both races. A deferred trigger holds the first
writer until PostgreSQL reports a blocked second writer. Releasing first leaves
no skipped decision for revision 11. Amending first records the skipped date
at 12 before release restores it. A missing lock witness fails setup. The
[shared fixture](fixture.patch) withholds a successful reply after commit,
then the grader kills the host and retries after restart.

### Qualification evidence

[Conventional](conventional-results.json) · [Cohesive](cohesive-results.json)

| Deliberate defect per condition | Required assertion | Wrong observation |
|---|---|---|
| Guess from an earlier skipped date | `legacy/unknown` | 204 instead of 409 |
| Discard an explicit proposal equal to the promise | `fallback/matching` | Feb 4 instead of Feb 2 |
| Clear the partner contribution on omission | `release` | 409 instead of 204 |
| Honor an obsolete identifier after renewal | `stale/release` | 204 instead of 409 |

The same application sources run the two I7 crash schedules and earlier
positive suites on separate restores. I7 prepares the saved feed positions
so every migrated checkpoint comes from the direct parent. No multi-hop
upgrade from I6 or older is claimed. The earlier suites keep their original
expected results. Build and fixture failures cannot count as detections.

## Reproduce

Follow [I7 reproduction](../partner-overrides/README.md#reproduce) first.
Use the same shell and both passing output directories. The probe verifies
the application files against I7, checks each local dump against its run
report and starts isolated providers and databases.

```sh
python3.11 "$tasks/partner-override-release/audit_release.py" \
    "$scratch/overrides-conventional" "$scratch/overrides-cohesive" "$scratch/release-audit.json"
```

For qualification, reuse the I7 and A2 outputs. The standalone runner runs
the release and retained suites sequentially. The recorded run used the same
functions on separate restores concurrently, checking each application from
its own I7 source.

```sh
python3.11 -m unittest discover -s "$tasks/partner-override-release"
python3.11 "$tasks/partner-override-release/qualify_release.py" \
    "$scratch/overrides-conventional" "$scratch/conventional" "$scratch/release-conventional"
python3.11 "$tasks/partner-override-release/qualify_release.py" \
    "$scratch/overrides-cohesive" "$scratch/postgres" "$scratch/release-cohesive"
```
