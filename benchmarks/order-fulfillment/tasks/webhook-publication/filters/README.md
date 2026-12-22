# W8 · Shipment progress and completion

The [contract](task.md), [independent checks](qualify_filters.py) and [oracle tests](test_filters.py)
were frozen at `c20761520` before the SDK and application changes. Each unchanged
W7 application sent an excluded shipment in both schedules.

The decisive case is a held order with two shipments. The first leaves one unit,
the second leaves zero. Neither receiver is running until the sender has been
killed and both shipments are committed. A reader using the latest order would
see zero for both. The grader reconstructs the expected facts from the commands
and checks the signed requests at the receivers. An unfiltered witness supplies
the event IDs for checking excluded histories and manual redelivery.

| Schedule | A receives v1 | B receives v2 | Targeted redelivery |
| --- | --- | --- | --- |
| A wants progress | First, cancellation | First, last, single | A, first |
| B wants completion | First, last, single, cancellation | Last, single | B, last |

The single shipment closes a separate order in one step. Only A has a cancellation
grant. The W8 setting can narrow shipment delivery and leaves cancellation alone.

## Where the choice is made

| Application | Production LOC | Change | Selection |
| --- | ---: | ---: | --- |
| [Conventional C#](conventional.patch) | 907 → 917 | +10 | The transaction selects recipients from the updated balance before inserting the outbox row. |
| [Cohesive](cohesive.patch) | 1,013 → 1,024 | +11 | The app binds a typed predicate. The subscriber evaluates the committed event before projecting either wire format. |
| [Alchemy](alchemy.patch) | 670 → 675 | +5 | The publisher selects the initial audience from each pending notice's retained balance and resumes outstanding recipients after acknowledgements. |

The Cohesive declaration keeps the existing permission check and topic binding.
It chooses the predicate once for each subscriber.

```csharp
shipments = subscriber.ShipmentFilter switch
{
    "partial" => shipments.Where(fact => fact.Remaining > 0),
    "final" => shipments.Where(fact => fact.Remaining == 0),
    _ => shipments
};
```

The SDK lowers predicates to a portable expression. It checks matching event
contracts and payloads before evaluating them, advances past excluded events
without creating delivery history and pins the predicate fingerprint to the
consumer. Removing or changing a filter on an existing cursor fails registration.
An unfiltered consumer keeps its old identity. Changing the policy in place
and migrating a live cursor are outside W8.

The [application measurements](complexity.csv) use the [W2 method](../subscriptions/README.md#application-complexity).
The SDK added 56 production lines across four files, counted separately.
These developer references measure the implementation changes. There were no
fresh author sessions or token measurements.

## Verification

The [evidence](results.json) includes both schedules on the prepared and
independently rebuilt applications, the W7 baselines and inherited W1–W7 checks.
The receivers verify exact payloads, event identity, signatures and ordering.
A selected manual resend preserves bytes and adds one attempt with no second
customer effect. Excluded pairs have no observed sends and return 404 for
history and redelivery. While a receiver is offline its failed connections are
not observable at the receiver. The grader also checks the sender's history.

Each [planted defect](check_filters.py) must fail its specific observation.

| Defect | Expected failure |
| --- | --- |
| Conventional uses the balance before shipping | `filter/a/last` |
| Cohesive accepts every nonnegative balance as final | `filter/b/first` |
| Alchemy uses the current order on recovery | `filter/b/first` |

The SDK passed 424 selected tests including live PostgreSQL. All 19 webhook
grader tests and five native Alchemy tests passed. Each reference also passed
310 inherited lifecycle checks, rollback and lost-reply recovery, all four
subscription schedules, key rotation, outages, ordering, targeted redelivery
and the mixed-version checks.

## Reproduction

Follow the [W7 setup](../versions/README.md#reproduction). Keep `parents` for
the W2 checkpoints and `out` for the W7 applications. Use the recorded local W8
NuGet feed as `feed`. The [W3 packaging command](../signing/README.md#reproduction)
used revision `f08e300713a8f1b71fb3916b1d41d4d7bfe27a5b` and version
`0.1.0-eval.f08e3007` for W8. A repack can change archive bytes. Preparation
verifies the manifest and the exact W7 source before applying each patch.

```sh
f="$w/filters"
next="$scratch/w8"
mkdir -p "$next"
python3.11 "$f/test_filters.py"
python3.11 "$f/prepare_filters.py" cohesive "$out/cohesive" "$next/cohesive" --feed "$feed"
for arm in conventional alchemy; do
  python3.11 "$f/prepare_filters.py" "$arm" "$out/$arm" "$next/$arm"
done
for arm in conventional cohesive alchemy; do
  python3.11 "$f/qualify_filters.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm.json"
  python3.11 "$w/versions/qualify_versions.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w7.json"
  python3.11 "$w/redelivery/qualify_redelivery.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w6.json"
  python3.11 "$w/ordering/qualify_ordering.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w5.json"
  python3.11 "$w/isolation/qualify_isolation.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w4.json"
  python3.11 "$w/signing/qualify_signing.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w3.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w2.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w1.json"
done
python3.11 "$w/signing/check_configuration.py" "$parents" "$next"
python3.11 "$f/check_filters.py" "$parents" "$next" "$next/controls"
```

To repeat W8, rebuild under a fresh directory and rerun the filter grader.
For the negative baseline, grade each W7 tree directly with that same grader.
