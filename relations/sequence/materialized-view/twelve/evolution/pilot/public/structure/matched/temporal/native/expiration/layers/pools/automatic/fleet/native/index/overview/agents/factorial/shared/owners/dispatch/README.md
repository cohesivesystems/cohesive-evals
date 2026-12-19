# Stage 26 · Dispatch data quality

[Requirement](requirement.md) · [Protocol](protocol.md) · [Manifest](manifest.json) · [Independent checks](Checks.cs.txt) · [References](references.json) · [Planted defects](faults.json)

A truck appears twice on a multi-stop load for carrier A in pool Blue.
Both assignments lack a type name. Dispatch sees one load, two unnamed
assignments and zero shared unnamed units. Add an unnamed assignment for
the same truck on a second eligible load in that group and the counts
become two, three and one. Giving that assignment a type name clears
the shared alert. The original contention report still counts the truck
as shared.

The [conventional reference](Conventional.cs.txt) saves contributions per
load, adjusts pool totals and tracks unnamed owners per unit. The
[Cohesive reference](Cohesive.cs.txt) creates a second accumulator for
eligible loads, attaches the carrier to each assignment and supplies an
ordered composite key. Its [measures](Measures.cs.txt) filter out named
units for the sharing threshold. Neither reference changes the SDK.

## Qualification

Both trial-one references passed 108 checks and reopened successfully.
The interval with all three reports allocated 1,660,488 bytes for
conventional C# and 1,299,880 for Cohesive. These are control measurements
on two implementations. All 16 unchanged starters passed the inherited
101 checks and stopped at the new method boundary.

| Check | Coverage | Planted defect |
|---|---|---|
| EV-26-1 | Public signature and empty fleet | Unchanged starter |
| EV-26-2 | Eligibility boundary and named-only groups | Single-stop load admitted |
| EV-26-3 | Repeated assignments, mixed names and two owners | Named unit counted toward sharing |
| EV-26-4 | Carrier moves, ordinal keys and buffer reuse | Null and empty carrier merged |
| EV-26-5 | Loss of eligibility, empty replacement and stable results | Zero-stop load admitted |
| EV-26-6 | Large corrections, previous summaries and instance isolation | |
| EV-26-7 | Allocation limit with all three reports | |

## Reproduction

Prepend this directory to the [stage 25 environment](../README.md).
Use the native owner cohort as previous, its locked feed and a fresh output
directory. Run dispatch26.py with references, controls and faults. Compare
the results with the archived controls. Run dispatch_study.py with prepare,
compare manifests and use validate and probe before dispatch.

For an authorized cohort use live, grade and export. Copy the exported
results into a fresh analysis checkout, then run dispatch_results.py with
the local run directory and check_dispatch.py to verify the archive.
