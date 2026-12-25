# I7.3 · Explain delivery terms at a committed revision

[Issue #504](https://github.com/cohesivesystems/cohesive-evals/issues/504) · [Product request](task.md) · [I7.2 parent](../partner-precedence/README.md) · [Independent grader](history_checks.py)

These are development references. Supply only the product request and
inherited contracts to authors. There were no author sessions or v1 score
changes.

## A winner can change without a value change

Both references open the I7.2 database saved after the two competing
writers and before the disconnected withdrawal. A console operator can
query `/orders/{id}/delivery/explanation?at=2`. Revision zero is enrollment
or creation. Each order has its own sequence, independent of the
revision counters used by each source. Omit `at` for the latest decision.

| Revision | Action | Effective date | Winning source |
|---|---|---|---|
| 0 | Upgrade the existing order | Feb 20 | Planning 900 |
| 1 | Planning matches the partner | Feb 9 | Planning 901 |
| 2 | Planning withdraws | Feb 9 | Partner 9 |
| 3 | Partner changes date and confirms the existing note | Feb 10 | Partner 10 |
| 4 | Planning confirms the same date | Feb 10 | Planning 903 |
| 5 | Planning changes only its note | Feb 10 | Planning **903** |
| 6 | Operator A promises that date | Feb 10 | Operator A |
| 7 | Partner requests Feb 11 | Feb 10 | Operator A |
| 8 | Operator B renews the promise | Feb 10 | Operator B |
| 9 | Release the latest promise | Feb 10 | Planning 903 |

At revision 7 the alternatives are planning's Feb 10 and the partner's
Feb 11. The note comes from partner revision 10. Planning 904 supplied the
same note. Both contributions appear even though their values match.

## Implementation

| Concern | [Conventional](conventional/Explanation.cs) | [Cohesive](cohesive/Explanation.cs) |
|---|---|---|
| Declare priority | Ordered proposal arguments, local decision type and selection function | Typed fields, ordered source declarations and override actor |
| Record changes | Install a view over selected columns, a history table and a PostgreSQL trigger | Add rule dependencies and the promise ID to the intake entity's transactional audit |
| Explain both fields | Query one indexed snapshot and project its columns | Read a bounded audit timeline once, select one revision and evaluate both rules on it |
| Preserve provenance | [SQL assignments](conventional/binding.patch) | [Typed transition assignments](cohesive/binding.patch) |

The [SDK implementation](https://github.com/cohesivesystems/cohesive/blob/2979deb7/src/Cohesive.Storage/FieldReconciliation.cs)
uses the same source order for live values and historical explanations.
It returns the winning proposal, ordered alternatives, reason and rule ID.
Applications still authenticate callers, enforce source revisions, set each
field's version and migrate existing data. A note-only update never stamps
the date with its own revision. Both applications recover only the fields
provable from the last saved planning patch. A partner's current order
revision alone cannot date an older note.

The SDK bounds reads at 1,000 stored snapshots by default, including the
opening and stored no-ops. The conventional query can seek to one snapshot.
The SDK audit combines writes to one subject in a transaction. The
conventional trigger records each distinct row state. The qualified writers
make one effective intake update per transaction. This comparison makes no
claim about multi-update transactions, throughput or read latency.
Both references keep the same rule versions throughout the exercise.
Policy rollout will require keeping earlier declarations.

## Qualification

[Conventional results](conventional-results.json) · [Cohesive results](cohesive-results.json)

The grader uses a private ledger of expected contributions. It verifies
the ordinary delivery endpoint too, including the promise owner. A second
partner has the same external ID and a distinct order. Its older note has
unknown provenance. Withdrawing both proposals produces two absent fields.

The run interrupts one transaction while checking the previous explanation
is still visible. Another request loses its successful acknowledgement.
Restart, replay, conflicting retry, delayed partner pages and a stale release
must leave the recorded sequence intact. A different display label is
verified through the earlier console endpoint before reading all ten
revisions in reverse. Responses must match the exact allowlist.

| Planted defect | Required failure in each reference |
|---|---|
| Allow an integration identity to read | `access/ACTIVITY_Bot` |
| Return a private response field | `opening` |
| Guess the revision of an omitted legacy note | `other/unknown` |
| Always serve the latest revision | `history/opening` |
| Ignore an explicit equal-value confirmation | `confirm` |
| Stamp both fields on a note-only change | `independent-revisions` |

The same application sources also run I7.2 and all its earlier positive
checks on separate restores. Setup and build failures cannot count as
detections. The recorded run used the current and retained functions
concurrently on matching application hashes. The standalone runner calls
them sequentially.

During development, the Cohesive reference failed startup on the pre-intake
database because the backfill ran before the table existed. It now prepares
the schema first. The retained intake check starts from that same older
database. The parent evidence check allows a new opaque promise ID across
runs only if both controls and all their replies agree on the ID.

## Reproduce

Continue from [I7.2](../partner-precedence/README.md#reproduce) in the same shell.
Use the I7.1 and A2 outputs from the corresponding chain. The driver
verifies the [SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-2979deb7)
manifest and packages, then relocks the copied application offline.

```sh
gh release download eval-sdk-2979deb7 --repo cohesivesystems/cohesive --dir "$scratch/explanation-sdk"
python3.11 -m unittest discover -s "$tasks/partner-explanations"
python3.11 "$tasks/partner-explanations/qualify_history.py" \
    "$scratch/precedence-conventional" "$scratch/release-conventional" \
    "$scratch/conventional" "$scratch/explanation-conventional"
python3.11 "$tasks/partner-explanations/qualify_history.py" \
    "$scratch/precedence-cohesive" "$scratch/release-cohesive" \
    "$scratch/postgres" "$scratch/explanation-cohesive" --sdk "$scratch/explanation-sdk"
```
