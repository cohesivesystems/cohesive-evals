# C4 · Version warehouse notifications at commit boundaries

[Application diff](policy.patch) · [Replay](replay_policy.py) · [Receiver evidence](results.json) · [Evidence tests](test_policy.py)

The [original C4 implementation](../cohesive.patch) stored snapshots of
subscription settings, hashed each set into a new event identity and started
workers for all retained editions. This replay starts from that sealed source
and upgrades Cohesive to `0.1.0-eval.766bfb77`. Conventional C# and Alchemy
use their original patches and packages.

## Qualification

All three fresh reference runs passed seven delivery scenarios, 19 inherited
forecasts and the 19 forged-hint repeats. Each receiver saw 13 attempts for
12 logical deliveries. Only zone retried after losing a reply. Its original
identity and payload survived the policy change. Acknowledged peers received
no duplicate. Owner-only changes and the forced rollback produced no delivery.
Traffic matched the original on both sides of each restart. The two planted
controls failed at `abort/silent` and `r9-base/restart/stable` as intended.

## What the application owns

The planner chooses enabled recipients and expresses the partner, origin and
destination predicates once. Each recipient has a stable name and URL.

```csharp
var moves = intake.AssignmentChange;
Notifications = new("warehouse-moves", moves.Event, policy.Subscribers
    .Where(s => s.Enabled)
    .Select(s => (Filter(moves.Subscribe(s.Id), s),
        new Uri(policy.BaseUrl, "moves/" + Uri.EscapeDataString(s.Id)))));
```

Preview calls `Notifications.Recipients(proposal)`. The actual move still runs
the assignment transition in its original atomic Process. Startup registers
one policy with the prepared outbox and the stable customer projection.

```csharp
builder.Services.AddPostgresWebhookPolicy(planner.Notifications,
    sp => ((FulfillmentBackend)sp.GetRequiredService<IFulfillmentBackend>()).Moves,
    (eventId, fact) => new { eventId, fact.OrderId, fact.Partner, fact.From, fact.To });
```

The application patch adds 19 lines and removes 60 across five files, including
the deletion of `MoveSubscriptions.cs`. The SDK commit adds 292 implementation lines and removes 27, plus 150 test
lines and 37 documentation lines.
No author sessions or performance measurements were performed.

## What the SDK owns

Each activation uses the existing outbox append lock to separate commits under
the old rules from those under the new ones. A restart with unchanged rules
reuses the current revision. One reader resolves each committed fact against
its original rules and checkpoints each recipient and order independently.
A failed recipient can retry with the original emission ID while acknowledged
peers stay quiet. The SDK discards a superseded configuration after the reader
has cleared every commit through its upper bound. An empty policy drains prior
work without creating new obligations.

C4 observes customer traffic. SDK tests separately inspect the retained
intervals, including a changed URL, retirement, reactivation and an empty set.
This is a fresh replay from C3. It does not migrate in-flight deliveries
from the old application-owned table. The first policy activation starts at
the current head. The projection must stay deterministic across deployments.
The checks cover a single active policy owner and at-least-once delivery.

## Reproduce

Use the [original C4 inputs](../README.md) and the unpacked SDK feed including
`dependency-manifest.json`. Each output path must be new. The replay verifies the
C3 source and both database hashes, reconstructs original C4 and checks its
source digest before updating packages and applying the application patch.

```sh
python3.11 replay_policy.py "$publication" "$feed" "$out/cohesive"
python3.11 ../qualify_c4.py conventional "$conv" "$out/conventional"
python3.11 ../qualify_c4.py alchemy "$alc" "$out/alchemy"
python3.11 ../check_faults.py "$conv" "$out/controls"
python3.11 -m unittest discover -s .
```

Each reference produces a separate `result.json`. The recorded evidence groups
these by arm under `references` and includes the control observations under
`controls`. The evidence tests apply the original receiver assertions to the
new observations and compare traffic on both sides of each restart. Peer order
and the actual event IDs can vary between independent runs.
