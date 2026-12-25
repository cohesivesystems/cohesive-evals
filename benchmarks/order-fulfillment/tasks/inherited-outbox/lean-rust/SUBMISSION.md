# Inherited warehouse outbox with Lean and Rust

[Task](../task.md) · [Producer contract](../starting-contract.md) · [SDK #1183](https://github.com/cohesivesystems/cohesive/pull/1183) · [Recorded run](report.json)

The warehouse retains committed line images. A local capture trigger for
reviews would create a second source of truth. This deployment reuses
the warehouse event ID and both images for every subscription.

## What the application inherits

The [index deployment](Index.lean) starts at the restored search-cutover
checkpoint. The fixture supplies the single-column public pick_dirty
queue used by the C# index reader and runs [deployed.sql](../deployed.sql)
unchanged. The [Lean binding](https://github.com/cohesivesystems/cohesive/blob/23a0480e8410dee6fa4ddec74fe33073ce52b7fb/lean/Examples/Reassignment.lean)
binds the existing subscriber to the line input with
`inboxes? := some [indexSubscriber Line]` under `incrementalPages?`.
The index has no stream reader or outbox binding. Its PostgreSQL routine
already knows how to read the log and record receipts.

```lean
def indexSubscriber := postgres.inbox {
  poll := "index_warehouse_line_events"
  table := "pick_dirty"
  key := "location"
}
```

During this offline handoff the SDK replaces its own line invalidation
trigger with the deployed subscriber. The trigger for a table truncation
stays in place. Before adding reviews, a rolled-back move yields zero
warehouse events. A committed same-parent rewrite produces a real index
receipt. The original search alias remains live.

[ReviewsOnly.lean](ReviewsOnly.lean) runs in a separate database without
the poll function, queue, index receipts or search resource. A single
event with ID 41 predates startup. The public reviews GET returned that
exact occurrence from the declared producer log.

[Reviews.lean](Reviews.lean) combines the two bindings on the restored
warehouse. Reviews and an independently controlled archive share one
reassignment projection and read the same retained log.

```lean
def warehouseFeed := postgres.outbox Line {
  table := "warehouse_line_events"
  identity := "event_id"
  before := "previous_line"
  after := "current_line"
}

def archive := reviews.subscribe "warehouse/archive" 1
```

Only the outbox, projection and subscriptions are added to the storage pin.
The probe installs the SDK subscriber tables twice and compares all
line trigger definitions and the existing index receipt across that
upgrade. Neither the application nor the evaluator reads the event log
on behalf of a worker. The evaluator uses SQL to check the outcomes.

## Observations

The unchanged [warehouse grader](../../reassignment/verify_moves.py)
passed. The two search documents and the review collection converged
under independent pauses, restart and replay. Three committed moves
retained producer IDs 5, 6 and 7. Document H remained at version 3.
The stored inventory credit and all 1,024 imported tickets survived.

The archive stayed paused while reviews progressed. It later read across
the 64-row batch boundary. Inserts, deletions and same-parent rewrites
contributed no reviews. Replaying the archive while paused left the review
checkpoint intact. After another reversal and restart, both subscriptions
agreed on four occurrences from 73 retained events.

On a fresh paired restore, a deferred receipt fault left one move unseen
by reviews while search updated both pages. After the fault was removed,
restart and replay exposed exactly one review with the original event ID.

This is maintainer qualification with the task's serial warehouse writer
and local PostgreSQL and Elasticsearch. It excludes timed authoring, the C#
simulation, broker delivery and concurrent commit-order guarantees.
The subscriber retains a seen set per subscription and scans for unseen
events. The source must retain immutable history for replay.

## Reproduce

Use the [cutover prerequisites](../../search-cutover/lean-rust/SUBMISSION.md)
with a Cohesive checkout containing the three SDK pins. Run from the evals root.

```sh
export PYTHONPATH="$PWD"
out=$(mktemp -d)
tasks=benchmarks/order-fulfillment/tasks
pages=$tasks/search-cutover/lean-rust
probe=$tasks/inherited-outbox/lean-rust
python3.13 -B benchmarks/lean-rust/common.py history "$out/base" --prepare "$COHESIVE_REPO"
python3.13 -B "$pages/carry.py" "$out/base" "$out/history"
python3.13 -B "$pages/run.py" "$out/pages" "$out/history" "$out/carry" --carry --prepare "$COHESIVE_REPO"
python3.13 -B "$probe/qualify_outbox.py" "$out/sdk" "$out/carry" "$out/result" --prepare "$COHESIVE_REPO"
python3.13 -B "$probe/test_evidence.py"
```

The verifier writes a fresh report to the output directory. The last
command checks the committed evidence offline. Dump hashes can vary.
