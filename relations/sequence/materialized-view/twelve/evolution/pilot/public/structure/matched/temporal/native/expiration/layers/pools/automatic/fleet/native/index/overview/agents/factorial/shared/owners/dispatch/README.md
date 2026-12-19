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

## Matched results

**Cohesive authors changed 58% fewer lines and touched 47% fewer regions.**
Both differences held in all eight pairs. Cohesive used fewer charged
tokens in six pairs and 19% fewer in aggregate. All 16 drafts and 16
finals passed all 108 checks and an independent reopen. Neither group
had any observed escaped defects or blocked checks.

[Scores and submissions](results/results.json) · [Paired metrics](summary.json) · [Allocation measurements](measurements.json) · [Instruction receipts](delivery.json) · [Opening requests](initial_usage.json)

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Passing drafts / passing finals | 8 / 8 | 8 / 8 |
| Inherited dashboard lines | 959 | 239 |
| Stage 26 additions / deletions | 678 / 66 | 303 / 8 |
| Stage 26 lines changed | 744 | 311 |
| Changed regions | 79 | 42 |
| Methods edited / added / dropped | 8 / 31 / 8 | 16 / 15 / 0 |
| Net application lines across stages 24–26 | 1,571 | 534 |
| Median KiB for 256 updates with all three reports | 1,410 | 1,277.4 |
| Writing tokens | 148,529 | 120,309 |
| Verification tokens | 36,317 | 29,594 |
| Charged tokens | 184,846 | 149,903 |
| Median charged per session | 24,571 | 20,652 |

Changed lines sum additions and deletions against the stage 25 final.
Regions are diff hunks ignoring whitespace and blank lines. Cumulative
lines measure net growth relative to each stage 23 parent, excluding SDK
internals. The archive checks these totals by direct diff. Signature
changes can appear as a method removal and addition.

All eight Cohesive authors used a second accumulator and passed it no
rows when the load was ineligible. They declared CountOwners, CountWhere
and CountDistinctByOwnerThreshold. The threshold selector returned null
for named assignments so those rows could contribute to the load count
without helping a unit reach two unnamed owners. Authors modified both
construction and replacement, explaining the larger number of edited
methods despite fewer changed regions.

Two pieces of application code recurred in all eight Cohesive solutions.
Each author built a temporary array pairing the carrier with each unit,
and each supplied a comparer to sort the two fields with nulls last.
Five used LINQ and three filled an array explicitly. Compare the
[tuple approach](results/Automatic-2-1-final.cs) and
[explicit loop](results/Automatic-2-2-final.cs). A useful SDK follow-up
would supply owner context to grouping selectors and compose ordered
keys with independent null placement.

Conventional authors generally extended the per-load contribution and
replacement loops, reusing assignments while retaining enough carrier
and eligibility information to retract the old contribution. See the
[matched conventional example](results/Conventional-2-1-final.cs).
Review of changed code found no full-fleet scans. Cohesive allocated
fewer bytes in seven pairs. This measures the warmed change and report
path, excluding initial construction and database publication.

All eight executable sessions completed a successful scratch run.
One Cohesive author revised a scratch test after an assertion failed.
No production source changed during verification. No sessions were
replaced. All Cohesive threads received only the staged AGENTS.md.
The conventional threads received no project instructions.

## Cache and effort

Cohesive opening requests cost 12,933 more charged tokens with lower
cache reuse. Later requests cost 47,876 fewer. Charged usage equals
uncached input plus output. Reuse divides cached input by total input
for that interval. No cache adjustment was applied.

| Interval | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 139,808 | 114,688 | 82.03% | 25,120 | 662 | 25,782 |
| First | Cohesive | 140,264 | 102,144 | 72.82% | 38,120 | 595 | 38,715 |
| Later | Conventional | 2,308,898 | 2,172,372 | 94.09% | 136,526 | 22,538 | 159,064 |
| Later | Cohesive | 1,984,754 | 1,891,654 | 95.31% | 93,100 | 18,088 | 111,188 |
| All | Conventional | 2,448,706 | 2,287,060 | 93.40% | 161,646 | 23,200 | 184,846 |
| All | Cohesive | 2,125,018 | 1,993,798 | 93.82% | 131,220 | 18,683 | 149,903 |

Build-only pairs accounted for 26,506 of the 34,943-token difference.
Two pairs (2 / 2 and 1 / 2) accounted for 24,917. The small sample,
shared provider cache and four repeated parent pairs limit inference.
These are agent maintenance results on one change. They do not establish
a general token advantage or measure human comprehension.

## Individual pairs

Each cell shows charged tokens / lines changed / net dashboard lines / changed regions.

| Parent / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 27,529 / 78 / 180 / 7 | 23,140 / 36 / 62 / 5 |
| 3 / 1 | build | 25,979 / 106 / 186 / 10 | 19,439 / 30 / 61 / 5 |
| 1 / 1 | exercise | 26,108 / 86 / 206 / 12 | 23,020 / 38 / 66 / 5 |
| 4 / 1 | build | 16,914 / 85 / 197 / 10 | 21,865 / 46 / 72 / 5 |
| 2 / 2 | build | 23,777 / 98 / 205 / 11 | 11,996 / 46 / 78 / 4 |
| 1 / 2 | build | 25,365 / 109 / 201 / 9 | 12,229 / 46 / 74 / 6 |
| 4 / 2 | exercise | 20,222 / 84 / 193 / 9 | 22,877 / 37 / 63 / 6 |
| 3 / 2 | exercise | 18,952 / 98 / 203 / 11 | 15,337 / 32 / 58 / 6 |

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

For an authorized cohort use live and grade, then run export_dispatch.py
with the same six paths. The sealed controller's export action passes
manifest metadata to a lookup expecting schedule fields only. The export
adapter verifies the schedule fields and parent digest separately without
altering the frozen controller or grades. Copy the exported
results into a fresh analysis checkout, then run dispatch_results.py with
the local run directory and check_dispatch.py to verify the archive.
