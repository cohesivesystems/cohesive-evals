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
