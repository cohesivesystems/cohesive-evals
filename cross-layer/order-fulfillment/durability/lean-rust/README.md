# Standalone Lean/Rust durability qualification

This is a maintainer check for [#302](https://github.com/cohesivesystems/cohesive-evals/issues/302).
The [Lean application](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/lean/Examples/DurableFulfillment.lean)
requires durable acceptance. Its deployment selects the PostgreSQL journal and a
1,000-identity ledger. The generic Rust HTTP host runs one dispatcher per database.
The [requalification](https://github.com/cohesivesystems/cohesive-evals/issues/333)
uses the same SDK commit for G0, shipping, partial release and fresh HTTP.
Orders follow the local scope. Stock routes by SKU and reservations by
the ordered components `line`, scope and reservation ID. These are logical
routes on one PostgreSQL coordinator. This run does not exercise Cosmos DB.

The [report](report.json) covers host loss with PostgreSQL available. One
application process owns the HTTP interface and the worker. Its replacement
opens the same database. This setup makes no claim about a database outage,
multiple active dispatchers, arbitrary external effects, or Restate. The
[paired .NET pilot](../pilot/README.md) retains its Durable Task scheduler,
prompt, participant layout and scoring rules. This additional reference has
no agent runs, cost or performance scores.

## Reproduce from the evals repository root

Use Python 3.13, Git, Docker with the image below available, Rust and Cargo,
the pinned Lean toolchain via Lake, and Z3 on PATH. The Cohesive repository
must contain commit `9e391323bb6d3462145fe2eff553fdd58f137d74` from
[cohesive#1011](https://github.com/cohesivesystems/cohesive/pull/1011).
Use fresh output directories and leave Python assertions enabled.

```sh
export PYTHONPATH="$PWD"
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
docker pull postgres:17.10-alpine3.24
case_dir=cross-layer/order-fulfillment
probe=$case_dir/durability/lean-rust
python3.13 -B "$probe/test_qualification.py"
python3.13 -B "$case_dir/durability/test_verifier_errors.py"
python3.13 -B "$case_dir/durability/test_build_evidence.py"
python3.13 -B "$probe/prepare.py" /path/to/cohesive "$case_dir/artifacts/lean-build"
python3.13 -B "$probe/qualify.py" "$case_dir/artifacts/lean-build" "$case_dir/artifacts/lean-run"
```

[Preparation](prepare.py) exports only committed Lean and Rust sources and
builds in a temporary directory. It saves the unmodified host and a single
verified deployment before applying the [barriers](barriers.patch), then
builds a third executable with [application defects](mutations.patch).
Each variant uses the same locked dependencies. The report includes hashes
of the archived source, build log, lockfile, overlays, deployment, executables
and grader inputs. Build and grader identities are checked at both ends of the
campaign. Paths, logs, platform and compiler versions can affect hashes across
builds. Keep the full local output for inspection. Only the successful
`lean-run/report.json` is copied here.

## Refresh the complete reference

Run this qualification and the [shipping checkpoint](../../full-stack/checkpoint/lean-rust/README.md)
first. After both pass, retain this report, the checkpoint build manifest,
baseline row, shipping and recovery reports, and inventory results. The
[upgrade](../../full-stack/partial-release/lean-rust/README.md) checks those
inputs before evaluating the next application. Reuse its release build
for the [fresh HTTP run](../../full-stack/partial-release/lean-http/README.md).
The [evidence tests](../../full-stack/partial-release/lean-http/test_evidence.py)
compare the four reports with each other and the public trace digests from
the previous SDK. These checks require the retained reports from one run
of the full sequence.

## Reading the evidence

[The runner](qualify.py) creates a fresh database per case on a loopback-only
PostgreSQL server. Setup always uses the unmodified host. The [shared recovery
oracle](../verify.py) owns the ten schedules and public expectations in the
[protocol](../protocol.md). Host control and read-only physical observation
are the implementation-specific pieces.

- The parent waits for a marker, observes committed data, sends SIGKILL and
  starts the unmodified host. Before acknowledgment, a dropped connection
  permits resubmission. A committed operation must keep its original identity.
  After acknowledgment the first recovery check polls the original URL with
  no intervening POST. Completion must survive another restart.
- Effect barriers park immediately after commit and before the observation
  is journaled. The recorded prefix must survive. Receipts include rejected
  decisions. For example, the compensation case records reserve, a rejected
  submit and one release. The reservation table must be empty and stock must
  be restored to five. The last barrier parks after the workflow walk and
  before publishing its outcome.
- A one-time definitive failure enters the real task error path before reserve.
  It must retain HTTP 500 `ExecutionFailed`, leave the order in Draft and
  produce no effect receipt. A second order must still complete.
- The unmodified production source handles G0 and capacity. All 52 observations
  must match both committed pilot baselines. Three seeds exercise 180 commands
  with independent physical checks. The ledger must accept 1,000 distinct
  operation IDs and preserve replay, conflict and bodyless overflow on restart.
- Six negative controls run only after the positive cases pass. Each selects
  one defect in its own database. They cover lost admission on lookup after
  restart, dispatch blocked until a POST, terminal failure reported as pending,
  missing and duplicate reservations, and skipped compensation. Only the
  matching assertion in a live host qualifies a defect. The two pending cases
  run concurrently for the full 120 seconds. A build failure, dead host,
  missing barrier or unavailable database fails the run.

The first development pass at `f1143502` passed the public assertions but
differed on three error bodies in the saved observations. The pinned HTTP
example now returns `InvalidRequest` for empty request and order identifiers
and a null SKU. The comparison still checks the complete saved observations.
