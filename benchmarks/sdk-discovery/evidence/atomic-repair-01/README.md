# Cancellation diagnosis and repair

[Issue #281](https://github.com/cohesivesystems/cohesive-evals/issues/281) · [Runner](../../atomic_repair.py) · [Evidence](results.json) · [Previous reader](../atomic-reader-01/)

Does access to a route trace help an agent repair cancellation when it can also
read the application? The task requests a minimal production fix for a 409 on
retry, while preserving conflict on a fully shipped order and atomic stock release.

## Defect and controls

The [qualified reference](../../../order-fulfillment/campaigns/atomic-04/) uses
SDK 689adb2b. The mutation exchanges Replay and Conflict in the HTTP mapping.
The pre-edit application is recompiled and inspected through endpoint metadata.
The regenerated Service fingerprint changes and the entire Process document
remains byte-identical. The independent evaluator observes 409 instead of 200
on retry-0 in cancel-first. The expected fix touches two lines.

```diff
- missing: RemainderOutcome.Missing, conflict: RemainderOutcome.Replay,
+ missing: RemainderOutcome.Missing, conflict: RemainderOutcome.Conflict,
- projected: [RemainderOutcome.Applied, RemainderOutcome.Conflict]);
+ projected: [RemainderOutcome.Applied, RemainderOutcome.Replay]);
```

Each session starts with the same writable application, offline packages,
contract and tests. No database or network is provided to the candidate.
The optional CLI arm also gets the exported JSON documents in its working
directory. The optional MCP arm serves that same frozen export from a separate
read-only container. The source-only arm has neither export nor tool.
The CLI and MCP builds match the previous reader at 179d1e17. The prompt
names the available interface and leaves lookup strategy open. Each block
rotates the three conditions so that each occurs once in each ordinal position.

Nine fresh gpt-6.2-sol sessions use default effort, a 300-second turn limit,
and a 40,000 uncached-input-plus-output budget. A Docker mount failure happened
before the first CLI session began. The runner now copies the three JSON files
into the CLI slot and checks their integrity when freezing the submission.
Only completed sessions with identical full application manifests share
behavioral evidence. The grader discards build outputs and discovery inputs.

## Results

All nine agents identified the swapped cases before editing. All nine restored
the exact qualified source manifest (55298548), with 1,072 production and 333
test LOC. The single distinct repair passed cancellation-first, shipment-first,
three races, the participant tests and a forced inventory refusal with restart.
These are nine independent repairs sharing one fresh behavioral qualification.

| Arm | Correct | Diagnosis | Turn | C# texts by diagnosis | Total tokens | Uncached + output | Output |
|---|---:|---:|---:|---:|---:|---:|---:|
| Source | 3/3 | 13.21 s | 26.42 s | 311 | 141,134 | 17,512 | 751 |
| Source + CLI | 3/3 | 11.29 s | 25.52 s | 361 | 171,415 | 13,639 | 661 |
| Source + MCP | 3/3 | 11.97 s | 26.71 s | 353 | 155,836 | 13,157 | 722 |

Times, counts and usage are medians. None of the six tool-enabled agents
invoked a route trace. Two CLI agents read workspace.json directly via head
or grep. No MCP agent called an MCP tool. The source-only diagnosis times
spanned 9.20 to 38.90 seconds. Neither the small timing differences nor the
lower charged medians establish a benefit from the trace command.

The HTTP mapping exposes the error in one file. A stronger next task would
require following a rejected inventory transition through a branch and
distinguishing its SQL rollback from a post-commit balance read failure.
Keep voluntary access and required use as separate conditions.

## Measurement limits

- Diagnosis time runs from the controller's submitted user message to the
  first successful command printing the requested DIAGNOSIS marker. It includes
  model and tool latency. The marker and the actual edits were reviewed together.
- Source exposure counts distinct trimmed pre-edit C# line texts from src and
  tests containing a word character that appear in recorded shell output.
  Common grep and line-number prefixes are removed. Repeated text counts once.
  This proxy omits truncated output, punctuation-only lines, JSON and prose.
  It cannot measure attention or prove that a line was understood.
- Total usage includes cached prefixes for each request. Charged usage is
  uncached input plus output. Provider cache state and request latency vary.
  Turn time excludes controller setup and independent grading.
- The reader probe explicitly required tool use. Here the question concerns
  voluntary use with source available. One local defect, one model and three
  observations per arm give limited evidence about other debugging tasks.

## Replay

Start with the private [atomic-04 replay](../../../order-fulfillment/campaigns/atomic-04/#replay)
and the [reader tools](../atomic-reader-01/#replay). Use the same CLI and MCP
builds recorded in results.json. Set PAIRED to the completed reference root,
INPUTS to the directory containing tools, and EXEC_SERVER to the benchmark's
Linux Codex executable. Run from the evals root with Docker and Python 3.13.

```sh
export PYTHONPATH="$PWD"
out=.benchmark-runs/atomic-repair-replay
runner=benchmarks/sdk-discovery/atomic_repair.py
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS"
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --binary "$EXEC_SERVER"
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --qualify
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --collect
```

Review the per-slot diagnosis text and calls alongside the mechanical checks.
A missing marker, setup error, budget stop or build failure does not establish
a behavioral failure. Unexpected file changes require review before grading.
