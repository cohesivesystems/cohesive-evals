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

## Current compact starter

The [qualified starter](../../campaigns/pack-extension-05/README.md) is the default for `match_panel.py`. It includes the test-only string array comparison overload, the runnable atomic POST in CLI discovery and an SDK with opt-in conflict retries. Stage the 28-package closure with the roots below at a8bfd322, version 0.1.0-eval.a8bfd322, under .benchmark-runs/atomic-current/release/packages. Keep its manifest alongside the packages directory. Supply a Release publish directory from the CLI at e55ce398. Use archived binaries for exact hashes.

```sh
export PACK_SDK=current
python3.13 "$task/match_panel.py" stage "$CLI_DIRECTORY"
python3.13 "$task/match_panel.py" qualify
```

Qualification runs the starter suite, CLI lookups and the database control without starting model sessions. The run and report actions below are separate. Select the explicit historical variant to replay an older freeze.

## Cohesive bounded cardinality follow-up

[Comparison #299](../../campaigns/pack-extension-02/README.md) reuses the historical Cohesive slots and checkpoints. The [follow-up runner](match_panel.py) works under .benchmark-runs/match-961. Stage the exact private packages under release/packages with dependency-manifest.json alongside that directory. The CLI directory contains the Release publish output for Cohesive.Sdk.Cli at 0c4efa50. Restore both historical project locks with the SDK upgrade helper. In a disposable checkout with the prerequisites above, run the following steps.

```sh
export PACK_SDK=match
python3.13 "$task/match_panel.py" stage "$CLI_DIRECTORY"
python3.13 "$task/match_panel.py" qualify
# Paid authoring, five new sessions only.
python3.13 "$task/match_panel.py" run
python3.13 "$task/match_panel.py" report
```

The immutable packages were built with packaging/build-packages.py at the pinned revision using version 0.1.0-eval.0c4efa50 and the standard roots plus Cohesive.Transitions.Assurance, Cohesive.Simulation, Cohesive.AI, Cohesive.Integrations, Cohesive.Adapters.AzureStorage and Cohesive.Adapters.DurableTask. A local rebuild can yield different archive hashes. Treat a rebuild as a new freeze.

## Guarded projections and discovery costs

[Evaluation #303](../../campaigns/pack-extension-03/README.md) uses the same follow-up runner and package roots. Set `export PACK_SDK=guarded` for all four steps above. Use SDK revision 7f516b1b, version 0.1.0-eval.7f516b1b, its matching Release CLI and the private directory .benchmark-runs/guard-964. The runner checks the versioned manifest in the campaign, verifies the direct field example in CLI guidance and uses the original database bytes. With both private cohorts available, run `python3.13 "$task/discovery_cost.py"` to regenerate the discovery audit without launching any paid sessions.

## Matched CLI comparison

[Evaluation #306](../../campaigns/pack-extension-04/README.md) uses the same private package feed in both arms. Prepare the same package roots as above at bb813398 with version 0.1.0-eval.bb813398 under .benchmark-runs/compact-cli/release. The control is the Release CLI from bb813398. The treatment overlays just Cohesive.Sdk.Discovery.dll from the CLI build with the changes in eaecb3cc. Use the archived binaries for byte-for-byte verification. A fresh build may have different assembly metadata.

In a disposable checkout with the prerequisites above, run the following commands from repository root. Qualification writes the campaign freeze. The runner shuffles matched pairs, keeping both members in the same concurrent batch.

```sh
export PACK_SDK=compact
python3.13 "$task/match_panel.py" stage "$CONTROL_CLI" "$EXAMPLE_CLI"
python3.13 "$task/match_panel.py" qualify
# Ten paid sessions. No historical author attempts are reused.
python3.13 "$task/match_panel.py" run
python3.13 "$task/match_panel.py" report
python3.13 "$task/discovery_cost.py"
unset PACK_SDK
```

## Domain layout and file index

[Evaluation #321](../../campaigns/pack-extension-06/README.md) crosses two source layouts with two versions of the instructions. Use the qualified current starter above and its five archived dispatch records. Scoring compares each new dispatch against the same repeat from that archive after adjusting only source hashes and the optional file index. No previous submission contributes to the new scores.

```sh
export PACK_SDK=current
python3.13 "$task/layout_panel.py" qualify
# Paid authoring in 20 fresh slots
python3.13 "$task/layout_panel.py" run
python3.13 "$task/layout_panel.py" report
python3.13 "$task/layout_panel.py" audit
```

Use a fresh private layout directory for qualification. For the recorded panel, only the last two commands are needed with the original private artifacts. Before auditing a new run, review the first production write event in each unsanitized log and update `FIRST_EDIT`. A shell command can write files and then fail a build. The audit counts the write even in that case.

## Command registration probe

[Investigation #324](../../campaigns/pack-extension-07/README.md) uses the original current starter, database and the archived original-layout repeat 2 patch from the layout panel. With the Python path above and Docker available, run the following from the repository root.

```sh
PACK_SDK=current python3.13 "$task/command_probe.py"
```

This replays the application and participant tests without calling a model. The probe stages an explicit list of starter files in a temporary copy. Keep [ExtendPack.cs](command-host/ExtendPack.cs) out of every author workspace. It is a reference port used only by the evaluator. The overlay is experimental and leaves the default starter unchanged.

## Command host comparison

[Evaluation #325](../../campaigns/pack-extension-08/README.md) uses the verified starter from #324 and a control with only its migration patch. Both use the original instructions. The reference port stays outside both workspaces. The full replay requires the current SDK and CLI archive, its five original dispatch records, the pinned images and the matching execution helper. The original Linux helper comes from the [0.177.1 release](https://github.com/openai/codex/releases/tag/rust-v0.177.1). Verify its SHA-256 against the binary field in [the original freeze](freeze.json). The controlling CLI is 0.177.3.

```sh
export PACK_SDK=current
export PACK_EXEC_SERVER="$PWD/.benchmark-runs/command-325/v1771/codex-exec-server-aarch64-unknown-linux-musl"
python3.13 "$task/command_panel.py" qualify
# Ten paid sessions in two batches, with complete pairs in each batch
python3.13 "$task/command_panel.py" run
python3.13 "$task/command_panel.py" report
python3.13 "$task/command_panel.py" audit
```

Use a fresh directory for qualification. The last two commands can be rerun on the saved panel without model access. The audit needs the private transcripts. Review the first production writes before setting FIRST_EDIT for a different run. Differences are host minus original within each repeat.
