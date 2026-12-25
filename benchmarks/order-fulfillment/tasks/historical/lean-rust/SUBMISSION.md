# Historical picking with Lean and Rust

[Task](../task.md) · [Entry](History.lean) · [Lean declaration](https://github.com/cohesivesystems/cohesive/blob/025771b88e5db79c1524ebe92953a357dc8ba1e1/lean/Examples/History.lean) · [Report](report.json)

A maintainer qualification using [SDK #1094](https://github.com/cohesivesystems/cohesive/pull/1094).
The generic Rust service runs the same [ranked query](../../ranked/lean-rust/SUBMISSION.md)
throughout. No warehouse-specific Rust handler or application SQL runs in the service.

## Run from the repository root

Use the [ranked prerequisites](../../ranked/lean-rust/SUBMISSION.md#reproduce-both-probes).
Set COHESIVE_REPO to a checkout containing the pinned SDK commit. Use a fresh
directory and the local Docker engine with the PostgreSQL 17.10 fixture image.

```sh
export PYTHONPATH="$PWD"
pilot=benchmarks/order-fulfillment/tasks/ranked/lean-rust
histdir=benchmarks/order-fulfillment/tasks/historical/lean-rust
out=$(mktemp -d)
python3.13 -B "$pilot/build.py" "$COHESIVE_REPO" "$out/sdk"
python3.13 -B "$histdir/run.py" "$out/sdk" "$out/history"
python3.13 -B relations/sequence/lean-rust/probe.py "$out/sdk" "$out/search.json"
python3.13 -B "$pilot/test_evidence.py"
python3.13 -B "$histdir/test_history.py"
```

The runner writes fresh observations to `history/report.json` and
`history/inherited/report.json` under the output directory. The tests check
the committed reports. Timings and executable hashes can vary between builds.

## Carry and migrate

[run.py](run.py) runs the complete ranked qualification, restores its final
120-order database and stages the original 1,024 history rows. The independent
fixture writes the corresponding existing orders offline. The prior host
returns 404 for the new control. Stop all hosts, install
[backfill.sql](https://github.com/cohesivesystems/cohesive/blob/025771b88e5db79c1524ebe92953a357dc8ba1e1/rust/src/host/postgres/backfill.sql)
and use the ranked migration helper to switch the exact storage pin to the
one from an empty History installation. Both steps run twice. The helper
rejects unexpected pins and pending invocations and compares entity rows,
receipts and invocations before and after. This procedure assumes no
preexisting backfill jobs. A template copy retains the original staged input
for fault injection.

## Results

After the Alchemy integration changed the shared fixture and host selection,
we reran this qualification from the same SDK archive as the
[original run](https://github.com/cohesivesystems/cohesive-evals/tree/3caedb907a68819a1a55ed8d43a153a8274db599/benchmarks/order-fulfillment/tasks/historical/lean-rust).
The report records the runner and all three shared grading files. Ranked
picking, history and Load Search used the same rebuilt executable. Only its
hash changed in the ranked and Load Search reports. Both history runs used
the same PostgreSQL image, parent, deployment and expected page.

The [shared operating schedule](../verify.py) observed 90 tickets in 6.076 s
at 16/s and 24 in 6.036 s at 4/s. All 59 foreground reads in those windows
matched. Pause acknowledged 116 committed tickets and restart preserved that
count. The two live changes became visible in 18 and 19 ms. After the repeat
128/s request the remaining work finished in 10.422 s against a 60 s bound.
All 1,024 assignments, lines and exact joins matched. The first 50 picks
also matched after a cold restart, with the original inventory credit intact.

The [deferred constraint trigger](../commit_fault.py) raised after reaching
the assignment commit. A sequence outside transaction rollback witnessed
the attempt. The worker was stopped before checking the durable counter
and all three ledger counts at zero. After the fault was removed, restart
alone completed every ticket once.

## Development observations and scope

The first run committed the data but exhausted the work budget on the history
page. SDK #1094 indexes repeated leading equality probes locally. The work
budget and required page size stayed fixed. The first fault run then failed
to observe the witness because the host uses a restricted PostgreSQL search
path. The fixture now names the sequence in public explicitly.

The same fixture, SQL counts, oracle and operating bounds apply to both
transports. The standalone runner uses the shared HTTP client on a dynamic
loopback address. This is one local functional run. It does not measure
production capacity, agent authoring effort or an external search index.
