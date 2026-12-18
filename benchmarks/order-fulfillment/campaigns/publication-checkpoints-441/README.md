# Warehouse publication navigation and checkpoint replay (#441)

Measure whether exposing the starter route and symbol index reduces inspection effort or time to a passing suite. The indexed condition adds the reviewed starter snapshot to both discovery hosts, the MCP tool and one usage cue. Standard has no snapshot or cue. This estimates the combined effect of making the feature available and announcing it. The static #429 guide is absent in both.

Five concurrent pairs run sequentially with seed 441. Both sessions in each pair get the same task, starter, prepared database, publication-test, Bash, ripgrep, template, SDK packages and discovery binaries. Each fresh GPT-6.2 Sol session has 2,700 seconds and 40,000 uncached input plus output tokens. The controller checks the budget at usage updates. Report any overshoot. See [pins](pins.json) and [order](order.json).

## Outcomes

Keep the official final grade and final participant suite replay separate. Record elapsed seconds from the opening user item to the first successful publication-test completion and the charged token readings immediately before and after it. Report the success count alongside conditional timing and flag missing readings. A receipt alone cannot establish test coverage. Retain production and test LOC, whole starter file hits, inspection activity, charged and gross usage as in [#429](../publication-navigation-429). CLI mentions can include commands that did not succeed.

On a successful command with one bounded receipt, copy the workspace outside the author mount at completion, excluding generated directories. Concurrent edits could race the copy. Match the action ID, timestamp, scans and source digest before independent replay. Use a separate prepared restore for the last receipt and final submission even when identical. A passing retained suite and failing final replay warrant investigating source differences and flakiness. Never replace a submission or its grade. Treat absent receipts separately. Keep all source snapshots, transcripts, logs, fixture data and author work private.

## Local reproduction

Use the #429 environment and private input archive as PRIOR. Include the #429 and #421 campaign directories on PYTHONPATH. Set ROOT to a new private directory and BINARY to the pinned exec server. In an archive of the SDK discovery revision in pins.json, publish the CLI and MCP projects as follows.

```sh
git rev-parse HEAD > "$ROOT/revision" # from the pinned SDK checkout
for project in src/Cohesive.Sdk.Cli src/adapters/Cohesive.Adapters.Mcp.Development; do
  name=$(basename "$project")
  dest="$ROOT/tools/$name"
  dotnet publish "$project" -c Release -p:Version=0.1.0-eval.41c7792c -p:NuGetAudit=false -m:3 -o "$dest"
  cp "$PRIOR/standard/tools/$name/cohesive.database.json" "$dest"
done
cp -R eng/templates src/Cohesive.Sdk.Cli/README.md "$ROOT/tools/Cohesive.Sdk.Cli/"
```

From this campaign directory run the offline tests, both packaged parity checks and reference suites, then freeze and compare inputs before dispatch. The batch step starts ten paid sessions. Replay and report use local evidence only.

```sh
python3.13 -m unittest discover
python3.13 controls.py "$ROOT" "$PRIOR"
python3.13 paired_navigation.py "$ROOT" "$BINARY" prepare
diff -u pins.json "$ROOT/pins.json"
python3.13 paired_navigation.py "$ROOT" "$BINARY" batch
python3.13 evidence.py "$ROOT" replay 0 1 2 3 4 5 6 7 8 9
python3.13 evidence.py "$ROOT" report
```

Control scan counts can vary. Both reference suites must pass within 48,000 scans. Inspect any other differences before proceeding.

## Replay and lookup audit

The report also replays the first passing tree when its digest differs from the last passing tree. If they match, both columns use the same restore. Every final replay uses a separate restore. The changed file count includes documentation. A blank count means no saved receipt. The firstFiveSignal field is a literal command text heuristic only. Standard slot 7 used WaitForDeliveryAsync(5) and per-delivery checks instead. Source inspection of retained trees supplements the transcript signal without treating either as a coverage score.

CLI signal counts shell actions mentioning the command. CLI pages count complete navigation JSON objects inside those outputs, including multiple responses in a single shell action. First page hits counts returned bindings, including zero. MCP usage is a separate tool count. The inherited #429 activity categories keep their original rules. They do not isolate navigation from other shell commands. Whole file bytes count exact original file bodies in shell output, including repeats, and exclude partial reads and changed files.

See [the ten-session results](results.md).
