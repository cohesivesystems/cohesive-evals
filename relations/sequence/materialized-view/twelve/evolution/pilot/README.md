# Load Search authoring pilot

The [manifest](manifest.json) fixes the proposed schedule, models, limits, prompt hashes, participant file hashes, execution helper, controller code and dependencies. See the [pilot findings](FINDINGS.md) and [52 graded submissions](results/results.json).

The schedule has four shared stage 8 starts and 24 follow-ups per comparison. Conventional starts first for GPT at stage 8 and Cohesive starts first for Claude. The order rotates with stage and mode. Each turn has a fresh workspace. Independent starters come from the preceding qualified reference. Cumulative starters come from the same model and arm's previous sealed submission, even if the submission fails to compile. A missing, empty or changed predecessor stops the chain. Never replace a missing answer with a reference.

Each participant receives the current Search.cs, cumulative requirements, current contract and schema changes, project and lock file, and the arm's read-only feed. The Cohesive arm also receives the generic order example from the adapter guide and SDK assemblies with XML documentation. Only the work directory and offline feed are exposed from the campaign. Keep prompts, logs, receipts and submissions outside Git. Model requests can transmit participant materials to the selected provider. Obtain authorization for this cohort before live dispatch.

## Local reproduction

Use the [pilot checkout](https://github.com/cohesivesystems/cohesive-evals/tree/3a748563fc85d4a03d79d4376d7f2c58c98c24eb) for these commands. The newer equipment reference and SDK pin belong to a separate qualification. Start at the repository root. Use the exact qualification output directory whose report matches [qualified.json](../qualified.json). The script builds the qualified answers in disposable offline copies to check the feeds. It never puts the current answer in the participant workspace. Retain the original sealed feeds because rebuilding assemblies elsewhere may change binary hashes.

```sh
out=$(mktemp -d)
git archive dffeb9c76a8ea5c13e38cba1479716d25069fad9 cross-layer/order-fulfillment/full-stack/driver | tar -x -C "$out" --strip-components=3
base="$PWD/relations/sequence/materialized-view"
export PYTHONPATH="$out/driver:$base/pilot:$base/twelve:$base/twelve/authors:$PWD"
cd "$base/twelve"
python3.13 evolution/pilot/freeze.py "$out/frozen" "$QUALIFICATION"
cmp evolution/pilot/manifest.json "$out/frozen/manifest.json"
python3.13 evolution/pilot/turn.py "$out/frozen" "$out/rehearsal" gpt-Cohesive-shared-8
```

The last command prepares one workspace locally. After authorization use a separate fresh run directory, the turn names in manifest order and the explicit `--live` option. GPT also needs `--binary` pointing at the pinned Linux execution helper. Each invocation dispatches one session. Check the receipt before advancing a chain. A failed controller or missing receipt requires separate operator review. Keep grading outside author sessions. The existing qualification runner accepts trusted local code only. Do not run model submissions on the host.

## Grading and reconciliation

Use a fresh directory `$baseRun` containing `locked` (the verified freeze) and `live` (the 52 turn folders). From the same directory and with the same environment as above, run the following after the last receipt. The graders can also process available receipts during authoring. They skip finished records. Keep each run tree private.

```sh
python3.13 evolution/pilot/evaluate.py "$baseRun/locked" "$QUALIFICATION" "$baseRun/live" "$baseRun/calibration" --calibrate
python3.13 evolution/pilot/evaluate.py "$baseRun/locked" "$QUALIFICATION" "$baseRun/live" "$baseRun/grades"
python3.13 evolution/pilot/diagnostic.py "$baseRun" "$QUALIFICATION"
python3.13 evolution/pilot/diagnostic.py "$baseRun" "$QUALIFICATION" --arrays
python3.13 evolution/pilot/report.py "$baseRun" "$out/results"
```

The grader takes the assembled scoring program from the hash-checked qualification directory, adds the current contract and the one sealed C# source, and builds in a new container with isolated PostgreSQL and MongoDB. A fresh process then reads the publication without the original sources. The scorer and submitted application share a .NET process. This assumes cooperative submissions. Each original grade retains the first failed check and the number of earlier passes. Build, runtime and unsupported instrumentation outcomes give no named failure credit.

The first diagnostic replays every submission from stage 10 onward. It recognizes exact JSON alias records, an alternating array for reverse pagination and a standalone assignment statement ending in `LIMIT 101`. A second pass handles residual unknowns with an array, cursor and bounded outer limit. It recognizes the cursor on either the selected owner or its projected root alias. Earlier exploratory replays exposed the missing outer query form. Both diagnostics change only the temporary observer. The same documents, key sets, overflow limits and driver evidence are required. These are post hoc checks, with separate records and observer hashes. An observer improvement can reveal a later failure.

The report replays controller usage, verifies the prompt and every input digest, checks each handoff and compares submission and scorer hashes across replays. In the archived rows, `passed` counts the observed prefix of the ordered qualification schedule. Use the first `passed` entries of the corresponding clean qualification to recover the names. A null count means no graded prefix was returned. The absence of a named failure alone does not imply success.

## Single-observer replay and stage 11 SDK comparison

Use the frozen campaign, qualification directory and Python environment above. Build
[the SDK at 1c0e8354](https://github.com/cohesivesystems/cohesive/commit/1c0e83541c9d3032f81105275d8c9f0c0938d148)
in Release mode. Set `SDK_BIN` to the adapter's `bin/Release/net10.0` directory.

```sh
python3.13 evolution/pilot/recheck.py "$baseRun" "$QUALIFICATION" "$out/recheck" --sdk "$SDK_BIN"
```

Omit `--sdk` for the observer check alone. The runner lifts the command callback
into a method on the same class and supplies synthetic Npgsql parameters locally.
It reuses the frozen EV-10 pair assertion. These 18 controls test classification,
bounds and exact parameter pairs. They cannot establish arbitrary SQL semantics.
The unmodified callback then runs against real databases in the disconnected
grader for all 14 references and all 52 answers. A single observer digest must
reproduce each archived diagnostic outcome, including the first failure and
readback status. Use a fresh output directory for a new experiment.

For the SDK check only, the runner copies the offline feed and substitutes the
Relations and PostgreSQL adapter assemblies. The reference must pass first.
Each original answer and each repair runs separately. The final budget check
changes only the dependency allowance in the identity-repaired copy. The
[comparison record](recheck.json) contains assembly and source digests.
Local builds can have different assembly hashes. No model requests are made.
