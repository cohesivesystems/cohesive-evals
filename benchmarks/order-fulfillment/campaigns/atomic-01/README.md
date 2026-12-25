# Atomic cancellation on the full fulfillment host

[Issue #275](https://github.com/cohesivesystems/cohesive-evals/issues/275) · [Reference change](remainder.patch) · [Results](results.json) · [Package hashes](dependency-manifest.json)

This developer qualification starts from the two unmodified [transfer-05](../transfer-05/)
fixture checkpoints. The reference adapts the passing cancellation submission
`codex-remainder-3-map` to the full compact application. Its migration, HTTP
tests and shipping behavior remain in the application. The command now uses
the generated Process model. The participant workspaces receive the SDK and
the ordinary shipping fixture. Only a separate reference copy gets the solution.

The 28 local packages come from [a28f1a02](https://github.com/cohesivesystems/cohesive/commit/a28f1a0274052bee538b96996a782fac96216936).
This combines [lambda authoring](https://github.com/cohesivesystems/cohesive/pull/913),
[transactional queries](https://github.com/cohesivesystems/cohesive/pull/916)
and [explicit state-only execution](https://github.com/cohesivesystems/cohesive/pull/919)
on the [receipt-enabled SDK](https://github.com/cohesivesystems/cohesive/pull/888).
The SDK suite passed 219 selected tests with PostgreSQL 16.

## Cancellation semantics

1. Lock the order before observing the remaining quantity. Shipping and
   cancellation serialize on that order.
2. Follow the inverse reservation relationship with a bounded ProcessQuery.
   Order and reservation IDs may differ. The declaration filters both tables
   by partition. The single-warehouse host grants its demo identity access
   to that exact query. The grant covers the complete projection.
3. Require one reservation. The reader admits two rows. A third proves the
   same conflict, even if there are hundreds of reservations. The endpoint
   catches only the row-limit exception for its sole bounded query. A byte
   budget failure or an unrelated execution error remains a fault.
4. The order transition returns Applied, Replay or Conflict. Only Applied
   invokes the strict stock credit. A refusal rolls back the order change.
   Replay relies on persisted cancellation state. Other operations retain
   their normal receipts.
5. After commit, the handler reads the terminal order's balance for the HTTP
   response. This uses the benchmark's immutable reservation facts.

The transition and the public result use a named enum. An explicit string
converter is needed by offline Transition Assurance on this build. See
[SDK #904](https://github.com/cohesivesystems/cohesive/issues/904).

## Qualification

The fresh starters passed their existing shipping tests. The reference passed
cancel-first, ship-first and three race schedules on independent restores.
The submitted suite also covers two application hosts, repeated migration,
replay, missing and multiple reservations, and includes an added case with
302 reservations. A disposable copy forces the stock credit to reject after
the order transition. The endpoint returns 409 and the original shipping
state, balance and seven available units survive restart.

| Full host, nonblank lines including comments | Production | Tests |
|---|---:|---:|
| [Original cancellation](../../probes/transactional-command/Before.cs) | 1047 | 331 |
| [Local adapter included](../../probes/transactional-command/) | 1092 | 331 |
| Process.Atomic | 1106 | 333 |

The generated graph removes manual transaction control. Host registration,
authorization, activation and terminal result decoding still cost application
code. This qualification measures correctness and source size. It uses no
author sessions and provides no token measurements.

## Replay

Use the private transfer-05 input archive, the pinned Docker images and the
exact local package feed with its dependency-manifest.json. Use a fresh output
directory. The replay verifies the starting source, warehouse and release
hashes, restores offline, and records results only after the rollback check.

```sh
export PYTHONPATH="$PWD"
python3.13 benchmarks/order-fulfillment/probes/transactional-command/replay.py \
    .benchmark-runs/transfer-05 .benchmark-runs/atomic-replay \
    --atomic-feed .benchmark-runs/atomic-275/a28f1a02/packages
```

The output contains the clean `dotnet/cohesive-compact` starter, both
`inputs/<task>/fixture` trees and the separate
`qualification/cohesive-compact/remainder/work` reference. Use the original
transfer-05 controller only with its original inputs. Fresh package builds
can have different hashes and require a new manifest and qualification.
