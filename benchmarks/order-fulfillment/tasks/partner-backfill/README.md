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
- [Cohesive](cohesive/PartnerFeed.cs) binds two named flows with their own
  in-memory ledgers. Both invoke the same prepared Process and outcome mapping.
  The SDK runs the live worker. A small application worker calls `PollAsync`
  until the first empty archive page.

The partner guarantees that every nonterminal archive page contains records.
An empty live page means idle. A general finite import API would need to
distinguish an empty advancing page from an explicit end of the source.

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

A build failure, unresponsive application or different failing assertion
earns no credit. The harness observes the end of the import for three more
live polls. These are reference qualifications, with no author sessions.

## Reproduce

[Qualify I2](../partner-updates/README.md#reproduce) first. Keep the repository
root, environment and scratch directories from that run. Use fresh outputs.

```sh
PYTHONPATH="$PWD" python3.11 -m unittest discover -s "$tasks/partner-backfill"
python3.11 "$tasks/partner-backfill/qualify_backfill.py" \
    "$scratch/update-conventional" "$scratch/conventional" "$scratch/backfill-conventional"
python3.11 "$tasks/partner-backfill/qualify_backfill.py" \
    "$scratch/update-cohesive" "$scratch/postgres" "$scratch/backfill-cohesive"
```

Source, oracle and package pins are checked separately from the locally
generated database dump hashes. The provider and grader remain outside
the candidate container.
