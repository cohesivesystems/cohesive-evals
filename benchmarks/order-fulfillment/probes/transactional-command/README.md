# A transactional cancellation command

[Before](Before.cs) · [After](After.cs) · [Local adapter](LocalCommands.cs) · [Replay evidence](results.json)

This is an executable design probe on SDK 776c4a4d. It uses the passing
[transfer-05](../../campaigns/transfer-05/README.md) map-only submission from
repeat 3. LocalCommands is proposed adapter code. No new SDK method was
required to run this test.

## What the author writes

The original method opens a transaction, runs a typed query, sets up identity,
passes partition and ID on both writes, classifies the first decision and
turns a failed second decision into an exception. Returning an ordinary HTTP
error from the original transaction callback would commit any prior changes.

The proposed handler names the business decisions. It reuses the same
prepared query and both existing compiled transitions. The application binds
the partition and its demo identity once on LocalCommands. In a multi-user
service these must come from an authorized scope per request.

```csharp
public Task<IResult> Cancel(string id, CancellationToken token) =>
    commands.Execute(balances, id, token, CancelConflict, async (tx, order) =>
    {
        if (order.Reservations.Count != 1) return CancelConflict();
        var reservation = order.Reservations[0];
        var (state, applied) = await tx.ApplyOrReplay(cancel, id, new StockQuantity(reservation.Quantity),
            replayWhen: o => o.Status == OrderStatus.Cancelled && o.CancelledQuantity > 0);
        if (applied)
            await tx.RequireApplied(release, reservation.Sku, new StockQuantity(state.CancelledQuantity));

        return Balance(state.Id, state.Status, state.Remaining, state.CancelledQuantity, reservation.Quantity);
    });
```

The distinction between the read and the locked transition matters. The
reservation supplies immutable SKU and original quantity. Only the locked
order knows what remains after a simultaneous shipment. Credit that amount
once. A replay reconstructs the response from persisted cancellation state.
An ordinary cancellation with zero recorded credit is a conflict.

| With three reserved, one shipped and seven available | Shipped | Cancelled | Available |
|---|---:|---:|---:|
| Cancellation wins | 1 | 2 | 9 |
| Another shipment wins before cancellation | 2 | 1 | 8 |
| Credit rejects and the transaction rolls back | 1 | 0 | 7 |

## Results and costs

The original and adapted versions passed cancel-first, ship-first, three
races, and the submitted test command. The evaluator also checks replay,
restart, the original reservation, stock and HTTP responses. In a separate
copy we supplied zero to the second transition to force a refusal. The
handler returned 409. After restart the old order remained packed and held
with two outstanding, one released, no cancellation and seven available.

The original handler throws on failed credit. The prototype maps that
failure to 409 and rolls back. It also rolls back HTTP results outside
2xx instead of treating every normal return as a commit. Storage errors
propagate. It does not automatically retry, persist command receipts or
support external effects.

| Nonblank lines including comments | Original | Adapted |
|---|---:|---:|
| Cancel method | 27 | 11 |
| Cancellation file including GET and binding | 57 | 42 |
| Shared adapter | 0 | 60 |
| Whole application including adapter | 1,047 | 1,092 |

The reduction in author code comes at a real shared cost. No inference was
run. This is evidence for behavior and authoring shape only.

## SDK direction

Keep the domain rules, replay predicate, credit calculation and response
projection explicit. Keep the existing Transition and Relation IR. For
production, extend the [atomic Process surface](https://github.com/cohesivesystems/cohesive/blob/ff6f99dc/src/Cohesive.Processes/README.md#handling-a-rejected-command-in-an-atomic-process)
with an authorized keyed relation read and the applied state or a typed
outcome containing the credited quantity. The [PostgreSQL binding](https://github.com/cohesivesystems/cohesive/blob/ff6f99dc/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs)
supports locked point reads. A reservation is looked up by order using
an inverse relationship, and the reservation ID can differ from the order
ID. Substituting a point read by order ID would lose that contract.

An SDK implementation should use explicit applied, replay and conflict
outcomes in Process IR, with HTTP mapping after the transaction. Restrict
replay to an authorized business decision. Never turn authorization denial
or a storage fault into replay. The prototype callback itself is ordinary
C# and cannot be inspected as Process IR. It assumes a trusted fixed demo
partition, immutable reservation facts and exactly two write steps. Its
fixed activation labels and HTTP-specific exception handling should stay
local to this experiment.

## Replay

Use the original private transfer-05 workspace with Docker and the pinned
images. The driver verifies the source, submission patch and warehouse,
then builds in temporary copies. Both handler files represent the same
class at different points in time. Only After.cs is compiled with the adapter.

```sh
PYTHONPATH="$PWD" python3.13 benchmarks/order-fulfillment/probes/transactional-command/replay.py \
    .benchmark-runs/transfer-05 /tmp/transactional-command.json
```
