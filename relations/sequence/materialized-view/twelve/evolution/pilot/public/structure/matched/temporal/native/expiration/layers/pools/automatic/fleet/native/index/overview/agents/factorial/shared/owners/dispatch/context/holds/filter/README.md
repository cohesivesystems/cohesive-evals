# Stage 27 · Filter rows before grouping

The [original equipment hold study](../README.md) found that each
Cohesive author built a temporary collection to keep held assignments
out of Dispatch. One held assignment could otherwise create an empty
group or contribute to a count of equipment shared by two loads.

The [SDK change](https://github.com/cohesivesystems/cohesive/commit/41f22095962fcee305a886b14e447644bed85185)
lets Dispatch select eligible rows before grouping or measuring them.
The load still supplies its carrier and the two-stop rule still applies
to the entire load. All other reports receive the original assignments.

```csharp
readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>
    .WithContext<string?> dispatchGroups = new(
        (carrier, assignment) => (carrier, assignment.Pool),
        where: a => a.HoldReason is null);
```

[Requirement](../requirement.md) · [Repeat protocol](protocol.md) · [SDK guide](guide.md) · [Capability index](index.md) · [Packet manifest](manifest.json)

## Local qualification

Both [updated references](references.json) passed 115 checks and reopened
with sources hidden. All 16 unchanged starters passed the inherited
108 checks and stopped at EV-27-1. The [four seeded defects](faults.json)
failed at their original checks. The [reference transformation](filter_controls.py)
changes only the Cohesive grouping declaration and the list passed to it.

The original reference was also [run on the new SDK](array-references.json)
to isolate the effect of changing the application. The measured interval
covers 256 in-memory dashboard updates without holds. Database work and
retroactive corrections are outside this interval.

| Cohesive reference | First report (bytes) | Two reports (bytes) | Three reports (bytes) |
|---|---:|---:|---:|
| Previous SDK, array | 540,672 | 641,024 | 1,280,600 |
| Updated SDK, array | 542,720 | 643,072 | 1,284,288 |
| Updated SDK, predicate | 542,720 | 643,072 | 1,262,968 |

On the same SDK, the predicate saved 21,320 bytes. The new SDK added
3,688 bytes with identical array-based code, leaving a net saving of
17,632 bytes (1.38%) against the original. The contribution now records
the number of accepted rows. Capacity after the first match can still
include space for later rejected rows. No second pass is required.

## Reproduction

Use the [stage 27 environment](../README.md) and put this directory first
on the Python path. Use the original stage 27 run as previous. Copy the
original feed and replace the Cohesive Relations assembly and XML from
the [pinned SDK](sdk.txt) Release build. Pass the same six directory and
binary arguments as before. Run filter_controls.py with references,
controls and faults. For the array comparison run the original holds27.py
with references and a separate output directory on the same new feed.
Compare sources, scorer, outcomes and allocations. Timing can vary.

Run filter_study.py with prepare, compare the manifest, then validate
and probe. A separately authorized cohort uses live, grade and export.
Copy the exported results to an analysis checkout and run filter_results.py
with the run directory, then check_filter.py. Raw logs and packets stay local.
