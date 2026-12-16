# Extend a packed order

[Task](task.md) · [Frozen plan](freeze.json) · [Trial results](../../campaigns/pack-extension-01/README.md) · [SDK freeze #296](https://github.com/cohesivesystems/cohesive-evals/issues/296) · [Comparison #297](https://github.com/cohesivesystems/cohesive-evals/issues/297)

One change spans HTTP admission, reservation cardinality, inventory, order state and recovery. Each participant starts from a fresh application and inherited database. The command fills a pack to five. Repeating the command after a restart must show current stock without consuming it again.

## Controls and scoring

The shared task receives one stack-specific paragraph in [panel.py](panel.py). General runtime instructions still vary by language. The simulated warehouse header exercises application policy in a local fixture. It assumes a trusted gateway.

Each starter must build offline, expose the seeded reads and return 404 for the missing command. The [positive control](reference.py) substitutes a locked PostgreSQL transaction for the new POST while using real starter reads, shipment and restart. This checks fixture consistency and the evaluator's expected outcomes. A submitted solution must instead implement the HTTP route itself.

[Checks](checks.py) run on reconstructed submissions after two migration invocations. The first failed observation stops the schedule. The checks include competing orders for one SKU, concurrent retries, a deferred inventory trigger with a sequence proving the attempted write, rollback, restart, fresh replay and shipping. Overlapping clients sample contention without guaranteeing a particular database interleaving. Business snapshots cover the three warehouse tables. Native event history needs separate review.

Keep controller stop, build, migration, startup, behavioral assertions and test execution distinct. The participant test command runs on its own restore. It can pass unchanged starter tests. A capped session's saved edits remain gradeable. The meter can cross the cap on the last reported update.

## Running locally

From repository root with Python 3.13, run the contract tests without model access.

```sh
export PYTHONPATH="$PWD:benchmarks/order-fulfillment/tasks/driver:benchmarks/sdk-discovery"
task=benchmarks/order-fulfillment/tasks/pack-extension
python3.13 -m unittest discover -s "$task"
```

Replay needs private staged transfer-01, transfer-03, atomic-279 and atomic-289-tools inputs under .benchmark-runs, the pinned Docker images and the matching PACK_EXEC_SERVER executable. The repository contains fingerprints only. Use a disposable checkout for a new freeze. Fresh PostgreSQL archives can differ byte-for-byte. The pin step writes a new plan.

```sh
set -e
for step in freeze prepare control pin; do
    python3.13 "$task/panel.py" "$step"
done
# Only this step starts paid author sessions.
python3.13 "$task/panel.py" run
python3.13 "$task/panel.py" grade
python3.13 "$task/panel.py" report
```

The grader can also follow the runner concurrently. It waits for all 20 checkpoints. Reusing a completed slot skips authoring. Inspect a partial session before restarting. Keep transcripts, database archives and submitted source private.
