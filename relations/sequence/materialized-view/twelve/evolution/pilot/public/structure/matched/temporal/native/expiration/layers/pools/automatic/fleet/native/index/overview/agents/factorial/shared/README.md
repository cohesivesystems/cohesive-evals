# Stage 25 · Shared equipment alerts

[Requirement](requirement.md) · [Protocol](protocol.md) · [Matched packets](manifest.json) · [Checks](Checks.cs.txt) · [Reference extension](Contention.cs.txt) · [Reference measurements](references.json) · [Defect controls](faults.json)

If load A carries truck 7 twice in Blue, dispatch sees two assignments,
one contributing load and zero shared units. Add truck 7 to B and C in
Blue and the report shows three loads and one shared unit. Removing C
leaves that unit shared. Removing B clears the alert.

This change asks whether the stage 24 solution is easy to extend when
the new counts depend on distinct owners. The Cohesive authors inherit
the automatic [index](../../../../index.md) without a project comment.
All comparisons use the same eight pairs and verification modes as
[stage 24](../README.md).

## Matched results

**Cohesive required more lines of change in every pair, yet the final
dashboard remained smaller in every pair.** The new changes were also
more localized in all eight Cohesive applications. All 16 drafts and
16 finals passed all 101 checks and reopened. There were no observed
escaped defects or blocked checks.

[Submissions and scores](results/results.json) · [Paired effort](summary.json) · [Allocations](measurements.json) · [Delivery](delivery.json) · [First requests](initial_usage.json)

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Stage 24 lines inherited | 717 | 180 |
| Stage 25 additions / deletions | 262 / 45 | 590 / 9 |
| Stage 25 lines changed | 307 | 599 |
| Changed regions | 86 | 31 |
| Methods edited / added / dropped | 9 / 23 / 14 | 8 / 8 / 0 |
| Net lines across both stages | 934 | 761 |
| Median KiB for 256 updates and both reads | 654 | 612 |
| Writing tokens | 107,234 | 115,616 |
| Verification tokens | 31,397 | 27,109 |
| Total charged tokens | 138,631 | 142,725 |
| Median charged per session | 17,299 | 18,468.5 |

Lines changed sum additions and deletions against each exact starter.
Cumulative lines are net additions since stage 23, cross-checked by
direct diff. Regions are contiguous diff hunks ignoring whitespace and
blank lines. A method signature change can appear as a drop and addition.
The counts describe scope. They cannot establish human comprehension.

### Why the gap narrowed

All eight Cohesive authors kept IncrementalGroups for the existing counts
and reused its snapshot traversal. All eight also wrote separate state
for each load's distinct pool and unit memberships and the number of
loads per unit. The original measures count rows or distinct values.
Neither tells the application when a unit gains a second distinct owner
or loses its next-to-last owner.

The conventional implementations could extend their existing pool totals
and replacement loops. In [pair 2 / 1](results/Conventional-2-1-final.cs)
the author used sets to count each pool and unit once per load. The
[matched Cohesive author](results/Automatic-2-1-final.cs) maintained a
second index alongside the SDK. Source review found no full-fleet scans
in the new update or read paths.

The reduction in application size fell from 75% at stage 24 to 19% over
both stages. For a follow-up, test distinct owner counts per group and
counts of values meeting a minimum distinct-owner threshold inside
IncrementalGroups. Retain these exact starters and the independent oracle.

### Effort and cache reuse

Each stack used fewer charged tokens in four pairs. Cohesive used 4,094
more overall. Its opening requests cost 4,950 more and subsequent requests
cost 856 less. Reuse is total cached input divided by total input for the
interval. Charged usage is uncached input plus output, without adjustment.

| Interval | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 137,128 | 112,128 | 81.77% | 25,000 | 617 | 25,617 |
| First | Cohesive | 137,496 | 107,520 | 78.20% | 29,976 | 591 | 30,567 |
| Later | Conventional | 1,875,472 | 1,778,533 | 94.83% | 96,939 | 16,075 | 113,014 |
| Later | Cohesive | 1,991,967 | 1,898,141 | 95.29% | 93,826 | 18,332 | 112,158 |

Eight pairs share four stage 23 roots. Provider cache behavior varies
across concurrent sessions. This comparison cannot isolate the cost of
AGENTS.md or establish a general token advantage. All eight executable
reviews recorded a successful scratch run. One Cohesive review adjusted
its scratch data after a failed assertion and reran successfully. No
production source changed between draft and final. There were no retries
of author sessions. All eight Cohesive threads loaded only the staged
AGENTS.md and the conventional threads reported no instruction sources.

### Individual pairs

Each cell shows charged tokens / lines changed / cumulative lines / changed regions.

| Parent / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 21,407 / 31 / 108 / 8 | 22,259 / 72 / 91 / 4 |
| 3 / 1 | build | 19,998 / 39 / 121 / 13 | 23,252 / 77 / 101 / 5 |
| 1 / 1 | exercise | 16,864 / 47 / 130 / 9 | 22,304 / 80 / 100 / 3 |
| 4 / 1 | build | 17,734 / 45 / 121 / 11 | 11,754 / 69 / 88 / 4 |
| 2 / 2 | build | 20,440 / 42 / 125 / 11 | 12,511 / 73 / 97 / 3 |
| 1 / 2 | build | 10,803 / 34 / 105 / 13 | 22,831 / 81 / 99 / 3 |
| 4 / 2 | exercise | 16,073 / 31 / 111 / 8 | 13,136 / 70 / 89 / 5 |
| 3 / 2 | exercise | 15,312 / 38 / 113 / 13 | 14,678 / 77 / 96 / 4 |

## Qualification

Both reference integrations passed 101 checks and reopened successfully.
Each unchanged application passed the 95 inherited checks and failed
at EV-25-1. The shared supplemental counter is a correctness control.
Its allocation measurements do not compare author solutions.

| Check | Behavior |
|---|---|
| EV-25-1 | Public method and empty fleet |
| EV-25-2 | Repeated assignments from one owner, buffer reuse and original counts |
| EV-25-3 | Ordinal keys, repeated delivery and threshold crossing up to three owners |
| EV-25-4 | Removal, movement between pools and retained snapshots |
| EV-25-5 | Corrections across 10,000 loads and independent instances |
| EV-25-6 | Both reads after each of 256 changes within 16 MiB |

The scorer recomputes expected reports from complete documents outside
the measured interval. The three seeded failures landed at EV-25-2,
EV-25-3 and EV-25-4. During calibration the first version of the last
defect also broke repeated delivery at EV-25-3. Restricting the faulty
decrement to include the three-to-two transition isolated EV-25-4.

## Reproduction

Use the [parent environment](../README.md) with this directory first
on the Python path, the stage 24 factorial run as previous and a fresh
output directory. Pass the same six paths to each controller action.
Run sharing.py with references, controls and faults in order. Compare
the generated faults file with the archived controls. Run sharing_study.py
with prepare, compare the manifest, then run validate and probe. Probe
only starts threads to check instruction sources.

For an authorized cohort use live, grade and export. Copy the exported
results into this directory in an analysis checkout. Run sharing_results.py
with the run directory and check_sharing.py to verify the archive.
