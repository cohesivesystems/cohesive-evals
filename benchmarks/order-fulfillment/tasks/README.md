# Full-stack order fulfillment development pilot

New to order fulfillment? [Follow one held order from reservation through cancellation](../domain/DOMAIN.md).

Follow the [task graph](../sequences/TASK-GRAPH.md) for the merged paths and the [obligation graph](../sequences/OBLIGATION-GRAPH.md) for credit prerequisites.
The [sequence](sequence-v1.md) describes the product requests and SDK rewind rules.

The [capture and refund pilot](settlement/README.md) extends the payment branch in development. Its results are separate from the version 1 scoring graph.

The [pack extension comparison](pack-extension/README.md) starts from four isolated starters and tests authorization, transactional updates, replay and recovery outside the main sequence.

See [warehouse membership](warehouse-membership/README.md) for the three-arm authorization and recovery pilot and [two-person approval](dual-approval/README.md) for its continuation.

The [standalone Lean/Rust checkpoint](checkpoint/lean-rust/README.md) qualifies
the starting lifecycle and durable PostgreSQL deployment against the same
public commands, offline paths and inventory invariants as the paired baseline.
The [Lean/Rust partial-release reference](partial-release/lean-rust/README.md)
upgrades a held order on that store and records the first two-step development trajectory for this runtime.

[Incremental publication](incremental-publication/README.md) branches from search cutover to measure warehouse corrections under a PostgreSQL read budget. [Online quantity migration](online-quantity/README.md) adds fractional picking while scanners keep writing whole units. [Publication telemetry](publication-telemetry/README.md) follows a correction through search retries and export.

## Original Cohesive development path

Carry one Cohesive application and its database forward. Start from cohesive-evals `fa7d21af204308f0e4594d5fbf5bda6c78596a35` (#70), its Cohesive lifecycle reference and published SDK `0.1.0-eval.439aa6a9` (locks and package digests under `../lifecycle-sequences/replay`). The checkpoint overlay exposes and persists the existing offline shipping and hold rules. PostgreSQL image: `postgres:17.10-alpine3.24`. This is a development pass; record SDK changes and rerun the whole path on one released stack before freezing.

| Step | Change | Checks retained at every later checkpoint |
|---|---|---|
| 0 | Persist the existing lifecycle | Pack a three-unit order, hold it, reject shipping, preserve identity, status and remaining quantity across restart. Retain the existing lifecycle sequence contract. |
| 1 | Release a quantity under hold | Upgrade that same row. A legacy held order starts with zero released units. Release adds a positive allowance up to the remaining held units. Shipping consumes both remaining quantity and allowance; rejects preserve both. Full release clears the hold; setting a hold revokes the allowance. |
| 2 | Materialize shippable quantity | The persisted view equals the order after release, shipment, rejection, restart and resync. Unrelated orders retain their values. |
| 3 | Expose actions via API and MCP | Both surfaces advertise the same feasible actions and quantity bounds; execution independently enforces them. |
| 4 | Plan fulfillment with an agent | Given a held order and a fulfillment goal, discover actions and ship only the permitted quantity. Record tool calls and verify actual order state. |
| 5 | Interrupt and resume | Recover an acknowledged operation without duplicating shipment. The held remainder, view and discovery agree after recovery. |

The Step 1 allowance counts unshipped units approved while a hold remains active. Unpack/repack preserves it. A whole-order release makes all remaining units shippable. Shipping the final unit moves the order to Shipped. Each step inherits the previous working application; fresh grading checks all earlier obligations. Future steps have their own implementation PRs.

## Running the first evolution

[Path tracker #71](https://github.com/cohesivesystems/cohesive-evals/issues/71) · [Partial release #72](https://github.com/cohesivesystems/cohesive-evals/issues/72)

The [typed hosting replay](checkpoint/typed-host/README.md) measures the same step-zero behavior after three SDK refinements. The [lifecycle authoring replay](checkpoint/lifecycle-authoring/README.md) extends that comparison to entity discovery, machine declarations and grouped HTTP commands.

Step 0 is checkpoint commit `6232419`. Its host delta binds shipping commands and maps the existing hold and remaining quantity fields to PostgreSQL. The setup seed can supply a multi-unit order. The original public create route still creates a one-unit order.

From the repository root, run the live migration check in a fresh directory with Python 3.13, .NET 10, and the pinned PostgreSQL Docker image available locally.

```sh
PYTHONPATH=. python3.13 -B benchmarks/order-fulfillment/tasks/verify.py /tmp/full-stack-release-run
```

The verifier seeds a Submitted three-unit order through the old application, packs and holds it over HTTP, and restarts the old host. The new host must exit during schema preparation with `postgres.schema.columnMismatch` naming `cohesive_orders.released`. The verifier then runs the migration twice on the same database, and starts the new application without reseeding. It also starts the evolved application against a separate empty database and creates an order through the public API. The clean lifecycle oracle runs 130 paths against each version. Step 0 uses the frozen executor. Step 1 uses the SDK sequence runner with the evolved typed outcomes.

To materialize the carry-forward Step 1 application separately:

```sh
PYTHONPATH=. python3.13 -B benchmarks/order-fulfillment/tasks/build.py /tmp/full-stack-step1 --partial-release
```

The runnable host project is under `cohesive/src/Fulfillment.Application` in the output. For an existing Step 0 database, stop that host and apply [migrate.sql](partial-release/migrate.sql) before launching Step 1. A new empty database initializes directly. `POST /orders/{id}/release-quantity` and `POST /orders/{id}/ship` accept a JSON body such as `{"quantity":1}`. `GET /orders/{id}/shipping` returns the committed state. The hold flag remains set after a quantity grant, even when the allowance covers all remaining units; only the whole-order release command clears it.

Step 1 uses [SDK 777e9e3a](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-777e9e3a). Both quantity commands declare `.FromBody()` and map typed rejection cases. Malformed JSON returns 400 with `http.invalidJson`. A non-JSON content type returns 415 with `http.unsupportedMediaType`. Nonpositive quantities return HTTP 400; over-release, holds and lifecycle conflicts return HTTP 409 with domain-specific Problem Details codes. Partial release has a dedicated Packed-to-Packed edge. Authored revisions convey compatibility intent; the canonical fingerprint identifies exact content. [Revision drift tooling](https://github.com/cohesivesystems/cohesive/issues/602).

## Shippable quantity

[Step 2 (#74)](https://github.com/cohesivesystems/cohesive-evals/issues/74) carries the held order from the partial-release host (`73005eff`) into a third host. A rooted relation projects one row per order. Packed orders expose their released allowance while held and their remaining quantity while unheld. All other states expose zero. An unknown order returns 404 from `GET /orders/{id}/shippable`.

The host registers the target with `AddPostgresRowsWorker`. The SDK initializes it and completes the first pass before HTTP starts. The verifier reads the preexisting control order immediately. Subsequent updates are asynchronous. The verifier waits up to 20 seconds for the applied revision to catch up before comparing the public row. It checks a control order’s physical tuple version across incremental writes, then deletes its target row and requires an explicit resync to restore it from the source. The worker uses a deployment-provided `Shippable__PositionKey` and PostgreSQL logical replication. [Step 2 SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-b1ab60fd)

```sh
PYTHONPATH=. python3.13 -B benchmarks/order-fulfillment/tasks/verify.py --shippable /tmp/full-stack-shippable-run
```
