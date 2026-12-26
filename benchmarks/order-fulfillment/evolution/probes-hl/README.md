# Hold and review references for issue 8

These maintainer-only probes implement the [H and L rows](../test-matrix.md)
on **independent copies** of G0 and G3. Each pair starts from the same
application bytes. Neither feature builds on its sibling. No new SDK package
is required. The historical fixture retains its own package manifest.

## Run locally

From this directory, with Python 3.13, Git, .NET SDK 10.0.402, the locked
NuGet dependencies and Docker image `postgres:17.10-alpine3.24` available:

```sh
python3.13 -B -m unittest discover -s . -v
DOTNET_PROCESSOR_COUNT=2 python3.13 -B qualify.py --review-seeds-only --output /tmp/hl-setup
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
relative paths to file digests, as implemented by `campaign.inputs.fingerprint`.

In each staged application, run the inherited public suite on its starter.
After making the change, run the full suite on a fresh database. Generate
the seed before starting each host, following the staged contract and README.

| Application | Generate input | Exercise the listening host |
| --- | --- | --- |
| Original | `python3 tests/contract_tests.py --inherited --seed` | `python3 tests/contract_tests.py --inherited URL` |
| Changed | `python3 tests/contract_tests.py --seed` | `python3 tests/contract_tests.py URL` |

The public client uses the inventory defaults for its generation. It
checks review fields in the full L suite, including successful submit and
G3 cancel, and adjusts the public byte fixtures for the changed response.
The private scorer uses the original inherited suites and independent
assertions. Both compare 409 responses by required code and permit
descriptive metadata. Closed responses still require the declared shape.

This preview covers the historical application pin only. A migrated
application, feed or build environment needs its own registration.

Omit `--faults` for references only.
Use `--profile G3H --condition cohesive` to select one cell, or `--early-only`
to rerun the alternate hold strategy. To rescore a **trusted** saved reference
from a separate archive, point `--patches` at its directory. Use the same
`G3H-cohesive.patch` and `G3H-cohesive.json` naming scheme with SHA-256 before
and after values per file. Each replay applies the saved delta to an untouched
copy of its parent, checks local packages, restores in locked mode, rebuilds without
incremental compilation, and fingerprints inputs and executables.
The matrix materializes each requested age once under `parents/G0` or
`parents/G3`. Only the separate per-case application copies receive edits.

Only application C# files are admitted here. These are trusted local
reference builds. The grader selects a known mapping for review data from
the PostgreSQL catalog before starting a host. It supports the original
mapping and a second representation in each condition. An unknown or
ambiguous mapping is unsupported and earns no behavioral verdict.
Arbitrary participant submissions require separate sandboxing, package
isolation and support for their chosen persistence layouts. The copied
application contains the active contract and one public example module.
Keep the driver, reference patches, alternate implementations,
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
  The alternative controls move the flag to a different table and columns.
  Conventional C# also stores the flag as a constrained small integer.
* The L setup diagnostic uses seven fresh databases per application.
  Omitted and valid reviews must load. Null, duplicate, orphaned,
  missing-marker and unknown-field cases must be rejected. Record the
  exact validation error. A crash with no such diagnostic cannot establish
  a rejection. Setup has no behavioral credit.
* The physical observer checks rows after commands, including untouched
  sentinels. Missing and false review rows have the same public meaning.
  After a clean restart, check the persisted views and make new requests.
  The host-lifetime result cache is deliberately tested before restart.
  For L, block the stock write in PostgreSQL, witness the blocked writer,
  change the marker and retry both the original and a conflicting request.
  Confirm the original operation is still pending before releasing the lock.
  Then check completion, stored effects and retained replay. If the barrier
  cannot be established, record a setup failure. Completed L reports set
  `pendingReplay` even in focused runs. A failed lock release alone blocks
  qualification. If an assertion already failed, the score keeps that
  assertion and records the cleanup error in `diagnostics`.
* The original HTTP and generated invariant suites run on separate identities.
  For L, validate Boolean false before hiding it from the older assertions.
  Check both details and availability independently. Twelve ASCII orders
  cover 999,999, 1,000,000 and 1,000,001 bytes on each endpoint for both
  marker values. Six others cover 999, 1,000 and 1,001 rows. Read both
  endpoints on every order. Compare actual bytes and all expected row
  facts for accepted responses. Distribute padding over many rows to stay
  within PostgreSQL's index key limit.
* G3 also runs the inherited E1, E2 and E3 examples, traces and restart checks.
  Inherited assertions before and after restart count against H-07 or
  L-07 as defined in the [protocol](../../protocol.md). The score retains
  the earlier obligation where available, otherwise it names the suite.
  The probes do not claim crash recovery, live migrations or concurrent safety.

## Reading results

The complete matrix has eight references, eight positive alternatives and
76 planted application defects. Each defect gets a clean build and database,
and runs the focused probe. It qualifies only on the intended obligation **and**
assertion. Controls include lost direct and process decisions, precedence,
terminal reopening, leaked stock, duplicate reservations, lost replay,
lost pending duplicates, hidden or lost marker state, marker-dependent behavior, and mutations reused
from E1–E3. Setup faults, host errors, timeouts and unrelated failures give
no detection credit.

A passing mutant case means detection. Its application obligation still
reads `failed`. The driver stops that case at the first mismatch, retaining
individual observations and conservatively leaving incomplete obligations
unevaluated. `matrix.json` records all attempted cases. `report.json` requires
all selected cases to qualify. Each candidate retains its score, locked build
evidence, seed, logs and observations. These are fixture checks only.
The independent source review retained the eight serial references.
Hold couples submission decisions to fulfillment and compensation.
Review changes setup, persistence and projection boundaries. Original
active implementation time is unavailable, so the conditions cannot
support an effort-matched claim. Campaign admission, calibration and model
sessions remain separate.
