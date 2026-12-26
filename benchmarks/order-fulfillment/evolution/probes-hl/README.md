# Hold and review references for issue 8

These maintainer-only probes implement the [H and L rows](../test-matrix.md)
on **independent copies** of G0 and G3. Each pair starts from the same
application bytes. Neither feature builds on its sibling. No new SDK package
is required. The historical fixture retains its own package manifest.

## Run locally

From this directory, with Python 3.13, Git, .NET SDK 10.0.402, the locked
NuGet dependencies and Docker image `postgres:17.10-alpine3.24` available:

```sh
python3.13 -B -m unittest -v test_hl_fixture
DOTNET_PROCESSOR_COUNT=2 python3.13 -B qualify.py --faults --output /tmp/hl-qualification
```

Choose a new private output directory. To inspect exactly what is staged
before applying a solution, run
`python3.13 -B qualify.py --preview-inputs --output /tmp/hl-preview`.
This creates a separate `prompt.md` and `work/` for each cell. Only the
single assigned packet belongs in a participant workspace. Keep the
parent directory, including `inputs.json`, private. The latter records
all input hashes and the pre-change build fingerprint. Preview uses no
database or author. It checks the reviewed repository test helpers,
materializes them as ordinary files and rejects unexpected files, links,
and local Cohesive packages outside the lockfile. The eight approved
inventories in [public-v1.json](public-v1.json) cover the exact prompt,
source, contracts, commands, examples and dependency bytes. A change
blocks preview until the revised inputs have been independently reviewed.
For each packet the digest is SHA-256 of the canonical JSON map of
relative paths to file digests, as implemented by `campaign.chain.fingerprint`.

The G3 overlay updates older public inventory expectations for the
quantity limit and quarantine fields. An unchanged G3 starter must pass
these checks. The review task still requires keeping the visible tests
current when its read shape changes. The independent scorer uses the
original inherited suites and its own assertions for the new fields.
This preview covers the historical application pin only. A migrated
application, feed or build environment needs its own registration.

Omit `--faults` for references only.
Use `--profile G3H --condition cohesive` to select one cell, or `--early-only`
to rerun the alternate hold strategy. To rescore a **trusted** saved reference
from a separate archive, point `--patches` at its directory. Use the same
`G3H-cohesive.patch` and `G3H-cohesive.json` naming scheme with SHA-256 before
and after values per file. Each replay applies the saved delta to an untouched
parent, checks local packages, restores in locked mode, rebuilds without
incremental compilation, and fingerprints inputs and executables.

Only application C# files are admitted here. These are trusted local
reference builds, with the two fixture-specific physical schema mappings.
Arbitrary participant submissions require separate sandboxing, package
isolation and support for their chosen persistence layouts. The copied
application contains the active contract and one public example module.
Run the inherited examples via this driver for current inventory and marker
shapes. Keep the driver, reference patches, alternate implementations,
mutations, output trees and history out of participant workspaces.

## What the checks measure

* H adds an explicit OnHold state. Conventional checks the status in a
  conditional update. Cohesive uses two entity transitions and the native
  endpoint binding. Both extend the existing submit decision used by the
  direct path and fulfillment. The normal process releases reserved stock
  on refusal. The additional positive controls reject before debiting when
  all higher-priority checks allow it. They apply only to settled sequential
  requests.
* L persists a separate order-keyed review resource, with an Npgsql upsert or
  a mapped Cohesive repository. Only the response projections use the marker
  on lifecycle operations. Each marked world has a matching unmarked world.
  The oracle predicts both independently, including accepted and refused
  requests, current inventory restrictions, replay and identity conflicts.
* The physical observer checks rows after commands, including untouched
  sentinels. Missing and false review rows have the same public meaning.
  After a clean restart, check the persisted views and make new requests.
  The host-lifetime result cache is deliberately tested before restart.
* The original HTTP and generated invariant suites run on separate identities.
  For L, validate Boolean false before hiding it from the older assertions.
  Replace the two obsolete details byte cases with six ASCII fixtures at
  999,999, 1,000,000 and 1,000,001 bytes for both marker values. Check the
  actual serialized HTTP bytes for accepted responses. Spread padding over
  many rows so a single indexed SKU does not exceed the database key limit.
  Availability retains its original independent limits.
* G3 also runs the inherited E1, E2 and E3 examples, traces and restart checks.
  H-07 and L-07 include retention, with L-07 defined in the [protocol](../../protocol.md).
  The probes do not claim crash recovery, live migrations or concurrent safety.

## Reading results

The complete matrix has eight references, four positive alternatives and
72 planted application defects. Each defect gets a clean build and database,
and runs the focused probe. It qualifies only on the intended obligation **and**
assertion. Controls include lost direct and process decisions, precedence,
terminal reopening, leaked stock, duplicate reservations, lost replay,
hidden or lost marker state, marker-dependent behavior, and mutations reused
from E1–E3. Setup faults, host errors, timeouts and unrelated failures give
no detection credit.

A passing mutant case means detection. Its application obligation still
reads `failed`. The driver stops that case at the first mismatch, retaining
individual observations and conservatively leaving incomplete obligations
unevaluated. `matrix.json` records all attempted cases. `report.json` requires
all selected cases to qualify. Each candidate retains its score, locked build
evidence, seed, logs and observations. These are fixture checks only.
Independent idiomaticity and effort review, campaign admission, calibration
and model sessions remain separate.
