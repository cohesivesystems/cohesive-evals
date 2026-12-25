# Fulfillment oracle v1

A trusted evaluator supplies the current **expected** state and one operation.
The reference returns the expected status and next state. The grader calls the
participant over HTTP separately. It never seeds the next expectation with an
observed participant response.

The default runs the existing Python rules in process. An alternate executable
receives one UTF-8 JSON object on standard input, followed by EOF. It must write
one JSON object on standard output, exit zero and finish within ten seconds.
Every invocation is independent. Send diagnostics to standard error. Use no
application credentials, network requests or persistent state.

From the repository root, try the Python executable.

```sh
python3.13 -m cohesive_evals.oracles <<'JSON'
{"version":1,"task":"partial-release","state":{"status":"Packed","held":true,"remaining":3,"released":2},"command":"ship","quantity":1}
JSON
```

Expected reply

```json
{"version":1,"status":200,"state":{"status":"Packed","held":true,"remaining":2,"released":1}}
```

## Fields

All fields shown above are required. Extra and duplicate fields are invalid.
Use integer version 1. State field names persist across a step. Counts are nonnegative
integers. The request quantity is a signed 32-bit integer or null, as specified below.

| Task | State | Commands | Reply status |
|---|---|---|---|
| [partial-release](../../../cohesive_evals/oracles/release.py) | status (Submitted, Packed or Shipped), held (boolean), remaining, released | ship and release-quantity take an integer. pack, unpack, hold and release take null. | 200, 400 or 409 |
| [remainder](../../../cohesive_evals/oracles/remainder.py) | shipped, cancelled, outstanding, allowance, available | ship one unit, cancel or restart. All use null quantity. | 200 or 409, null for restart |

In the second row the wire command for shipping is `ship`. The initial ledger is
`{"shipped":1,"cancelled":0,"outstanding":2,"allowance":1,"available":7}`.
Cancellation returns remaining stock at most once. Restart preserves state. For the
ship/cancel race, the grader computes both legal serial orders using the selected
reference. A business rejection is a successful oracle call with the expected status
and unchanged state.

## Select a backend

Append `--oracle python3.13 -m cohesive_evals.oracles` as the final option to
[grade_release.py](../tasks/driver/grade_release.py) or
[remainder/grade.py](../tasks/remainder/grade.py) to exercise the process boundary.
Substitute a trusted executable and its arguments to use another language. No shell
is involved. Run from the repository root or install the package for module resolution.
Omit the option for the in-process backend.

Malformed envelopes, incorrect scalar types, invalid statuses, timeouts and failed
processes are evaluator setup failures. They earn no behavioral result. The
[protocol](../../../cohesive_evals/oracles/protocol.py) checks structure. Qualify
the semantics of a new backend independently before scoring participants.

## Stateless queries

The same executable also accepts a query instead of a transition. Use the
following request to try it from the repository root.

```sh
python3.13 -m cohesive_evals.oracles <<'JSON'
{"version":1,"task":"shipment-planner","operation":"plan","input":{"order":"A","requested":4,"shippable":2}}
JSON
```

Expected reply

```json
{"version":1,"result":{"orderId":"A","requested":4,"shipNow":2,"supervisorReview":2}}
```

Use exactly the four request fields and two response fields above. The pair
of task and operation selects the shapes of input and result. Each invocation
gets a complete snapshot. The grader owns fixture changes, HTTP, clocks, retries,
proposal validation, assertions and evidence. The reference never contacts the
application. Predictive views take the score from the independent provider ledger.

Append `--oracle python3.13 -m cohesive_evals.oracles` to a standalone task grader
that lists the flag in `--help`. To cover shared callers, historical pilots or
multiple tasks in a single process, supply a JSON array of trusted arguments
through the evaluator environment. An explicit command takes precedence. For
example, exercise the split grader's tests with a fresh process per prediction.

```sh
COHESIVE_EVAL_ORACLE='["python3.13","-m","cohesive_evals.oracles"]' \
  python3.13 -m unittest discover -s benchmarks/order-fulfillment/tasks/split
```

Use an installed executable or absolute paths if a runner changes directories.
Process startup can dominate exhaustive sweeps. Omit both settings to use
Python in process. A configured backend must handle every operation invoked
by the selected suite. There is no fallback after an error.

