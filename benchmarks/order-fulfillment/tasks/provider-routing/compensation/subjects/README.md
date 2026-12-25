# Return a view or accept a pending release from one command

[SDK change](https://github.com/cohesivesystems/cohesive/pull/1250) · [Binding diff](binding.patch) · [Results](results.json)

A shopper cancelling a draft can receive a completed order or an acknowledgement
while stock is being returned. The result of the existing atomic Process determines
which response is valid. The endpoint needs no second read to decide.

```csharp
var cancellation = Service.Define(new("orders/cancellation"), new("3"), CancelOrder.Provenance)
    .Subjects<CancelDecision>(new("fulfillment.write"), rules => rules
        .Ok(CancelDecision.Cancelled).Accepted(CancelDecision.Releasing)
        .NotFound(CancelDecision.Missing).Conflict(CancelDecision.Conflict, "OrderNotCancellable"),
        access: access)
    .Post("cancel", "/orders/{id}/cancel", CancelOrder, project: (_, id) =>
        Task.FromResult(SubjectResult<OrderSummary>.Ok(new(id, nameof(OrderStatus.Cancelled)))))
    .Build();
app.MapServices(cancellation, services, scope);
```

The view runs only for Cancelled. Releasing commits the local decision and
returns an empty 202. Both services now share the persistence registration,
the ownership policy and the default five-second transaction budget.
The cancellation service revision advances from 2 to 3. Its Process, release
transition, identity requirements, provider effects and database schema stay
unchanged. The [previous reference](../cohesive.patch) registered explicit
operation metadata, admission, row authorization and HTTP rules separately.
This replay changes one C# file (+13/−23 lines) plus the SDK feed and lock.

## Qualification

The same simplified source built with the previous SDK (62d776db) but failed
at registration because the Process could return both success kinds.
That is a setup control. The original hand-written mapping on that SDK passed
the external checks.

On the local evaluation packages built from ec0fd873, the [unchanged grader](../verify_compensation.py)
passed the full P1 schedule, both lost responses, two additional host kills,
provider reassignment, replay, a submitted-order refusal and eight races.
Two cancellations won before admission. The other six races plus two forced
returns produced seven North and one South release. Race counts describe
one schedule. The [offline probe](../Inspect.cs) passed for both accounts.

## Reproduction

Use the output of the [original qualification](../README.md) as the parent.
Place the 24 SDK packages and dependency-manifest.json in one feed directory.
The runner verifies the original application, handoff, grader inputs and package
hashes before restoring the updated lock in a fresh copy.

```sh
p=benchmarks/order-fulfillment/tasks/provider-routing
PYTHONPATH=. python3.11 "$p/compensation/subjects/qualify_subjects.py" \
  "$scratch/return-cohesive/work" "$feed" "$scratch/p1-cohesive" "$scratch/subjects"
PYTHONPATH=. python3.11 -m unittest discover -s "$p"
```

## Unchanged reference checks

[Fresh checks](rechecks.json) used the frozen conventional and Alchemy
applications. Both predecessor controls gave the expected 409. Conventional
passed. Alchemy accepted cancellation but no release request reached North
within the five-second observation period on the first run. A separate cold
restore of the identical application passed the same grader, including all
eight races. The initial miss remains unexplained. These checks leave the
original grades intact.
