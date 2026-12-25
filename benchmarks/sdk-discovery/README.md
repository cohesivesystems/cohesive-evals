# SDK discovery in order fulfillment

Can an author use a native capability when given one fulfillment requirement? This family
isolates decisions from the [integrated application](../order-fulfillment/tasks/README.md). Each trial
starts with an independent .NET project. Use the integrated benchmark to check whether
an improvement transfers to a running application.

[Tracking #246](https://github.com/cohesivesystems/cohesive-evals/issues/246) ·
[Qualification #247](https://github.com/cohesivesystems/cohesive-evals/issues/247) ·
[Matched screen #248](https://github.com/cohesivesystems/cohesive-evals/issues/248)

The [source-free cancellation reader](evidence/atomic-reader-01/) tests CLI and MCP
route tracing. The [diagnosis and repair comparison](evidence/atomic-repair-01/)
measures voluntary use when application source is available. The
[cross-layer repair](evidence/cross-layer-01/) distinguishes a refused inventory
release from a failed balance read after commit. The
[matched repair panel](evidence/repair-panel-01/) compares source, CLI and MCP
across three defects with identical package inputs for both discovery tools.
The [rollback follow-up](evidence/rollback-01/) repeats transactional refusal
with a tested example in CLI and MCP lookup results. The
[HTTP summary comparison](evidence/http-summary-01/) changes the declarative
MapAtomicPost summary with the same runtime and discovery binaries.
The [randomized atomic summary comparison](evidence/atomic-summaries-01/)
tests 11 member summaries across all three cancellation defects.

## Frozen first panel

See the [fulfillment tasks](domains/order-fulfillment/tasks) and [screen configuration](../../experiments/sdk-discovery-v1.json).
Only task.md, optional Domain.cs, project metadata and locked dependencies go into the
participant workspace. The task names the required interface. It never names the target
method. Access and placement take SDK types, and verification supplies an existing model.
These are assisted entry points. Compare each task with itself across conditions.

| Task | Observable behavior | Evidence required for native credit |
|---|---|---|
| reservation | Positive reservation, exact depletion, short and invalid requests | Authored admission drives rejection and the applied quantity comes from execution |
| verification | Evaluate an existing pick operation at five boundaries | Run the supplied operation through an offline SDK executor and read its decision and state |
| access | Allow only the granted warehouse actor for the selected tenant | A native service policy evaluates actor, grant, scope, expiry and capability |
| recovery | Reconcile stock holds after a dropped response, including terminal refusals | A keyed SDK provider binding owns lookup, submission and disposition handling |
| dispatch | Produce nested shipment manifests, including ties, empty roots and changed ownership | The relation maps and orders the collection with an explicit tie rule or native identity tie-break |
| placement | Admit a supported plan and reject whole-workflow atomicity | Executable target realization determines deployment eligibility |

The reference solutions are examples. Equivalent native APIs count. For dispatch the
second read recomputes manifests. For placement the check is offline. Neither proves live
maintenance or worker recovery. Use the [durability suite](../order-fulfillment/durability/README.md) for
integrated recovery. Receipt-backed shipment cancellation and live worker replacement
remain follow-up work. Keep literal catalog regression queries separate from these tasks.

## Conditions and provenance

- **baseline** restores package Markdown from the pre-audit tree, retaining XML help.
- **guides** uses improved packaged Markdown. All package filenames and non-Markdown
  members must match baseline byte for byte. NuGet lock hashes change with the archives.
- **combined** adds the local CLI and read-only MCP server to guides. The packet announces
  their availability. This measures the combined effect of tools and that announcement.
  There is no exported application snapshot. Use catalog queries or CLI lookup against
  the staged package lock. Snapshot-only MCP calls cannot establish installed signatures.

[prepare.py](prepare.py) archives the pinned catalog revision and applies the pinned
documentation and wire patches. The source repository must contain the commits listed
in [qualification.json](qualification.json). Preparation needs Git, .NET 10.0.402 and
NuGet access. Only the evaluator needs the SDK checkout. Use a fresh output path and
reuse one prepared directory across all matched runs. Keep it outside the repository.
The per-build input manifest identifies the precise files used. Separate repacks can
change archive hashes.

Run from this directory using Python 3.11+ and the fulfillment SDK Docker image.
The examples assume a sibling Cohesive checkout.

```sh
export PYTHONPATH="$(git rev-parse --show-toplevel)"
sdk="$(dirname "$PYTHONPATH")/cohesive"
root="$(mktemp -d)"
python3 prepare.py "$sdk" "$root/inputs"
python3 -m unittest
python3 benchmark.py qualify "$root/inputs"
python3 trial.py --seed 246 > "$root/schedule.json"
```

The [qualification record](qualification.json) contains 29 passing checks across six
SDK controls. Each single-defect variant failed its designated check. The hand-written
[reservation control](Manual.cs) passes all five business checks and earns zero native
credit. These are fixture results. No model trials are included.

## Model sessions

The runner defaults to the checked-in experiment. Pass `--experiment FILE` to select another configuration.
A null effort leaves the controller default in effect. The schedule and dispatch record the requested
value. A null model entry reserves a slot for an unavailable adapter.

The seeded schedule shuffles model/task/repetition blocks and then the three arms
within each block. Three repeats give 54 slots per model. Codex and Claude reuse the
fulfillment controllers. Gemini and Neon are reserved as unsupported until equivalent
controllers exist. No dispatch occurs when listing the schedule. The following command
runs one paid model session using the Linux exec-server binary described in the
[driver documentation](../order-fulfillment/tasks/driver/README.md).

```sh
id=codex-recovery-1-combined
python3 trial.py --run "$id" --inputs "$root/inputs" --output "$root/results/$id" --exec-server "$EXEC_SERVER"
python3 report.py "$root"/results/*
```

Use the same order and session limits for each model. Claude needs the existing
participant shell prerequisites and no exec-server argument. Each turn has 45 minutes
and 60,000 uncached input plus output tokens. A budget stop still grades saved work.
Dispatch records the packet, toolchain, model, source hashes and limits. Keep raw
controller traces local. Counts of completed catalog calls and shell categories are
evidence of activity only. They cannot measure comprehension or precise tokens to first use.

## Scoring

Review the frozen Solution.cs without model or exposure labels. Check that the capability
causes the tested behavior. Dead declarations, comments, manual reimplementation,
answer tables and code that prints check output receive no credit. Inspect independent
expectations in Check.cs. Put a review.json beside each passing result.json, for example

```json
{
  "sourceSha256": "<copy from result.json after checking Solution.cs>",
  "native": false,
  "reviewer": "reviewer-id",
  "evidence": "Lines 6–9 compare quantities and subtract directly."
}
```

Correct native adoption is the number of reviewed native passes divided by all eligible
trials. Pending reviews suppress the rate. Build, runtime, missing and invalid submissions
remain visible and earn zero. Setup and controller failures and unsupported adapters are
reported separately and excluded. The report rejects duplicate slots, stale reviews and
mixed SDK manifests. Use complete matched blocks before interpreting differences. The
report summarizes supplied sessions only. Three repetitions give exploratory evidence.

Gross tokens include cache reads. Production LOC counts nonblank lines in Solution.cs.
Test LOC counts nonblank C# lines under tests/ excluding bin and obj. Both include
comments. Supplied source and hidden checks are excluded. Test LOC measures authored
volume only. The grader runs its own checks in a fresh offline container.

## Second screen

[Issue #262](https://github.com/cohesivesystems/cohesive-evals/issues/262) uses
the same tasks, exposure order, checks and limits for Codex only. The
[second experiment](../../experiments/sdk-discovery-v2.json) pins the prepared
manifest. The [application study](../order-fulfillment/campaigns/transfer-02/README.md)
supplies the same published tools. The offline exporter declares just the lock and
SDK archives. The combined arm can look up installed signatures without seeing
any solution, domain documents or hidden checks. The first screen retains its
original launch configuration.

From the repository root, supply the original discovery directory as first_inputs,
the prepared transfer-02 root as new_root, and the SDK package feed as sdk_feed.
The repository argument supplies only the historical Markdown control. The
exporter uses the published SDK, including its semantic workspace library.

```sh
export PYTHONPATH="$PWD"
panel=benchmarks/sdk-discovery
config=experiments/sdk-discovery-v2.json
python3.13 "$panel/prepare.py" "$sdk_repo" "$second_inputs" --restart "$sdk_feed" "$new_root" "$first_inputs"
python3.13 "$panel/benchmark.py" qualify "$second_inputs"
python3.13 "$panel/trial.py" --experiment "$config"
```

Use the same --experiment argument with --run for each scheduled ID.
The two offline preparations reproduced the same input manifest. All six
reference solutions passed, each mutation failed its designated check, and
the manual control passed. A live MCP probe indexed 15 packages with no
changed inputs and found OfflineTransition.Prepare and OfflineTransitionResult.
