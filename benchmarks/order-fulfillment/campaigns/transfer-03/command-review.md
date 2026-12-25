# Where did the extra 173,912 tokens go?

We reviewed the six partial-release and cancellation sessions per stack in
[transfer-03](README.md#author-results). All 18 passed the independent evaluator
and their submitted test commands. The controllers used the qualified starters,
Codex and no discovery sidecar. [Per-session accounting](command-review.json)
links to the original [submission hashes and LOC](author-results.json) by slot ID.

**The biggest difference appeared before the first application edit.** At that
point compact Cohesive had already consumed 172,253 tokens across six sessions.
Raw Alchemy used 77,956. This explains 54% of the gap by timing. It includes
orientation, planning and SDK searches. The first application response is a
reviewed boundary, so treat this as an estimate.

## Measured usage

Each row totals three attempts. Charged tokens equal uncached input plus output.
LOC is net change from the inherited checkpoint. Opening context, inherited
source, test scaffolding and framework instructions differ across arms.

| Change | Stack | Requests | Uncached input | Output | Charged | Production LOC | Test LOC |
|---|---|---:|---:|---:|---:|---:|---:|
| Partial release | Raw Alchemy | 31 | 49,096 | 15,345 | 64,441 | +111 | +423 |
| | Native Alchemy | 66 | 101,392 | 23,408 | 124,800 | +104 | +440 |
| | Compact Cohesive | 66 | 119,593 | 32,476 | 152,069 | +128 | +939 |
| Cancellation | Raw Alchemy | 34 | 61,281 | 17,189 | 78,470 | +171 | +392 |
| | Native Alchemy | 57 | 98,887 | 28,311 | 127,198 | +185 | +432 |
| | Compact Cohesive | 71 | 133,544 | 31,210 | 164,754 | +366 | +608 |

Of the 173,912 extra charged tokens relative to raw Alchemy, 142,760 (82%)
were uncached input and 31,152 were output. The Cohesive starter had 913
production lines, native Alchemy 449 and raw Alchemy 359. Cohesive began with
a three-line test runner and an explicit request to use Assurance and Simulation
where applicable. Both Alchemy starters had executable tests and general test
instructions. These differences limit what we can attribute to the SDK alone.

## Estimated use by activity

Thousands of charged tokens over both changes, rounded independently.
Each column covers six sessions. A dash means no dedicated window identified.

| Activity | Raw Alchemy | Native Alchemy | Compact Cohesive |
|---|---:|---:|---:|
| Opening input | 13.4 | 18.8 | 13.5 |
| Inspect application, tests, schema and database | 65.8 | 86.2 | 121.9 |
| Look up SDK packages, source or examples | — | 22.6 | 44.9 |
| Implement application changes | 19.1 | 23.6 | 27.3 |
| Standalone build or restore | 0.6 | 0.4 | 3.0 |
| Write and run tests or exercise the API | 31.5 | 46.2 | 59.3 |
| Diagnose failures and repair | — | 20.8 | 6.9 |
| Documentation and handoff | 10.1 | 6.3 | 7.7 |
| Mixed activity | 2.3 | 27.2 | 32.4 |

We manually reviewed shell commands, file changes and errors in usage order.
The [review labels and replay](command_review.py) assign each response's output
and the following request's uncached input to the dominant activity. Opening
input is separate. This approximates the cost of retrieving a tool result.
Cache misses, parallel calls and tool completions crossing response boundaries
can shift charges between labels. Builds bundled with edits or test commands
stay with those activities. Dedicated SDK lookups during repairs count under
SDK, and substantial overlaps stay mixed. The provider gives exact request
counts and tokens, without per-tool billing. These buckets and the earlier
timing split describe the same tokens and must not be added together.

## Partial release

Both TypeScript arms used the same release decision in repeat 1. Raw Alchemy
applied the decision against the SQL row. Native Alchemy sent the command to
the persistent aggregate and maintained the SQL projection.

```ts
function releaseQuantity(order: State, { quantity }: ReleaseQuantity) {
  return order.status === "Packed" && order.held && quantity > 0 && quantity <= order.remaining - order.released
    ? [new QuantityReleased({ quantity })] : new Denied();
}
```

All three compact submissions converged on the same command.

```cs
ReleaseQuantity = orders.Command<ShipQuantity, bool>(t => t
    .Requires((order, input) => order.Status == OrderStatus.Packed && order.ShippingHold, (_, _) => false)
    .Requires((order, input) => input.Quantity > 0 && input.Quantity <= order.Remaining - order.Released, (_, _) => false)
    .Set(order => order.Released, (order, input) => order.Released + input.Quantity)
    .Return(true), id: "example/order/release-quantity", revision: "1").Transition;
```

The application difference was only 17 net lines across three attempts.
The test difference was 516. All three Cohesive authors extracted package
documentation. Two hit CS1061 using result.IsAccepted. One switched to
result.Decision.IsAccepted and one used the Boolean outcome. Outcome is
application data and can differ from admission. The [offline result](https://github.com/cohesivesystems/cohesive/blob/5e0d8be7/src/Cohesive.Transitions/Execution/OfflineTransition.cs#L14)
wraps a decision. Sequence steps already expose IsAccepted directly.
Two authors also tried an unsupported dotnet build --locked-mode switch.
That is a tooling issue. Provide the exact restore and build commands in
the starter along with one runnable test and reusable HTTP host fixture.

## Cancellation

| Repeat | Raw Alchemy | Native Alchemy | Compact Cohesive |
|---|---|---|---|
| 1 | Row lock and SQL credit | Read aggregate, then SQL credit and cancellation | Typed balance read and two local transitions, 59,980 tokens |
| 2 | Row lock and SQL credit | Aggregate execution plus SQL credit and order write | Direct Npgsql transaction with version increments, 44,748 tokens |
| 3 | Row lock and SQL credit | Read aggregate, then SQL credit and cancellation | Typed balance read and two local transitions, 60,026 tokens |

All three native submissions kept the inventory credit in SQL. These are
hybrid implementations. The native label describes the starter's shipment
aggregate and does not require every new command to use the event log.

Both local-transition authors hit the same startup exception. The starter
registers receipts for existing process work. PrepareTransition checks
attachments on the whole registration. Both authors extracted MapEntities
and bound the same physical tables a second time for state-only work.

```cs
var local = PostgresPersistenceBindings.Define(new("orders"), MapEntities).Bind(database, "fulfillment");
```

The [existing transaction guide](https://github.com/cohesivesystems/cohesive/blob/5e0d8be7/src/adapters/Cohesive.Adapters.Postgres/postgres-transactions.md)
mentions the restriction. The missing example is coexistence with the
existing receipt-backed repository. Repeat 3 also encountered REL2258
and REL2255 trying to bound a lookup with paging and ordering. Both local
submissions used extremely large row and byte limits for the balance query.
Repeat 2 took responsibility for locking and incrementing observation versions
in SQL. The roughly 15k difference between approaches is observational.
Repeat 3 reached the budget while running tests, so its cost is censored.

## Recommended experiments

1. Keep the compact command shape. Give authors a short application map,
   an executable offline assertion covering acceptance and rejection, and
   reusable setup for migration, HTTP and restart. Test the map and fixture
   independently on the same SDK. Keep verification requirements constant.
2. Supply a supported way to reuse mapped tables for local work alongside
   a receipt-backed registration. Preserve rejection of unsafe writes. Show
   rollback when the second operation rejects and test concurrent shipping,
   retries and receipt preservation. Include a bounded zero/one/many read
   that can detect a second match without introducing a paging requirement.
3. Replay frozen submissions against the SDK changes first. Then compare
   matched author trials on fixed inputs. Measure time to first edit, lookup
   tokens, first successful build, submitted test coverage and independent
   grades. Keep the SQL solution visible as a separate implementation choice.

Reproduce with the original private evidence from the repository root.

```sh
dir=benchmarks/order-fulfillment/campaigns/transfer-03
PYTHONPATH="$PWD" python3.13 "$dir/command_review.py" .benchmark-runs/transfer-03 /tmp/command-review.json
cmp "$dir/command-review.json" /tmp/command-review.json
```

SDK follow-ups are [#879 for PostgreSQL local transactions](https://github.com/cohesivesystems/cohesive/issues/879)
and [#880 for offline transition verification](https://github.com/cohesivesystems/cohesive/issues/880).