### Query contracts

The [executable examples](../../../tests/test_oracle_queries.py) give a complete
request payload and expected result per operation. The
[contract definitions](../../../cohesive_evals/oracles/queries.py) check field
sets and types. All fields are required. Names are case sensitive. Lists
preserve order and duplicates unless described as sets. Object maps use
string keys. Quantities, priorities, revisions, scores and durations are
integers. Time instants use ISO 8601 with an offset. A nullable field is
present even when its value is null.

An **order** has `status` (string), `remaining`, `held` (boolean) and `released`.
A **page** is an array of up to 50 distinct `{orderId, priority}` rows in rank
order. **Facts** include four fields.

* `orders` maps order IDs to orders.
* `assignments` maps order IDs to `[warehouse, priority]`.
* `lines` maps order IDs to arrays of `[sku, quantity]`. Split queries instead
  map line IDs to `[orderId, sku, quantity, warehouseOverride]`. A null
  override uses the order's current assignment.
* `stock` is an array of `[warehouse, sku, units]` with unique warehouse/SKU pairs.

| Task / operation | Input fields | Result |
|---|---|---|
| ranked / page | Facts and site | Page |
| split / page | Split facts and site | Page |
| split / allocations | Split facts and order ID in order | Array of {warehouse, units} |
| explanations / assess | Facts, key, order ID in order | Order fields plus assessmentId, orderId, warehouse, reason, priority and items (array of {sku, required, available}) |
| analytics / report | site, day (local date), zones (warehouse to IANA name), orders as [id, warehouse, units, created, promised] rows, deliveries as [eventId, orderId, kind, units, at] rows | {warehouse, date, dueOrders, onTimeOrders, onTimeBasisPoints, heldUnits}. Basis points may be null. Unknown sites return null |
| optimization / optimum | capacity, rows mapping IDs to {minutes, value, scoreRevision} | {value, winners}. Each winner is a set of IDs encoded as an array. Include all ties. The empty selection is [ ] |
| dispatch-view / quantity | Order fields | Shippable units |
| action-discovery / offer | Order fields and orderId | {orderId, actions}. Each action has name. Only ship and release-quantity include minQuantity and maxQuantity |
| shipment-planner / plan | order ID in order, requested, shippable | {orderId, requested, shipNow, supervisorReview} |
| acknowledged-shipment / ship | order (order object), quantity | {order, outcome} with updated order and Shipped or Rejected |
| predictive / features | order ID in order, row as [revision, observed, cutoff, remaining, held, released, priority] | {orderId, revision, modelVersion, remainingUnits, blockedUnits, priority, minutesToCutoff} |
| predictive / view | current, scored, risk, asof, observed. The score revision, risk and observed instant may be null | {currentRevision, scoreRevision, modelVersion, riskBasisPoints, ageSeconds}. All but currentRevision may be null |

Earlier fulfillment pilots retain their original field names and lifecycle rules.

| Task / operation | Input fields | Result |
|---|---|---|
| baseline / fulfill | status, sku, quantity, available, limit, quarantined, reservedSku, reservedQuantity. Missing records and absent limits use null. quarantined is boolean | Outcome string. The grader advances its ledger on a fresh acceptance |
| packed / decision | state, command | Destination status or conflict code beginning with Order |
| lifecycle-sequences / step | state as [status, held, remaining], command such as Ship:1 | {accepted, state} with boolean acceptance and the next triple |
| case-discovery / ship | Status, Hold | {Accepted, Status, Id, Hold} |
| partial-shipping / ship | Status, Hold, Remaining, Quantity | {Accepted, Status, Id, Hold, Remaining} |
| materialized-availability / rows | orders (IDs), reservations as {id, orderId, sku, quantity} objects, inventory mapping SKUs to units | Array of [orderId, reservationId, sku, quantity, available] rows. An empty order has four null cells |
| pick-list / page | location, local orders as {id, priority, packed, held, lines} with [sku, quantity] rows, local stock mapping SKUs to units | Page |

The pick-list pilot scopes its input to one location. Its eligibility and
tie-breaking rules predate the ranked task. The two operations are distinct.
The transition contract above remains unchanged.
