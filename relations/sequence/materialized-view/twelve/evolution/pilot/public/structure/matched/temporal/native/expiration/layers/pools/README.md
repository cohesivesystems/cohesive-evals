# Stage 23 · Equipment pool utilization

[Requirement](requirement.md) · [Matched design](protocol.md) · [Prediction questions](questions.md)

The same unit can appear several times on one load, belong to different
pools at different assignment times, and resolve to different names.
Changing the pool history can merge groups. Changing a name can change
the number of distinct types without changing group membership. A load
can require a refresh even if both counts stay the same.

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
separate. Qualification establishes that the task can be evaluated.
It provides no authoring or comprehension results.
