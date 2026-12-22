# P5 · Compare concurrent provider quotes

[Product request](task.md) · [SDK audit](SDK-AUDIT.md) · [Independent grader](verify_quotes.py) · [P4 predecessor](../fallback/README.md) · [Provider routing](https://github.com/cohesivesystems/cohesive-evals/issues/404)

All three references chose the same providers for nine new orders. The
[conventional](conventional-results.json), [Alchemy](alchemy-results.json)
and [Cohesive](cohesive-results.json) reports each cover six live schedules
on separate restores of the same arm's handoff. These are development
references. They establish feasibility and expose who maintains each rule.
They give no estimate of author success, effort or relative speed.

## What the grader observed

The task, independent schedule, provider and control were committed at
`fa2e8f00e` before the references. The three unchanged P4 applications all
committed a third North reservation instead of leaving North at two.
In that case North was preferred and offered 50 cents, while South offered
20 cents. The control requires this particular ledger difference.

| Case | Expected observation |
|---|---|
| Price and reverse | South wins whether its 20-cent response arrives first or last among the two leading candidates. |
| Preferred tie | West wins a three-way tie despite replying last. |
| Warehouse tie | North beats a faster equally priced South. |
| Deadline | South wins. West's 1-cent offer arrives after 1.8 seconds. |
| Invalid | West wins after a mismatched order ID and zero price. |
| Eligibility | West lacks the required service and receives no quote request. |
| No valid offers | The accepted order ends declined without a reservation lookup or submission. |
| Recovery | West refuses at 10 cents. South commits at 40 cents and loses the reply. Kill the app, change offers and policy, take West offline, recover by lookup at South and release there. |

The three private ledgers count 9 North, 9 South and 7 West estimates per
reference. They also record lookup and submission attempts, separate from
deduplicated commitments. The grader requires overlapping requests and
checks every wire body. The task specifies a 650 ms deadline. The live
probe accepts a first lookup from 530 ms to under 1,200 ms after the earliest observed quote
arrival to tolerate scheduling and network delays. It detects early selection
and waiting for the straggler, without establishing an exact millisecond cutoff.

Each candidate also runs the original-provider outage, P4 refusal and
ambiguous-outcome cases, P3 eligibility, P2 preferences, and compensation
including P1 and eight cancellation races. Results preserve the actual race
outcomes. Cancellation won eight of eight races in each C# reference and
one of eight in Alchemy. These races exercise legal interleavings without
guaranteeing both orderings in each run. The separate lost-reply cases force
cancellation after commitment.

## Who owns the work

| Responsibility | [Conventional C#](conventional.patch) | [Alchemy](alchemy.patch) | [Cohesive](cohesive.patch) |
|---|---|---|---|
| Pin eligible providers | Insert first provider, remaining accounts and quote flag | Record the plan in Requested | Select with the existing policy and call PinForQuotes |
| Compare offers | Task.WhenAll, linked timeout and stable LINQ ordering | Inventory operation, Promise.all, shared abort signal and stable sort | Declare a single-attempt quotation, account bindings, window and valid cost projection |
| Commit selection | Conditional SQL update of the pending row | Choose checks the subset and records Ranked once | Delivery commits positional prices under its existing version fence |
| Resume after refusal | Advance the stored array conditionally | Evolve Refused and read the aggregate again | The existing fallback Process advances only on a verified keyed refusal |
| Upgrade | Backfill previous alternate into the remaining array | Preserve old event shapes and read old alternates | Unquoted identities bypass the round. Reuse the P4 delivery progress column. |

The [SDK change](https://github.com/cohesivesystems/cohesive/pull/1266)
keeps observations outside the database transaction. A crash before selection
can repeat the read-only round. The application still declares trusted rollout,
provider accounts, request/response types, price units, correlation, and how
empty or exhausted offers settle the reservation. The SDK handles concurrent
collection, sorting, checkpointing and resumption. The quote round is a
bounded in-memory step. Only subsequent delivery uses the fallback Process.
The references retain enough information for execution. They do not promise
a permanent price history or a spending limit.

During development Alchemy's compiler caught a command declared before its
rejection. Its existing story then caught extra fields on an old intent.
The final implementation preserves absent fields and adds a story for
invalid rankings, early confirmation and a competing second choice.

## Additional Cohesive checks

[Offline evidence](inspection.json) is separate from the common grade.
The receipt probe drives the registered transitions with each of the three
possible winners, including cancellation and a wrong return key.
[Simulation and Assurance](simulation/Program.cs) use the application's
PartnerInventory declaration and SDK from the release commit with synthetic
bindings. Six arrival orders times three price tables yield 18 schedules.
The first two providers refuse, the third confirms and the bindings are
rebuilt from progress between steps. A planted premature lookup violates
the claim. This checks ordering across the modeled actions. Deadline timing
and database recovery are covered by the live fixture.

## Reproduce

Use the [P4 outputs](../fallback/README.md#reproduce) and the
[durable Cohesive upgrade](../fallback/durable/README.md#reproduce).
Use Bash, Python 3.11, Docker and .NET 10. Start in the evaluation repository
root. Set `sdk` to a clean Cohesive checkout of `d96218bb75dccef2bf1fa3f3a078fd07235b2208`
for the extra Simulation and Assurance source projects. The live Cohesive
application uses the [evaluation packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-d96218bb).

```bash
set -e
export PYTHONPATH="$PWD"
p=benchmarks/order-fulfillment/tasks/provider-routing
q="$p/quotes"
feed="$scratch/d96218bb"
gh release download eval-sdk-d96218bb --repo cohesivesystems/cohesive --dir "$feed"
for arm in conventional cohesive alchemy; do
  handoff="$scratch/p1-$arm"
  parent="$scratch/p4-$arm/work"
  args=()
  if [ "$arm" = alchemy ]; then handoff="$temp/run/routing"; fi
  if [ "$arm" = cohesive ]; then
    parent="$scratch/durable/work"
    args=(--feed "$feed")
  fi
  control="$scratch/p5-control-$arm.json"
  python3.11 "$q/control.py" "$arm" "$parent" "$handoff" "$control"
  python3.11 "$q/qualify_quotes.py" "$arm" "$parent" "$handoff" "$scratch/p5-$arm" "$control" "${args[@]}"
done
python3.11 "$q/inspect_quotes.py" "$scratch/p5-cohesive" "$sdk" "$scratch/p5-inspection.json"
python3.11 -m unittest discover -s "$p"
```

Use fresh output directories. The unit tests check the committed evidence.
Retry counts and race outcomes can vary on fresh restores.
