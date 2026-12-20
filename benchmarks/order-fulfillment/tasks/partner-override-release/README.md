# I7.1 · Release a ship-date override

[Issue #502](https://github.com/cohesivesystems/cohesive-evals/issues/502) · [Product request](task.md) · [I7 parent](../partner-overrides/README.md) · [Sequence](../../sequences/HISTORY-AND-INTEGRATIONS.md#field-reconciliation)

**Status** — I7 upgrade audit complete. I7.1 reference implementations and grading are pending. Give authors only the product request and inherited contracts.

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

## Independent qualification plan

Use each arm's own I7 data and a private log of authenticated actions and
source inputs. Never compute expectations from the candidate's decisions.
Carry forward I7 recovery, inventory, partner isolation and earlier suites.

| Schedule | Required observation |
|---|---|
| Upgrade both histories above while protected. Restart twice. | Same override identity, old explanations and progress. Release returns PartnerDateUnknown. A newer omission or stale replay cannot establish the missing date. |
| From each restore send revision 7 requesting Feb 4. At 8 either omit the date or explicitly request Feb 2. Repeat 8 and 7. | Stay protected until release. Restore Feb 4 or Feb 2 respectively. Clear protection even when the visible value stays equal. The next partner date applies. |
| Accept a dated order after upgrade. Protect twice with the same actor and date. Try the first identifier. | Reject the stale release. A release of the latest promise restores the original partner contribution without another poll. |
| Try anonymous, partner and automated callers, a missing order and a different partner's order with the same external ID. | Verify authorization, identity isolation and absence of side effects. |
| Race release with a newer dated amendment in both commit orders. Interrupt release before commit. Lose a committed response and retry before and after another manual edit. | Verify atomic rollback, convergence, safe replay and rejection of the old identifier. Inspect retained decisions, reservations, stock and source traffic independently. |

Plant latest-skipped fallback, dropped equal proposals, omission-as-clear and
stale-release defects in both references. Require each named assertion to fail.
Report build, fixture and missed interruption barriers separately. No author
sessions or v1 scoring changes are part of this audit.

## Reproduce the audit

Follow [I7 reproduction](../partner-overrides/README.md#reproduce) first.
Use the same shell and both passing output directories. The probe verifies
the application files against I7, checks each local dump against its run
report and starts isolated providers and databases.

```sh
python3.11 "$tasks/partner-override-release/audit_release.py" \
    "$scratch/overrides-conventional" "$scratch/overrides-cohesive" "$scratch/release-audit.json"
```
