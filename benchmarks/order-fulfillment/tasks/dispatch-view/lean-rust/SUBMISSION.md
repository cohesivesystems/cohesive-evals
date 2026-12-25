# Published shippable quantity with Lean and Rust

[Declaration](Dispatch.lean) · [Shared schedule](../verify_view.py) · [Transactional evidence](report.json) · [Bounded evidence](bounded.json) · [SDK #1126](https://github.com/cohesivesystems/cohesive/pull/1126)

This maintainer qualification forks from the partial-release checkpoint.
The archived legacy order has two units remaining and one released. The
evaluator adds the same independent four-unit control as the other arms.
The original host returns 404 for the new route. No cancellation migration
runs. Installation preserves the entity, receipt and invocation rows.

## Query, API and storage

The point query selects the order ID and a conditional quantity. Packed
orders under hold expose the released allowance. Other packed orders
expose the remainder. All other states yield zero. A missing order has no
row. The condition appears only in Lean.

- `published` selects `orderId` as the result key and takes the maintenance
  policy from the Lean entry point.
- `dispatchApi` exposes that result at `GET /orders/{id}/shippable`.
  The application appends the API to the inherited shipping service.
- `dispatchStore` uses `store published (.postgres Benchmark.database)`
  to place the result in `order_shippable` with key column `order_id`.
  Both configurations keep the result on the source database. The generic adapter
  uses one checked projection for installation, maintenance and repair.

The API and infrastructure both reference `published`. A stored read
gets its result from the maintained table. The control-row deletion tests
that behavior. The build compares both exported models and rejects any
difference outside the maintenance policy.

| Entry point | Maintenance | Result |
| --- | --- | --- |
| [Transactional](Transactional.lean) | `.transactional` | Passed |
| [Bounded](Bounded.lean) | `.asynchronous (.bounded 3000)` | Passed |

In the first configuration the source transaction publishes the result.
In the second it records pending keys. A serving host refreshes them in
batches and settles work in the same transaction as publication. GETs check
the age of the oldest pending change for the requested key. After 3,000 ms
they return HTTP 503 with `materializationStale` until catch-up.

The grader separately requires each change to become visible within three
seconds. A 503 alone cannot satisfy that requirement. The SDK live tests
exercise the refusal path when maintenance fails.

This SDK uses deployment profile `postgres-serial/13`. Both deployments
are rebuilt from source. The restored database contains the original
partial-release service without a published view. This exercise does
not migrate a database that already contains an older view definition.

## Reproduce

Use Python 3.13, the SDK's Lean toolchain, Rust, Z3 and a local Docker engine
with `postgres:17.10-alpine3.24`. Set `COHESIVE_REPO` to a checkout containing
the exact SDK commit in [build_dispatch.py](build_dispatch.py). From the
cohesive-evals repository root run

```sh
export PYTHONPATH="$PWD"
pilot=benchmarks/order-fulfillment/tasks/dispatch-view/lean-rust
out=$(mktemp -d)
python3.13 -B "$pilot/build_dispatch.py" "$COHESIVE_REPO" "$out/sdk"
python3.13 -B "$pilot/run.py" "$out/sdk" "$out/control" --mode Transactional
python3.13 -B "$pilot/run.py" "$out/sdk" "$out/async" --mode Bounded
python3.13 -B "$pilot/test_dispatch.py"
```

The runs write `report.json` under `$out/control` and `$out/async`. Executable hashes can
vary by build. The offline tests check the retained evidence.

## Installation and recovery

The application contribution is the [Lean projection and binding](Dispatch.lean).
The evaluator compiles the inherited shipping service against the original
order schema. The generic Rust host's operator command is
`COHESIVE_SETUP=1 cohesive-runtime resync Bounded.cohesive` (or
`Transactional.cohesive` for the control) with the
same primary resource configured as the host. Use it once with the old host
stopped to install and backfill the publication. Repeat it for operator
repair. The runtime checks the source pin before migration.
Source writers must fire ordinary triggers. Repair blocks writers during a full scan.

The [runner](run.py) supplies the generic HTTP client, the operator command
in place of the .NET switch, and an independent SQL writer for the scoped
JSONB ledger. The existing grader supplies all states, expected quantities,
visibility bounds, control-row version checks, target deletion and restart
schedule. The same PostgreSQL relation is visible to the grader. No Rust or
application SQL was authored for this submission.

In both runs the first read returned one unit for the held order and four for the control.
Release, shipment, hold, rollback, a write during downtime and 24 live SQL
changes passed. Losing the published control row left its source intact.
Two repairs restored the result and a cold restart retained both quantities.
These runs measure functional behavior on one PostgreSQL authority.
Asynchronous replication, production throughput and agent effort remain unmeasured.
