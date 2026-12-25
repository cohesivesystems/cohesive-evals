# C7 · One route rule for assignment and transfer

This [Cohesive replay](cohesive.patch) builds on the [exclusive admission
replay](../exclusive/README.md). Both overlays apply directly to the same
sealed C6 application. The original references, checks and both C3 database
archives are unchanged.

## Declaration

Previously, the publisher called `planner.Choose` to check eligibility,
and the worker repeated the matching logic with `routes.Single`. A change
to one could admit work that the other could never start.

The application still owns provider preference and capabilities. It builds
a finite table of eligible routes and declares how an event matches one.

```csharp
internal ReactionAdmission<WarehouseChange, Route, string> TransferAdmission() =>
    Reaction.Exclusive(
        from partner in policy.Accounts.Keys.Order()
        from destination in routes.Keys.Order()
        let choice = Choose(partner, destination)
        where choice.Destination is not null
        select new Route(partner, destination, choice.Destination!.Provider),
        (WarehouseChange move, Route route) => move.Partner == route.Partner && move.To == route.Destination,
        releaseOn: "Transferred");
```

The Process receives a single matched route. It still owns stock requests
and compensation. The application maps the event, order and route to its input.

```csharp
AssignmentChange.Subscribe(Transfer).StartDurable(
    new TransferReservation(stock), stock.Requests, admission: planner.TransferAdmission(),
    required: domain.Orders, key: fact => fact.OrderId,
    input: (_, fact, order, route) => new MoveStock(
        fact.OrderId, fact.From, fact.To, route.Provider, order.Remaining, ""));
```

The PostgreSQL binding receives only the resulting subscription as
`required: transfer`. The publisher has no planner dependency. The SDK
lowers the join to a symbolic expression, checks route uniqueness, and
reserves the subject in the same transaction as the assignment and event.
The worker resolves the route from the retained publication interval.
A successful transfer releases its own claim. A refusal, compensation or
cancellation leaves the subject blocked for intervention.

The table is bounded by configured partners and destinations. The experiment
restarts the host before changing settings. It does not cover overlapping
configuration deployments or migration of existing claims. Quantity is read
at first durable start and stays fixed in this fixture.

## Withdrawal during recovery

The [first attempt](first-attempt.json) on SDK `3e5c5d3a` passed all
three admission schedules and two withdrawals. In the interrupted undo
case the cancellation endpoint then returned 503 followed by 202. Both
requests were required to return 202.

An SDK test issuing six concurrent withdrawals reproduced five Retry
responses before the fix. The fixture sends its two requests sequentially
alongside the worker, so this probe establishes a related race. The HTTP
trace alone cannot identify the original storage disposition. SDK
`aa665eed` serializes local withdrawals per emission, checks durable state
after contention and bounds physical retries to the original command and
wait. The six-way test now passes. The application and grader stayed fixed.

## Qualification

The [fresh replay](result.json) passed all 43 scenarios on SDK `aa665eed`.
All three admission schedules reached the pre-insert barrier twice. The
overlap returned 204 and 409. Seven moves generated 14 new provider
operations and 19 customer notifications. In the previous-transfer
schedule the protected move retained harbor through the policy switch.
The following return move selected delta.

All five withdrawals passed. The interrupted undo returned 202 twice
and finished Cancelled after replacement. Both late withdrawals returned
409 twice. The inherited nine transfers, 19 previews and seven customer
delivery schedules passed on separate restores. Only Cohesive ran again.

## Change scope

Git counts 13 C# lines added and 13 removed relative to the earlier SDK replay.
The benefit is one rule for both execution paths. Relative to the original
C7 Cohesive reference the application adds 33 and removes 62 C# lines.
The SDK routing change adds 219 and removes 5 production lines.
A separate withdrawal fix adds 28 and removes 5. Counts exclude
documentation, tests, package references and lock files. No author sessions ran.

## Reproduction

Use the [C3 feed procedure](../../../../../replay/README.md) with revision
`aa665eed1e1fe60058a2d9f128040c5318595b11` and package version
`0.1.0-eval.aa665eed`. The [manifest](dependency-manifest.json) records the
23 package hashes. From the admission directory, use the same C3 publication
grade and C6 Cohesive grade as the previous replay and a fresh output directory.

```sh
python3.11 replay_exclusive.py "$c3_publication" "$c6_cohesive" "$feed" "$out" --reaction
python3.11 -m unittest test_admission test_admission_evidence test_exclusive
```
