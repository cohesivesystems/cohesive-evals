# Stage 24 · Fleet pool dashboard

[Requirement](requirement.md) · [Protocol](protocol.md) · [Reference extension](Fleet.cs.txt) · [Independent checks](Checks.cs.txt)

A dispatcher wants to know how many distinct units are working in
each pool. If loads A and B both use truck 7 in Blue, dispatch needs
two assignments and one unit. Moving A to Red must leave truck 7
counted in Blue until B also leaves. Resolved type names have their
own independent counts.

The dashboard receives committed Load Search documents. It keeps an
in-memory contribution per load and reference counts per pool in the
shared example. Both applications expose the same data at this boundary.
The test covers maintaining a downstream summary. It excludes the cost
of computing, publishing and delivering a replacement document.

## Local qualification

Both [references](references.json) passed 95 checks and reopened. Each
allocated 331,776 bytes for the measured 256 replacements and snapshots
after seeding 40,000 assignments. The reference implementation is
identical on both stacks. These figures calibrate the 16 MiB ceiling.

All eight unchanged starters passed 90 inherited checks and failed on
the absent FleetPools API. The [four mutations](faults.json) respectively
miscounted distinct units, folded case-sensitive IDs, removed shared
members too soon and copied all load contributions on every snapshot.
The last mutation produced correct totals and failed the allocation check.

The first development run printed measurements before the JSON verdict,
so the grader could not read it. Qualification uses the corrected single
JSON result. Timings are diagnostic only.

## Reproduction

Add this directory and its pools ancestor to the original stage 23 module
paths. Use the [automatic getter study](../README.md) feed and run directory
as the locked dependencies and previous run. Pass the same six arguments
to fleet.py and fleet_study.py in order (matched, locked, matrix, binary,
previous, output). Use a fresh output directory. Run fleet.py with
references, controls and faults in sequence. Run fleet_study.py with
prepare and compare packets/manifest.json to [the seal](manifest.json)
before validate. Run check_fleet.py for offline checks.
