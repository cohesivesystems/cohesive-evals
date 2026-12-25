# I4 · Resume a partner import

[Request](task.md) · [I3 parent](../partner-backfill/README.md) · [Crash checks](recovery_checks.py) · [Runner](qualify_recovery.py)

The existing partner has no ACK endpoint. Requesting the next opaque cursor
acknowledges the preceding page. The fixture observes those GETs independently
of the destination. The application can receive a record twice. Its business
effect must occur once.

## Recovery schedule

The I3 binary creates two orders with colliding partner-local IDs. Restore
the resulting database for each I4 variant. Keep the same database and the
[unchanged I3 partner](../partner-backfill/backlog.py) across all four host
lifetimes. Indices below refer to each feed's own cursor sequence. Live 1 and
archive 1 have different wire values.

| Stop | Independent witness | Required recovery |
|---|---|---|
| Midway through archive page 0 | Order 18 committed. Order 19 reached its deferred reservation trigger. No request for archive 1. | Fetch archive 0 again. Preserve the ID and PostgreSQL row version of 18. Finish 19 and request archive 1. |
| Live edit committed | Archive 1 is blocked. The first live edit was acknowledged. The second edit and its stock return are visible, with the checkpoint transaction still open. No request for live 2. | Restart at live 1 and archive 1. Replay the edit without writing order, reservation or inventory rows. Ignore the delayed older revision. Import the tail. |
| Archive exhausted | The provider returned the empty final page and saw at least three more live polls. | Restart at live 2 and observe at least three polls with zero archive requests or business writes. Check the push receipt and conflict again. |

The grader uses SIGKILL. At the first two stops it also terminates the single
PostgreSQL backend holding the test lock to guarantee the interrupted commit
rolls back. Killing a client alone can leave COMMIT running. The only adapter
for the second barrier is the progress table name. No cursor column supplies
an expected value. A missed barrier, failed build or unavailable host earns
no defect credit. Source waits use the I3 deadlines, and each commit witness
has 15 seconds.

## What changed

- [Conventional](conventional/PartnerSource.cs) loads a PostgreSQL row per
  partner and stream. The existing workers call the same order transaction
  and save the cursor after every successful page. Completion is a flag.
- [Cohesive](cohesive/binding.patch) migrates the PostgreSQL log and replaces
  the in-memory ledger factory. The page contract, execution policies,
  publication mapping and atomic order Process are unchanged.

[SDK #1202](https://github.com/cohesivesystems/cohesive/pull/1202) adds the
PostgreSQL implementation to [#1196](https://github.com/cohesivesystems/cohesive/pull/1196).
The SDK reuses the ledger reducer. Each immutable advancement records both
the checkpoint and the original receipt. The latest revision is the head.
The prior SQLite work store persists work evidence separately. It does not
implement the cursor ledger.

Both designs commit records before page progress. Each depends on the
existing partner revision check. This task assumes one active owner, a
surviving primary database and stable source configuration. It does not test
failover, an independent ACK API, token expiry, throughput or log retention
costs.

## Qualification

[Conventional evidence](conventional-results.json) and [Cohesive evidence](cohesive-results.json)
agree on all three interruptions and all four control labels. Each unchanged
I4 binary also passed the I3 interleaving, four I2 checkpoints, I1 intake,
attribution, history and 310 cancellation observations on independent
restores. Nine local grader and fixture tests passed across I2–I4.
These are reference results. There were no authoring sessions.

## Controls

| Deliberate defect | Required assertion |
|---|---|
| [Prefetch the next live page](controls/Prefetch.cs) before applying the current one | `committed/ack` |
| Lose live identity on restart | `resume/live` |
| Lose archive identity on restart | `resume/archive` |
| Remove the completion marker on startup | `complete/archive` |

An initial conventional development run failed the retained I3 identity
check because the I4 grader shared a mutable ID map across independent
restores. The corrected grader copies the map. Both arms use fresh runs
with the same four controls. No historical grades change.

## Reproduce

[Qualify I3](../partner-backfill/README.md#reproduce) first. Keep its
environment and scratch directory. From the repository root run the following
with fresh output paths.

```sh
gh release download eval-sdk-121e455b --repo cohesivesystems/cohesive --dir "$scratch/recovery-sdk"
PYTHONPATH="$PWD" python3.11 -m unittest discover -s "$tasks/partner-recovery"
python3.11 "$tasks/partner-recovery/qualify_recovery.py" \
    "$scratch/backfill-conventional" "$scratch/conventional" "$scratch/recovery-conventional"
python3.11 "$tasks/partner-recovery/qualify_recovery.py" \
    "$scratch/backfill-cohesive" "$scratch/postgres" "$scratch/recovery-cohesive" --sdk "$scratch/recovery-sdk"
```
