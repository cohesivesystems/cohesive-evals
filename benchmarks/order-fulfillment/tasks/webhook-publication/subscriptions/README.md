# W2 · Event choices for two customers

[Contract](task.md) · [Verification](qualify_subscriptions.py) · [Evidence](results.json) · [W1](../README.md)

This development replay starts from the three W1 sources at `291d07b22`. The [preparation step](../prepare_webhooks.py) verifies the source digest of each predecessor before applying the W2 overlay. W1 remains on [10b9304c](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-10b9304c). After checking that source, the Cohesive overlay upgrades to [823be116](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-823be116). Each schedule restores its arm's original remainder database. This measures fixed subscriptions on a clean branch. It does not exercise an in-place change to a live customer's permissions or subscriptions.

All three references passed the four W2 schedules. Each recorded eight distinct customer commits, with no unauthorized attempts or activity on the final restart. Cohesive and Alchemy each made 16 attempts. Conventional C# made 17, including one extra attempt at customer A in the split-choice schedule. The receiver deduplicated that retry. Each also passed the W1 rollback and lost-reply checks and all 310 inherited observations. All three defective variants failed at the intended assertions.

The independent checks and both comparison applications match the earlier run at `71c9cae32`. The Cohesive application changes only its cancellation command and endpoint, alongside its packages and lockfile. The new reader holds one PostgreSQL session per active subscription. Each customer and event pair has its own name and cursor. To replace an older reader, [drain it and verify its existing binding first](../README.md#upgrading-the-subscriber).

The additional Cohesive upgrade used the original W1 manual sender with an outstanding acknowledgement, then installed W2 under the single-customer configuration. The replacement recovered both events with their original IDs and payloads.

## What was tested

The [grader](qualify_subscriptions.py) enumerates expected recipients separately from the provisioned lists. A single customer preference cannot authorize a delivery. The two processes running the W1 receiver have separate ledgers. Every attempt must match its destination and public payload, including attempts before the sender is killed. Both recipients must see the same business event ID, each may commit it once, and a retry must retain the original ID.

| Schedule | A receives | B receives |
|---|---|---|
| Shared shipment | Shipment and draft cancellation | Shipment |
| Split choices | Shipment | Draft cancellation |
| Shared cancellation | Draft cancellation | Shipment and draft cancellation |
| Explicit empty list | Nothing | Nothing |

The task and initial checks were frozen in `c82465948`. The final pass also exercises the existing distinction between granting a release, returning the reserved balance and cancelling a draft. Only the last operation is a draft cancellation. A separate run with no W2 configuration exercises the original W1 delivery, rollback and five remainder schedules.

The [controls](check_controls.py) remove the authorization check in Cohesive, ignore the customer's request in conventional C# and assign different event IDs per recipient in Alchemy. A build failure, setup failure or unrelated assertion cannot qualify a control.

## Responsibility by implementation

| Application | Select and deliver | Remember acknowledgement |
|---|---|---|
| [Conventional](conventional.patch) | Store the selected customer IDs in the PostgreSQL outbox alongside the business update. Recheck each recipient before sending. | Remove each acknowledged ID and delete the last completed row. |
| [Cohesive](cohesive.patch) | Bind an SDK webhook for each allowed customer and event pair. Both commands write through the same command store. | The SDK maintains separate durable cursors per subscription and subject. |
| [Native Alchemy](alchemy.patch) | Evolve the aggregate's pending notices from Shipped and DraftCancelled. A policy invokes a typed external system that selects destinations. | Confirm the event in the aggregate after all its selected destinations acknowledge. One failed recipient can cause retries to healthy recipients. |

The two C# references share the [trusted configuration parser](Subscribers.cs). Alchemy uses Zod. Each application owns the decision to intersect grants and requests. The Cohesive model owns event contracts, atomic publication and subscription progress. Deployment must keep subscriber names stable. W2 does not promise isolated progress during a prolonged outage, which belongs to W4.

### Bodyless cancellation

At `71c9cae32` the handler created a `CancelDraft` DTO just to repeat the route ID. It assembled the operation context and retried write conflicts by hand. The new declaration uses `orders.Command<CancellationOutcome>` with an explicit ID. Its input is the same portable singleton as a parameterless transition. The change in input contract advances the command revision from 4 to 5. The event contract is unchanged. The upgrade test covers pending W1 shipments only and makes no claim about replay of revision 4 cancellation receipts.

```csharp
app.MapCommand("/orders/{id}/cancel", Prepare(domain.OrderTransitions.Cancel),
    _ => Guid.NewGuid().ToString("N"),
    (order, _) => TypedResults.Ok(new OrderSummary(order.Id, order.Status.ToString())),
    (id, outcome) => outcome switch
    {
        CancellationOutcome.AlreadyCancelled => TypedResults.Ok(new OrderSummary(id, "Cancelled")),
        CancellationOutcome.NotCancellable => TypedResults.Conflict(new ErrorResponse("OrderNotCancellable")),
        _ => Results.Problem()
    }, retryConflicts: 3);
```

Each HTTP request gets a fresh key. The binding retains it across internal retries. An already-cancelled order fails the domain guard before the event step and the endpoint maps that outcome to success. A second request exercises the guard even with a different key.

### Application complexity

[Measurements](complexity.csv) use each application's own W1 parent. The combined column starts one step earlier, at the repaired remainder checkpoint.

| Reference | W2 code lines added, net | W2 additional decisions | W2 cognitive increase | W2 files touched | Combined W1 + W2 net lines |
|---|---:|---:|---:|---:|---:|
| Conventional C# | 45 | 21 | 34 | 6 | 112 |
| Cohesive C# at `71c9cae32` | 55 | 21 | 33 | 4 | 85 |
| Cohesive C# with bodyless commands | 39 | 16 | 21 | 4 | 69 |
| Native Alchemy | 21 | 9 | 12 | 2 | 71 |

The endpoint change removes 16 net application lines, five decisions and 12 cognitive points. File count and peak nesting stay unchanged. The new SDK work adds 59 net code lines across four production files measured separately. Combined growth is close for Cohesive and Alchemy, whose starting applications contain 867 and 490 code lines respectively. Final application sizes are 936 and 561 lines.

The same development analyzer, `cohesive_evals/complexity.py` (SHA-256 `275c3008610605232874133a44373d426eced8c052034cc56b7f0d4506387e89`), measured both versions with `checkpoint(after, before)`. Inputs are the production sources under `src` excluding build directories. The TypeScript grammar also parses both JavaScript modules. Lines exclude comments and whitespace. Cognitive points count branch decisions with a nesting penalty and logical operators without a penalty. These are syntax measures. They omit complexity inside library calls and do not measure comprehension or model tokens. The SDK row compares only changed production C# files between `10b9304c` and `823be116`.

## Reproduction

Use the [W1 prerequisites](../README.md#reproduction) through the pair build and both SDK feed downloads. Keep the same `w` and `scratch` variables.

```sh
s="$w/subscriptions"
root="$scratch/w2"
gh release download eval-sdk-823be116 --repo cohesivesystems/cohesive --dir "$scratch/823be116"
python3.11 "$w/prepare_webhooks.py" conventional "$root/conventional" --pair "$scratch/pair" --subscriptions
python3.11 "$w/prepare_webhooks.py" cohesive "$root/cohesive" --pair "$scratch/pair" \
  --previous "$scratch/147e7120" --feed "$scratch/10b9304c" --subscriptions --subscription-feed "$scratch/823be116"
python3.11 "$w/prepare_webhooks.py" alchemy "$root/alchemy" --subscriptions
python3.11 "$s/test_subscriptions.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$s/qualify_subscriptions.py" "$arm" "$root/$arm" "$root/$arm/work" "$root/$arm.json"
  python3.11 "$w/verify.py" "$arm" "$root/$arm" "$root/$arm/work" "$root/$arm-inherited.json"
done
python3.11 "$s/check_controls.py" "$root" "$root/controls"
```

For the additional upgrade, prepare the manual application using the [W1 instructions](../README.md#reproduction), then run the same checker on the W2 replacement.

```sh
python3.11 "$w/verify.py" cohesive "$root/cohesive" "$root/cohesive/work" \
  "$root/upgrade.json" --upgrade-from "$scratch/manual/work"
```

An Alchemy archive built from scratch has fresh timestamps and generated event identities. Compare source digests and behavioral outcomes. Attempts and race winners can vary. These are developer references, with no authoring sessions, timing comparisons or exactly-once transport claim.
