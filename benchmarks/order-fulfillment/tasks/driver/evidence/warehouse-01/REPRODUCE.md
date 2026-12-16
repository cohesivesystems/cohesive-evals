# Reproducing the warehouse run

Each stage directory contains one folder per arm. The `input` folder holds the launch hashes and independently graded stores. The `session` folder preserves the exact source diff, trace, stop, final author stores, reviewed migration arguments and measurements. Use the **input** stores for grading. The author can change the private test database freely.

## Check evidence without authoring

Run from the repository root with Python 3.13.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
python3.13 "$d/warehouse_replay.py" /tmp/warehouse.json
diff -u "$d/evidence/warehouse-01/report.json" /tmp/warehouse.json
```

The audit checks the dispatch, tool inventory, usage updates, first budget crossing, application lineage and store hashes. The budget is 60,000 output plus positive input-growth tokens, with a 45-minute wall limit on each fresh turn. A response can cross the limit before the controller sees its usage update. The report includes the full charge.

## Rebuild frozen sources

Set `output` to a new directory and `elastic` to the separate adapter feed. Use the neutral ranked starters rebuilt with [the SDK and MCP from #181](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-bfed4d41). The `ranked` directory must contain `ARM/work` for each arm with the source hashes in [growth-17](../growth-17/inputs.json). Download [the matching search adapter and combined manifest](https://github.com/cohesivesystems/cohesive/releases/tag/eval-elastic-bfed4d41) to a separate folder. The local NuGet cache needs Elastic.Clients.Elasticsearch 8.19.13, Elastic.Transport 0.10.1 and Microsoft.CSharp 4.7.0.

To prepare the ranked starters from a verified [budget-02](../budget-02/) input tree, put the pinned Codex controller on PATH and use the existing growth driver. Set `PARENT` to the input tree, `SDK` to the downloaded #181 feed and `READY` to a new directory.

```sh
PYTHONPATH="$PYTHONPATH:$PWD/$d/../remainder:$PWD/$d/../ranked" python3.13 - "$PARENT" "$SDK" "$READY" <<'PY'
"""Prepare the verified ranked starters without invoking an author."""
from pathlib import Path
import sys
from growth import ROOT, REPEAT, Trial, prepare, read_json, verify_starts

source, feed, out = map(lambda name: Path(name).resolve(), sys.argv[1:])
pins = read_json(ROOT.with_name("growth-17") / "inputs.json")
trial = Trial(ROOT.with_name("growth-08"), pins["sdk"], pins["manifest"], pins["tools"],
              ("ranked",), REPEAT.exporter_patch)
prepare(source, feed, out, trial, server_feed=feed)
verify_starts(out, trial)
PY
ranked="$READY/ranked"
```

```sh
python3.13 "$d/warehouse_replay.py" /tmp/warehouse.json --rebuild "$ranked" "$elastic" "$output"
```

The conventional and code-only parents come from [#169](../growth-09/README.md). The MCP parent comes from [#181](../growth-17/README.md). The code-only parent needs its package references updated and the recorded test lock applied. All three ranked submissions passed the original 120-order schedule before the import fixture added the 1,024 history rows. For search, the existing [exporter adjustment](../../../search-cutover/export-dependencies.patch) keeps the large client out of the semantic snapshot. The dispatch still hashes its bytes. No task text, application reference, or SDK assembly was added to steer adoption.

## Grade one reconstruction

Use Docker with the pinned author, PostgreSQL and Elasticsearch images. The following example uses the original MCP import.

```sh
stage=historical
arm=cohesive-mcp
run="$d/evidence/warehouse-01/$stage/$arm"
python3.13 "$d/warehouse_grade.py" "$stage" "$output/$stage/$arm" "$run/input" /tmp/grade.json --migration-arg=--migrate-only
```

Use the argument list from the corresponding `session/migration-args.json`. The optional `--carry NEW_DIRECTORY` saves the completed PostgreSQL state and, after publication, the Elasticsearch snapshot. The cutover grade restores both, checks document contents and versions and reads each public page before handoff. Only a passing grade is eligible. A separate `--commit-fault` run on the original import input checks deferred rollback and recovery. Elapsed times and snapshot bytes can vary.

The cancellation control starts before the warehouse writer exists. Install [the three writer tables](../../../ranked/writer.sql) idempotently when running a picking migration there, along with the [counter migration](../../../remainder/repairs/cohesive.sql) for the native applications. The initial code-only cancellation restore omitted the writer schema and stopped during migration. The application and assertions were unchanged on the corrected restore.

## MCP controls

The nine original runs used the [original exporter runner](https://github.com/cohesivesystems/cohesive-evals/blob/7f09d2d4c73bbb775ba1414721da077924e7d8cb/cross-layer/order-fulfillment/full-stack/driver/refresh.py). For the two external-store tasks, the exporter applied the original search patch to the #181 template. The [corrected template](search-export.patch) applies directly to the #181 template instead. Both search variants use the combined manifest. The corrected runner checks the application's own lock in offline mode, regenerates the host-only project's dependency graph, checks the app lock byte for byte, and exports against the original mounted template.

For a control, add `Elastic.Clients.Elasticsearch` at `[8.19.13]` to a disposable copy of the pre-search app and restore its application lock offline. The original app builds but the old exporter returns NU1004. With the corrected template and runner, refresh and call `workspace` and `lookup` for `ReadTable`. Both must work. Replacing just the application lock with the old one must fail and leave the prior snapshot unchanged. [Recorded controls](refresh-control.json).

The `refresh-repeat` sessions use the same inputs and prompt hashes as their corresponding first attempts. They are separate observations. For the repeat cutover, `grade.json` includes the failed downstream version check. `task-only.json` records a second run without `--carry`. `restore-control` contains the first run's graded stores. In each `restart.json`, compare the three direct Elasticsearch reads on the restored cluster before starting the host and after two idle seconds with the host running. Each location must still match the independent page oracle. None of the repeat's data was handed to the reassignment author.
