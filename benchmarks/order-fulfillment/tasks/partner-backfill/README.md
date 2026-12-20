# I3 · Backfill during live amendments

[Product request](task.md) · [I2 parent](../partner-updates/README.md) · [Source](backlog.py) · [Independent checks](backfill_checks.py) · [Qualification](qualify_backfill.py)

An operator needs to see a live quantity edit while the archive request
is still outstanding. Checking only the final state would let a sequential
import pass. The fixture serves both paths concurrently. The grader releases
each response from outside the application and observes the warehouse before
opening the next gate.

## Schedule

The I2 binary accepts two orders for different partners with the same external
ID. Stop it and restore its database independently for each upgraded build.
All quantities below refer to partner A's order 17. Partner B's order stays
at two units.

| Point | Source action | Revision | Units | Available |
|---|---|---:|---:|---:|
| Before upgrade | A and B each reserve two | 1 | 2 | 3 |
| Archive begins | Import 18 and 19, hold the next HTTP response open | 1 | 2 | 1 |
| Live increase | Reserve the last unit | 2 | 3 | 0 |
| Live decrease | Release two while the archive is still blocked | 3 | 1 | 2 |
| Late archive page | Deliver revision 2, pause before the tail | 3 | 1 | 2 |
| Archive ends | Import 20 and reach the first empty archive page | 3 | 1 | 1 |

The live feed starts idle. Each edit must reach the warehouse before the
grader releases the delayed copy. The I2 oracle checks origin, shipping,
reservations, history, stock and correlated audit entries at each boundary.
The original push still replays at zero stock. Across the stale page, the
grader compares row contents and PostgreSQL row versions for orders,
reservations and inventory. At the end it requires the fifth order and its
stock debit, unchanged earlier histories and three more live idle polls
without another archive request.

The two live edits are sequential. This schedule tests overlapping retrieval
and stale publication. It does not test simultaneous writes, restart, durable
checkpoints or throughput.

## Implementation

- [Conventional](conventional/PartnerFeed.cs) registers a live timer and a
  finite archive worker. Each uses a separate [source](conventional/PartnerSource.cs)
  with its own cursor. The same Npgsql transaction applies each record.
- [Cohesive](cohesive/PartnerFeed.cs) binds one page contract to the existing
  atomic Process. The SDK supplies the live timer and the finite worker.
  Each consumer has a separate ledger address and in-memory ledger.

The [initial version](https://github.com/cohesivesystems/cohesive-evals/blob/ca8cbc84808634a8e7039852146cac7b865da715/benchmarks/order-fulfillment/tasks/partner-backfill/cohesive/PartnerFeed.cs)
ran an application worker until `PollAsync` returned zero. With
[SDK #1196](https://github.com/cohesivesystems/cohesive/pull/1196) the app
declares both policies after binding the source once.

```csharp
orders.Live("/orders", every: TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")));
if (feed["ArchivePath"] is { } archive)
    orders.Backfill(archive, until: CursorEnd.EmptyPage, flow: "orders-archive");
```

An empty page repeating the requested cursor means idle for live polling
and exhaustion for this archive. The terminal checkpoint is scoped to the
archive. The SDK also supports empty pages that advance and a null-token
end rule. Those cases have SDK tests outside this fixed partner schedule.

## Qualification

[Conventional evidence](conventional-results.json) and [Cohesive evidence](cohesive-results.json)
show the same ordered page events. The [runner](qualify_backfill.py) omits
variable counts of repeated live idle polls after checking them. Both
applications also passed the unchanged I2 and I1 suites, 12 attribution
checkpoints, 15 history checkpoints and 310 cancellation observations.

| Deliberate defect | Required failure in each reference |
|---|---|
| Disable live polling during import | `increase/live` |
| Promote a stale archive revision above the current one | `stale/no-writes` |
| Replace the last order with an already imported copy | `tail/effects` |
| Request another page after the archive ends | `archive/finite` |

The [HTTP fault handler](controls/ArchiveFault.cs) compiles only into the two
variants that promote a stale archive revision or repeat the terminal GET.
It gives both applications the same faults without modifying the provider
or SDK. The [prior run](https://github.com/cohesivesystems/cohesive-evals/tree/ca8cbc84808634a8e7039852146cac7b865da715/benchmarks/order-fulfillment/tasks/partner-backfill)
planted those faults in application code. The expected labels are unchanged.

The first Cohesive extra-request control consumed the response stream and
failed during setup. We discarded that run, restored the response body in
the handler and reran both suites from fresh databases.

A build failure, unresponsive application or different failing assertion
earns no credit. The harness observes the end of the import for three more
live polls. These are reference qualifications, with no author sessions.

## Reproduce

[Qualify I2](../partner-updates/README.md#reproduce) first. Keep the repository
root, environment and scratch directories from that run. Use fresh outputs.

```sh
gh release download eval-sdk-43b5bcf8 --repo cohesivesystems/cohesive --dir "$scratch/backfill-sdk"
PYTHONPATH="$PWD" python3.11 -m unittest discover -s "$tasks/partner-backfill"
python3.11 "$tasks/partner-backfill/qualify_backfill.py" \
    "$scratch/update-conventional" "$scratch/conventional" "$scratch/backfill-conventional"
python3.11 "$tasks/partner-backfill/qualify_backfill.py" \
    "$scratch/update-cohesive" "$scratch/postgres" "$scratch/backfill-cohesive" --sdk "$scratch/backfill-sdk"
```

Source, oracle and package pins are checked separately from the locally
generated database dump hashes. The provider and grader remain outside
the candidate container.
