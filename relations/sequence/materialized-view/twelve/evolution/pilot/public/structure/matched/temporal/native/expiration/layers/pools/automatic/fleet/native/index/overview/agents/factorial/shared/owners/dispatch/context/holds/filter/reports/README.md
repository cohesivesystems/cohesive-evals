# Stage 28 · Sharing severity

Operations can now switch between watch (two loads), escalation (three)
and critical (four). A unit counts once at every level it reaches. For
example, suppose four loads in the same carrier and pool have an unnamed
assignment for the same unit. One assignment is held and another load
has only a single visible stop. Contention reaches critical. Dispatch
reaches watch only. A named-only Dispatch group remains visible with
zero shared unnamed units.

[Requirement](requirement.md) · [Protocol](protocol.md) · [Reference code](severity_reference.py) · [Independent checks](Checks.cs.txt) · [Packet manifest](manifest.json)

## Qualification

Both [references](references.json) passed the 115 inherited and six new
checks and reopened with the source tables hidden. The conventional
reference adjusts a counter only when membership crosses that level.
The Cohesive reference declares one owner-threshold measure per level
and report, retaining the group filter and the unnamed-only selector.
Both keep the parameterless calls at level two.

The separate seven-read interval uses 10,000 loads, including held
assignments, with 32 warmup and 256 measured replacements. It measures
calling-thread allocation for Replace, Snapshot and both reports at all
three levels. The conventional reference allocated 1,389,696 bytes and
Cohesive allocated 2,431,160 bytes. The 16 MiB ceiling guards against
large allocations. It cannot detect every per-read scan.

| Check | Required behavior |
|---|---|
| EV-28-1 | Both overloads and invalid levels on empty state |
| EV-28-2 | Distinct owners, duplicates, increasing severity, replay and reused buffers |
| EV-28-3 | Held, named and single-stop assignments affect the two reports differently |
| EV-28-4 | Moves, demotions, removals, null and empty keys, retained results |
| EV-28-5 | Seven reads after each update, final full recomputation and isolation |
| EV-28-6 | Seven-read allocation ceiling |

All 16 unchanged stage 27 applications passed the inherited checks and
failed EV-28-1 on the missing overloads. The [four planted faults](faults.json)
exercised acceptance of level five, always reading the watch count,
counting named units at higher levels, and missing the downward transition
from three owners. The latter two were detected on the third distinct
load, including a replay of its contribution.

## Reproduction

Use the [stage 27 filter environment](../README.md) with this directory
first on the Python path and the stage 27 filter run as previous. Use
the same six arguments in order after the action (matched directory,
locked feed, public-plan matrix, pinned binary, previous run, fresh
output). Pair the public-plan driver with its original qualification
matrix. The archived base application stage field remains 14.

Run severity28.py with references, controls and faults, then compare
the resulting source hashes, scorer, grades and planted failures.
Run severity_study.py with prepare, compare the manifest, then validate
and probe. For an authorized cohort use live, grade and export. Copy
the export into an analysis checkout, run severity_results.py with the
run directory and verify with check_severity.py. Raw logs and private
author packets remain local.
