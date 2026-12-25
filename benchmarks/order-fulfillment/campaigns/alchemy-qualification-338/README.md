# Alchemy fulfillment compatibility audit

[Audit #338](https://github.com/cohesivesystems/cohesive-evals/issues/338) · [Evidence and hashes](results.json) · [Cumulative study #327](https://github.com/cohesivesystems/cohesive-evals/issues/327) · [Import and search #340](https://github.com/cohesivesystems/cohesive-evals/issues/340)

**Both configurations can start the historical import task.** Each passed the baseline, partial release, cancellation and ranked picking, then restored its own 1,024-ticket input. Dispatch passed on a separate branch from partial release. The [follow-up qualification](../alchemy-warehouse-340/README.md) covers import execution and search cutover.

These are compatibility checks on one known implementation per arm. Raw SQL uses [archived author submissions](../multi-model-preview-01/gpt-typescript-01/) with verified parent manifests. Native uses [reference overlays](../transfer-03/alchemy-native/). No author sessions ran. These results cannot estimate model success rates or compare developer effort. Graders exercise selected inherited behavior at each step. Full cumulative preservation of every earlier obligation still needs the schedule in #327.

## Executed checks

| Checkpoint | Independent evidence per configuration | Raw SQL production / test LOC | Native production / test LOC |
|---|---|---:|---:|
| Baseline | 52 HTTP observations, 180 invariant commands, 20 packing checks and 450 steps over 130 lifecycle paths | 359 / 45 | 449 / 54 |
| Partial release | 33 checks, including upgrade on the carried warehouse | 386 / 203 | 460 / 69 |
| Cancel remainder | Cancel first, ship first and three races | 442 / 408 | 506 / 76 |
| Ranked picking | 15 checks over 120 orders including the cancelled ledger after restart | 465 / 408 | 529 / 76 |
| Dispatch view | 24 committed changes, two resyncs and an unrelated tuple retained | 478 / 255 | 557 / 69 |
| Historical input | Rebuilt ranked parent, appended archive, dumped and restored to a fresh host, checked live and empty pages, balance and stock | Same as ranked | Same as ranked |

All eight task test commands passed. LOC is total nonblank source including comments. A passing inherited test command does not establish coverage of new behavior. The baseline additionally checked quantity limits, cancellation and packing profiles across clean restarts. The transfer starter separately reserved, submitted and packed a new order and verified inventory after restart.

### What the two configurations exercise

Both use Alchemy Domain. [Raw SQL](../../conditions/alchemy/) calls the decision and evolution handlers under a PostgreSQL row lock and stores the snapshot. [Native](../../conditions/alchemy-native/) persists shipment events through a single local Effect Cluster runner. A separate SQL catalog is still used for fulfillment, cancellation and warehouse queries. Native qualification forced a mirror write failure, verified repair before the first order read after restart, then imported an external warehouse update. Multi-host projection correctness is outside this check.

The raw starter accepts `--seed` on an empty database. Before partial release, passing `--migrate` started the server and the setup command timed out after 120 seconds. The corrected starter probe inserts evaluator facts into its existing catalog. Later tasks still run their migrations. For both configurations the history loader appends orders through the ranked loader because TypeScript `--seed` creates tables. The default .NET path retains its existing seed command. An initial native baseline attempt also stopped at a Python module name collision. Sharing just the starter assembly code removed that dependency. Both were setup failures.

## Remaining graph coverage

The [v1 graph](../../sequences/graph-v1.json) contains 23 nodes including baseline and 68 distinct obligation IDs. Five nodes have executable evidence above. The following 18 nodes were reviewed for compatibility only. A missing runner or parent does not count as a failed behavior.

| Nodes | First gap on both arms |
|---|---|
| historical | The staged input is ready. The [verifier](../../tasks/historical/verify.py) uses the default .NET host and migration. Supply Node execution and reference importers. Exercise rate changes, pause, restart and atomic writes. |
| search-cutover | Needs a completed historical checkpoint. The [task packet](../../tasks/search-cutover/task.md) assumes a .NET client feed. Provide equivalent dependency access and Node orchestration for Elasticsearch, blocked writes and disconnected reads. |
| reassignment, partner-reservation, payment, expiry | Require a carried published store and subsequent parents. The current graders start default .NET hosts. Preserve service ledgers and recovery state on the Node path. |
| analytics, explanations, split | Depend on reassignment. Need Node checkpoints and host launch for the reporting, decision history and warehouse split checks. |
| inherited-outbox, warehouse-broker, cosmos-source | Branch at search cutover. Existing isolated delivery probes do not supply this application's inherited outbox or broker and source checkpoints. |
| predictive, optimization | Branch at ranked. The ranked parent is available. Port the .NET launch and migration path, then verify the prediction and optimizer dependencies. |
| lifecycle-suite | Branches at partial release. The [mutation panel](../../tasks/lifecycle-suite/panel.py) targets C# source and the offline runner builds a .NET project. Qualify equivalent TypeScript mutations before comparing detection. |
| action-discovery, shipment-planner, acknowledged-shipment | Dispatch is available. The product MCP launch contract currently names a .NET assembly. Supply a Node stdio entry point and adapt planner tracing before checking acknowledgment recovery. |

## Replay

Use Python 3.13, Docker and a trusted checkout. The baseline used local Node 26.3.1 with npm's offline cache. The isolated transfer used the two Node images in the [transfer-03 plan](../../../../experiments/fulfillment-transfer-v3.json) and PostgreSQL 17.10. Start at repository root with the images available locally.

```sh
set -e
b=benchmarks/order-fulfillment
t="$b/tasks"
export PYTHONPATH="$PWD:$t/driver:$PWD/benchmarks/sdk-discovery"
out=$(mktemp -d)
for arm in alchemy alchemy-native; do
  npm_config_offline=true python3.13 "$b/verification/typescript.py" "$out/baseline-$arm" --condition "$arm"
  python3.13 "$t/driver/qualify_transfer.py" "$out" "$arm" --frozen-image
  python3.13 "$t/historical/checkpoint.py" "$out" "$arm" "$out/history-$arm"
done
```

For the baseline, omit `npm_config_offline=true` if the packages need fetching. Omitting `--frozen-image` builds from the locks for exploratory transfer checks. The historical handoff checks the frozen image ID. Use fresh output directories. Each task records its own input dump hash, source digest, patch digest, grade and separate test result. Dispatch uses the pre-cancellation warehouse and partial-release source. PostgreSQL dumps can vary across replays. Check the chain within one run. The recorded hashes describe this run and do not replace the published campaign pins.
