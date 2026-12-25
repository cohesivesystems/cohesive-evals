# Durable reference qualification

Read the candidate [protocol supplement](protocol.md). This directory is
maintainer-only and must not enter participant workspaces.

The [paired Lean/Rust and conventional .NET replay](lean-rust-paired) applies the
matched recovery, committed-effect and contention grades to fixed implementations.

The [token efficiency comparison](concurrency-07) tests compact documentation and shell output limits across 24 fresh turns.

The [trusted caller preview](concurrency-06) compares a tested restart example and the updated ASP.NET adapter with discovery alone.

The [Cohesive experiment](concurrency-05) crosses SDK discovery and recovery
test scaffolding in 24 fresh turns across Claude and GPT.

The [six-condition comparison](concurrency-04) covers 36 sessions across two models.
It includes concurrent inventory admissions, recovery, native effects, submitted
tests and charged tokens for Temporal .NET and the five earlier conditions.

See the [30-session native durability comparison](matched-02) for recovery,
activity history and submitted tests across five stacks and two models.

The [standalone Lean/Rust qualification](lean-rust/README.md) runs the same
recovery oracle against the PostgreSQL workflow journal. It is separate from
the paired Durable Task comparison below.

The [PostgreSQL and Cosmos DB qualification](lean-mixed/README.md) covers
three Lean/Rust placements. Its separate host interruption demonstrates
why durable inventory receipts alone cannot recover acknowledged workflows.
The [fixed-scope recovery qualification](lean-mixed/README.md#durable-fixed-scope-recovery)
adds a durable command journal and compares the two placements under host loss.

```sh
python3 durability/build.py
python3 durability/verify.py
python3 durability/qualify.py
python3 durability/regression.py
python3 durability/check_diagnostics.py
python3 durability/test_verifier_errors.py
python3 durability/test_build_evidence.py
```

The builder materializes separate reference applications under ignored
`artifacts/durable-reference/`. It copies G0, adds the reviewed overlays and
Durable Task package references, and builds both with committed NuGet lockfiles.
Program, backend, registration and project overlays are committed source; the
builder copies them without source rewriting. Project files use `.csproj.overlay`
until materialization to prevent editor restores outside their fixture context. It never changes G0 fixtures.
The conventional overlay supplies an orchestrator with activities over the
existing store, with seven typed activities and typed call wrappers; the Cohesive overlay prepares the unchanged authored process
for its native Durable Task interpreter and calls `AdmitCohesiveProcessAsync`
for canonical start admission. Conventional schedules its typed orchestrator
directly with the SDK. Each condition owns its HTTP admission/dispatch code;
there is no shared execution interface or application execution-state wrapper.
Both retain a PostgreSQL HTTP admission record for the 1,000-identity capacity
limit, replay, and recovery before scheduler handoff. This product-level
plumbing counts as application integration in each condition.

Verification starts disposable PostgreSQL and pinned Durable Task emulator
containers, uses fresh databases for scenarios, kills/restarts API/worker
processes at named barriers, and checks recovery plus business invariants.
Only owned processes and containers are removed. Evidence stays under
`artifacts/durability/`; a successful report is written only when all scenarios
pass. The scheduler remains alive during these worker-failure tests.

Additional Cohesive adapter packages are built from the same baseline source
revision and checked against the local SHA-256 manifest. To rebuild their full
dependency closure without modifying baseline packages:

```sh
python3.13 packaging/build-packages.py /absolute/path/to/cohesive \
  --extra-root src/adapters/Cohesive.Adapters.DurableTask/Cohesive.Adapters.DurableTask.csproj \
  --output /tmp/order-durable-packages/packages
```

Only the three additional package IDs belong in `durability/packages`; existing
baseline dependency IDs stay pinned to the baseline artifacts. Review package
hash changes explicitly. No scored agent runs or production durability claims
follow from these reference tests.

Each build records source, project/configuration, lockfile, local package and
output-file hashes in a build manifest. Recovery, qualification and regression
check these before and after execution, rejecting stale source or binaries. Run
`python3 durability/test_build_evidence.py` to check these guards.

The recovery qualifier requires matching known-good source and build evidence,
then builds twelve mutants (six per condition): admission loss on restart,
resume only after POST, terminal failure left pending, missing reservation,
abandoned compensation and duplicate reservation. Only the named
behavioral assertion counts; failed builds or barrier/startup failures do not.
The regression command runs all 52 baseline checks and 180 invariant commands
per condition against the durable references. Public observations are still
compared across conditions; execution implementation bytes may differ.

Verified 2026-11-11: 20 known-good recovery scenarios, twelve detected durable
application mutants, and 52 contract checks plus 180 invariant commands per
condition. Compact evidence summaries are committed alongside this document;
full local logs and traces remain under ignored artifacts. Both reference builds
restore with locked dependencies and compile with zero warnings/errors.
Independent review and calibration/execution-manifest admission remain pending.

Focused diagnostic checks cover missing public results, exact repository lookup,
missing/ambiguous binding codes, unsupported realization, renamed barrier targets,
and early infrastructure assertions. Both execution paths reuse the Cohesive
completion mapper and repository resolver. `Canceled` is compatibility-only and
not emitted by SDK 1.25.0; it is defensively mapped to terminal failure alongside
Failed/Terminated, not claimed as an exercised cancellation workflow.

The [TypeScript recovery probes](typescript) cover the starting hosts and isolated workflow engines separately.

For the five fresh native scheduler submissions under a common authoring budget, see the [matched development rehearsal](matched-01). The earlier [successive-crash investigation](typescript/successive) preserves the original Alchemy test failure and isolates the test-only changes.

The [native execution audit](native-history-01) compares scheduler histories for fulfillment and compensation across ten frozen Claude and GPT submissions.
