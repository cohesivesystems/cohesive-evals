# C7 · Named warehouse changes and provider selection

This [Cohesive reference](cohesive.patch) uses the same sealed C6 application,
revision 9 and 10 database archives and [C7 checks](../admission_checks.py)
as the [previous replay](../reaction/README.md). Only Cohesive runs again.

## Assignment and publication

The assignment still has type `Transition<AcceptedOrder, WarehouseEdit, bool>`.
Its net-change rule contributes to the fingerprint. Editing only the owner
or repeating a move does not emit a warehouse change.

```csharp
internal readonly Transition<AcceptedOrder, WarehouseEdit, bool> AssignWarehouse =
    domain.Intake.Transition<WarehouseEdit, bool>(new("intake/assign"), new("3"), t => t
        .Set(x => x.Warehouse, (_, edit) => edit.Warehouse)
        .Set(x => x.WarehouseOwner, (_, edit) => edit.Operator)
        .Return(true))
    .EmitWhenChanged(
        order => order.Warehouse, domain.Intake.Event<WarehouseChanged>(new("intake/move"), new("1")),
        (before, after) => new WarehouseChanged(before.Id, before.Partner, before.Warehouse, after.Warehouse));
```

The application keeps one `AssignWarehouse.Channel<WarehouseChanged>("warehouse-moves")`
handle. Preview uses `WarehouseMoves.Execute`, and the live atomic command takes
`AssignWarehouse` directly. Webhooks and stock transfer subscribe separately.
Only stock transfer has a claim on the order.

```csharp
storage.UsePostgresOutbox(domain.Intake, Intake.WarehouseMoves, FulfillmentStoragePolicy.LocalPartition,
    required: transfer, initialization: PostgresSchemaInitialization.CreateIfMissing);
```

A named feed has its own history and per-subject progress. This experiment
starts before any warehouse event is published. It does not migrate pending
work or cursors from an earlier unnamed feed.

## Routing and recovery

```csharp
Routing = new(move => move.Partner, move => move.To,
    policy.Accounts.Select(a => new ProviderRequirement(a.Key, a.Value.Required, a.Value.Preferred)),
    policy.Routes.Select(r => new ProviderPool(r.Key, r.Value.Select(name =>
        new RequestProviderOffer(name, policy.Capabilities[name], Connection: "stock")))));
```

The application supplies the catalog, preference and offer order.
`Routing.Choose(move)` explains every permitted candidate for preview.
`Routing.Exclusive(releaseOn: "Transferred")` compiles the same policy into
a retained route table. The SDK checks every profile and pool pair at setup
and stores one winning provider and account per eligible pair. This cost
still scales with the product of the two catalog sizes.

If a matching move has no route or an outstanding claim, the assignment,
event and new claim all roll back. On restart the worker selects the
retained edition for that emission. A later move uses the current edition.
The application still maps the matched provider, event and current order
quantity into the transfer Process and declares the stock operations and
compensation. Quantity stays fixed in these schedules. Policy changes use
a stopped producer and a replacement host.

## Qualification

The [recorded replay](result.json) passed all 43 scenarios. Each of the
three C7 schedules stopped twice before Process insertion. The overlapping
requests returned 204 and 409. After a completed prefix, the pending
move kept `harbor` through replacement. The next move selected `delta`.
The [cross-replay check](../test_exclusive.py) matches all 19 deliveries
including their IDs and recipients and all 14 first stock commits including
their keys and providers. It allows different arrival orders across recipients
and independently generated provider tickets.

The five withdrawal schedules, nine transfers, 19 previews and seven
customer delivery schedules passed on separate restores. Interrupted undo
returned 202 twice and finished Cancelled. Both late withdrawal schedules
returned 409 twice. The comparison covers reference implementations only.

Relative to the earlier reaction replay, the application adds 29 C# lines
and removes 42. The SDK adds 374 production lines and removes 30 relative
to `aa665eed`, excluding tests and documentation. These are textual changes,
not an authoring time or token measurement.

## Reproduction

Build the [23 packages](dependency-manifest.json) with the
[C3 feed procedure](../../../../../replay/README.md) from SDK
`a4f73cacc667b2e5ce72309ccce73422688cce9e` at `0.1.0-eval.a4f73cac`.
From the admission directory use a fresh output directory.

```sh
python3.11 replay_exclusive.py "$c3_publication" "$c6_cohesive" "$feed" "$out" --channel
python3.11 -m unittest test_admission test_admission_evidence test_exclusive
```
