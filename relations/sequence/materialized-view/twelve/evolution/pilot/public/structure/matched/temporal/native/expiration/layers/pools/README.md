# Stage 23 · Equipment pool utilization

[Requirement](requirement.md) · [Matched design](protocol.md) · [Prediction questions](questions.md)

The same unit can appear several times on one load, belong to different
pools at different assignment times, and resolve to different names.
Changing the pool history can merge groups. Changing a name can change
the number of distinct types without changing group membership. A load
can require a refresh even if both counts stay the same.

## Matched results

**Both stacks delivered eight correct final implementations. Cohesive
required fewer production edits, but three of its drafts could not start.**
All 16 final applications passed 90 checks and reopened with sources
hidden. This cohort shows a difference in effort and draft reliability,
with no observed difference in escaped defects.

| Eight independent sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Fully correct read-only reviews | 6/8 | 6/8 |
| Current assignment names | 88/88 | 88/88 |
| Proposed assignment pools | 88/88 | 88/88 |
| Complete ordered load summaries | 40/40 | 40/40 |
| Current refresh sets | 80/80 | 77/80 |
| Proposed refresh sets | 79/80 | 75/80 |
| Actual summary changes | 79/80 | 80/80 |
| Read-only charged tokens | 80,672 | 56,277 |
| Drafts passing all checks and reopen | 8/8 | 5/8 |
| Finals passing all checks and reopen | 8/8 | 8/8 |
| Production lines added plus removed | 299 | 188 |
| Existing methods edited with signature preserved | 24 | 16 |
| Draft writing tokens | 131,692 | 103,362 |
| Verification tokens | 41,644 | 47,634 |
| Total implementation tokens | 173,336 | 150,996 |
| Median implementation tokens | 22,056 | 18,494.5 |

### What reviewers understood

Every reviewer resolved the historical rows and computed every aggregate
correctly. Predicting which loads the service would refresh was harder.
On event 2, shortening the end of a pool interval changes only B's
summary, but A, B and C must all refresh. One reviewer on each stack
predicted just B. A second Cohesive reviewer overpredicted seven current
or future refresh sets. One conventional reviewer expected a market
rename to change A's summary even though its distinct count stays fixed.
These four reviews account for all errors. All 16 responses were valid.
Cohesive reviewers spent 30.2% fewer charged tokens overall.

### Where the edits went

All eight Cohesive authors changed LoadSearch.Open and LoadSearch.Build.
The conventional authors changed the reader, reverse lookup and document
assembly. Two also changed the ProjectEquipment signature, counted by
Roslyn as one deletion and one addition each. The shared task of adding
the summary getter counts in the line diffs. The method metric excludes
properties. Both metrics exclude the supplied contract, SDK work and
temporary verification code.

Cohesive changed fewer lines in all eight pairs (37.1% fewer overall).
Its authors used 21.5% fewer tokens before verification, then spent 14.4%
more on verification. Total implementation cost was 12.9% lower, with
fewer tokens in six pairs. The difference was 23.1% for build-only
review and 2.1% for executable review. Each condition has just four
pairs. The executable reviews allowed reviewer-written scratch checks.
All eight recorded a successful run. Two conventional sessions first
hit an offline restore error or a test compilation error and recovered.

| Parent / repeat | Review | Tokens, C# / Cohesive | Changed lines, C# / Cohesive |
|---|---|---:|---:|
| 2 / 1 | Executable | 23,138 / 22,023 | 29 / 23 |
| 3 / 1 | Build | 19,595 / 16,693 | 34 / 23 |
| 1 / 1 | Executable | 22,168 / 23,138 | 39 / 23 |
| 4 / 1 | Build | 23,430 / 17,023 | 45 / 24 |
| 2 / 2 | Build | 21,020 / 19,966 | 32 / 24 |
| 1 / 2 | Build | 25,030 / 14,792 | 39 / 24 |
| 4 / 2 | Executable | 21,944 / 21,951 | 47 / 24 |
| 3 / 2 | Executable | 17,011 / 15,410 | 34 / 23 |

### A failure the compiler missed

Three Cohesive drafts built successfully but failed during relation
construction. Each omitted ShapeIgnore on the computed getter. These are
runtime setup failures, so their behavioral checks are blocked. All three
build-only authors added that single attribute in review and passed the
independent final grade without seeing the grader. Compare the
[draft](results/Cohesive-4-1-draft.cs) and
[final](results/Cohesive-4-1-final.cs). All other submissions were
byte-identical across checkpoints.

The [guide extract](computed.md) appeared in the command output before
the draft edit in all five successful Cohesive drafts. For the three
failed drafts it first appeared in review, before the fix. This is
observable exposure. We cannot infer what an author read or establish
a causal effect of the guide. A diagnostic naming the unmapped property could
make this failure easier to catch.

### Evidence and limits

The [paired summary](summary.json), [read-only grades](reviews.json),
[submission records](results/results.json) and [guide evidence](guide.json)
use four stage 22 parent pairs twice on GPT-6.2 Sol. Read-only and
implementation sessions were separate. Charged tokens are uncached input
plus output, summed within each phase. All 32 sessions completed. Raw
transcripts stayed local. The controller logged skill-install and
notification warnings. Source receipts, grades and counters were reconciled
independently. With only four distinct application pairs this cannot
establish a general maintainability advantage or measure human effort.

## Local qualification

Both [conventional C#](Conventional.cs) and [Cohesive](Cohesive.cs) passed
84 inherited and six new checks and reopened with the sources hidden.
All eight unchanged stage 22 parents passed the inherited checks and failed
at EV-23-1. The [manifest](manifest.json) records the qualified sources,
controller, feeds, fixtures and application pairings.

| Check | Observed behavior |
|---|---|
| EV-23-1 | Build detail and stored summaries with duplicate assignments, missing catalog data, null and empty pools, case distinctions, gaps and empty loads |
| EV-23-2 | Widen an interval, fault the second page, check rollback, retry and verify route isolation |
| EV-23-3 | Merge pools, then collapse two resolved names to one distinct type |
| EV-23-4 | Move an assignment across loads and into an expired gap |
| EV-23-5 | Delete a historical winner and expose the older pool beyond the deleted end |
| EV-23-6 | Transfer a pool row across equipment and time, verify both owner sets, successor bounds, repeated delivery and rebuild |

[Fixture rows](Pools.cs.txt) supply literal expected assignments. The
[summary scorer](Summary.cs.txt) uses those rows and independent sets to
check the public value and the stored JSON. The [six defects](faults.json)
were caught at their designated obligations. Counting assignments as units,
dropping empty names and folding case all failed the summary check.

## SDK finding

The first Cohesive reference failed during plan construction with
“Every nested result field must be mapped exactly once.” Its computed
getter had been inferred as another field of the relation. This was
a setup failure. The conventional reference passed that initial run.
[SDK PR #979](https://github.com/cohesivesystems/cohesive/pull/979)
adds an explicit ShapeIgnore attribute for computed properties. Both
qualified references use the same LINQ getter. Its JSON value is persisted
and checked. The getter itself runs in application code. Changing only
its logic requires rebuilding documents because it is outside the plan
fingerprint.

For offline verification use the inherited stage 22 implementation import
paths and run `python3.13 -B -m unittest check_pools`. The read-only
controller uses the review import path first. Grading and review are
separate. Run pool_results.py to regenerate the paired summary from the archive.
