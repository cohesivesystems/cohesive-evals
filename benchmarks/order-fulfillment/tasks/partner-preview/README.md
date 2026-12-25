# I7.6 · Preview a delivery policy

[Issue #507](https://github.com/cohesivesystems/cohesive-evals/issues/507) · [Product request](task.md) · [Previous rollout](../partner-rollout/README.md) · [Independent checks](preview_checks.py)

These are development references. No author sessions, throughput comparison or change to v1 scores.

## What would change in North?

The approved rule, `date/v3`, gives partner dates priority over eligible planning dates. The proposal, `date/v4`, puts planning first for expedited orders, while reducing its window from 24 hours to 30 minutes after publication. Operator promises still take precedence. Notes keep their original policy.

| Order | At the first cutoff under v3 | Proposed v4 | Impact |
|---|---|---|---|
| First | Partner Feb 14 | Planning Feb 16 | Date and source |
| Protected | Operator Feb 25 | Operator Feb 25 | None |
| Live | Partner Feb 13 | Partner Feb 13 | Planning 909 becomes ineligible |
| Expired | Partner Feb 15 | Partner Feb 15 | None |
| Equal | Partner Feb 16 | Planning Feb 16 | Source only |

The first preview at 2027-01-18 08:13:20 UTC covers revisions
`3,7,22,3,3`. Two orders change source and one changes date. At 08:15:20
planning revision 910 proposes Feb 28 for the live order. Order revision
23 now changes both date and source. The second preview has three affected
orders, two date changes and three source changes. Each order counts at
most once in the affected total.

With the original facts, at 08:33:20 the first and equal-date planning
proposals reach exactly 30 minutes. Neither is eligible. The preview then
reports zero changes to winners, with the new exclusions still visible.
This third observation tests the cutoff. The first two previews each have
a corresponding real approval on a disposable restore.

## Reference comparison

| Responsibility | [Conventional](conventional/Preview.cs) | [Cohesive](cohesive/Preview.cs) |
|---|---|---|
| Choose a rule | [Switch on version and select the expiry window](conventional/binding.patch) | [Declare v4 with the existing guarded source builder](cohesive/binding.patch) |
| Read the cutoff | Extract and reuse the existing Npgsql history query | Read the existing audited revision with `ReconciliationSnapshot.ReadAsync` |
| Compare | Invoke the date helper twice with the same facts | Pass captured cuts and one instant to `Dates.Preview` |
| Count | Compare values, sources and actors and count their union | Use the SDK's ordered comparison rows and counts |
| Approve | Commit guarded updates from v3 to v4 | Reuse the per-order atomic Process and transition with an expected rule |

Against the sealed I7.5 trees, per-file `git diff --no-index --numstat`
on the application C# files gives +115/−26 conventional and +72/−10
Cohesive. Both totals include the shared 31-line preview route. They
exclude the authentication fixture, packaging and grader. The conventional
diff moves the existing history query into a reusable method. Separately,
the SDK change adds 96 and removes two production C# lines. These counts
describe this implementation pair only.

The [common HTTP adapter](PreviewRoute.cs) checks console access, scopes
the roster and parses the revision list. Both applications still own the
proposal, population, authorization and approval. The SDK takes a bounded
collection of already authorized snapshots and does no I/O during
comparison. Neither implementation rewrites proposals during approval.

The roster and its order are fixed across both runs. A preview without
`at` reads the latest available revision of each order separately. The
response carries the IDs and revisions used. To reproduce it, supply the
same time and revisions in that roster order. This is a reproducible
per-order cut. It does not provide a simultaneous warehouse-wide database
snapshot or bind a later approval to an earlier preview. Approval applies
the proposal to the latest eligible orders through a separate command.

## Qualification

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

The prior host recovers identities from the orders' authenticated origin
endpoints and completes I7.5 on its own data, including the interrupted
commit and partner amendment. The new binary runs against three restores
of this approved archive.

1. Preview the five North orders, repeat, test expiry, add a planning amendment and preview again. Re-read the exact original decisions at the original revisions and cutoff.
2. Apply v4 on a fresh copy without the amendment. Compare each committed decision with its predicted after value and its historical revision with its predicted before value.
3. Repeat on a second copy with the amendment. On each copy check the ordinary read, notes, South control, retry, and replay of historical preview rows after approval.

The grader uses the roster, known proposals, recorded source revisions
and explicit expected change sets. It checks full decisions, including
exclusions and alternatives. It verifies authentication, unauthorized
roles, malformed and missing revisions, a different warehouse and policies
outside v3. The PostgreSQL check covers row contents and physical versions
of all application tables, including audit, cursor and receipt rows.
A private provider observes one startup poll per restore, with the next
scheduled poll outside the test window. Any extra provider request during
the preview fails the check.

| Broken behavior in each condition | Required first failure |
|---|---|
| Approval writes the old rule despite the proposed forecast | `commit/first` |
| Keep the 24-hour window | `initial/live` |
| Always read the latest revision | `pinned/live` |
| Rewrite an unchanged policy column on preview | `initial/no-write` |
| Fetch the partner page again | `initial/no-calls` |

Each control is rebuilt from the same reference. A build, registration or
transport failure cannot qualify a control. The retained run uses the
same application sources on earlier independent snapshots.

## Reproduce

Prepare [I7.5](../partner-rollout/README.md#reproduce) with its own prior
archives. Use fresh output directories and the [evaluation SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-fef34a79).

```sh
gh release download eval-sdk-fef34a79 --repo cohesivesystems/cohesive --dir "$scratch/preview-sdk"
python3.11 -m unittest discover -s "$tasks/partner-preview"
python3.11 "$tasks/partner-preview/qualify_preview.py" \
  "$scratch/rollout-conventional" "$scratch/freshness-conventional" \
  "$scratch/explanation-conventional" "$scratch/precedence-conventional" \
  "$scratch/release-conventional" "$scratch/conventional" "$scratch/preview-conventional"
python3.11 "$tasks/partner-preview/qualify_preview.py" \
  "$scratch/rollout-cohesive" "$scratch/freshness-cohesive" \
  "$scratch/explanation-cohesive" "$scratch/precedence-cohesive" \
  "$scratch/release-cohesive" "$scratch/postgres" "$scratch/preview-cohesive" \
  --sdk "$scratch/preview-sdk"
```
