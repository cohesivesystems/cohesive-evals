# Load Search authoring pilot

The [manifest](manifest.json) fixes the proposed schedule, models, limits, prompt hashes, participant file hashes, execution helper, controller code and dependencies. These are preparation records. No model results are included.

The schedule has four shared stage 8 starts and 24 follow-ups per comparison. Conventional starts first for GPT at stage 8 and Cohesive starts first for Claude. The order rotates with stage and mode. Each turn has a fresh workspace. Independent starters come from the preceding qualified reference. Cumulative starters come from the same model and arm's previous sealed submission, even if the submission fails to compile. A missing, empty or changed predecessor stops the chain. Never replace a missing answer with a reference.

Each participant receives the current Search.cs, cumulative requirements, current contract and schema changes, project and lock file, and the arm's read-only feed. The Cohesive arm also receives the generic order example from the adapter guide and SDK assemblies with XML documentation. Only the work directory and offline feed are exposed from the campaign. Keep prompts, logs, receipts and submissions outside Git. Model requests can transmit participant materials to the selected provider. Obtain authorization for this cohort before live dispatch.

## Local reproduction

Start at the repository root. Use the exact qualification output directory whose report matches [qualified.json](../qualified.json). The script builds the qualified answers in disposable offline copies to check the feeds. It never puts the current answer in the participant workspace. Retain the original sealed feeds because rebuilding assemblies elsewhere may change binary hashes.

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
