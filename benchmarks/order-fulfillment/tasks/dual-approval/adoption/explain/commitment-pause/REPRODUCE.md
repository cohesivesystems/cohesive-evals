# Reproduce the commitment pause comparison

For an exact historical run use the [sealed #383 tree](https://github.com/cohesivesystems/cohesive-evals/tree/a0b61978ce82c049d550821afe267cca2028bbfa). Its pinned .NET driver is archived [here](grade_release.py.txt) for the original digest checks. The current shared driver also hosts TypeScript and uses bounded cleanup. The original repeat and SDK replay commands reject a changed live driver by design.

Use the [#334 setup](../discovery/README.md#reproduce) to prepare the four starters. Stop before the earlier author launch. Keep the #326 source tree, database archive, controller and reader pinned. Set `BASE` to that study's scratch directory and retain its `D`, `SRC`, `DB`, `BIN` and Python path. Run from the archived eval root with Python 3.13. The live tests require the original local Docker images, controller credentials for authoring and private fixture archives.

```sh
P="$(dirname "$D")/commitment-pause"
export PYTHONPATH="$PWD/$P:$PYTHONPATH"
W=$(mktemp -d)
export W SRC
python3.13 -m unittest test_pause test_approval_reader test_explain test_approval test_adoption test_participant_grants test_preflight
python3.13 -c 'import os; from pathlib import Path; from controls import stage; stage(Path(os.environ["SRC"]), Path(os.environ["W"])/"reference")'
python3.13 "$P/verify_pause.py" "$W/reference" "$DB" "$SRC" "$W/qualified"
python3.13 "$P/controls.py" "$SRC" "$DB" "$W/controls"
```

Each command uses disposable hosts and a fresh database and partner per schedule. For diagnosis, pass one or more schedule names to the verifier or defect names to the controls after the output directory. Preserve the first results. The verifier records classifications, including non-passes, and the trial gates on them. Review setup failures separately. The reference is a grading control, excluded from the author comparison.

## Frozen applications

Rebuild a submission from the same clean starter without running another model. The [public patches](submissions/) omit the space prefix on empty context lines. Generated export changes are separate gzip-compressed diffs to keep the code reviewable. The test reassembles each submission to verify each original diff hash. All four patches must reconstruct the recorded tree. Keep the old application in `$SRC` for the upgrade schedule.

```sh
export BASE
python3.13 - <<'PYTHON'
import gzip
import os
import shutil
from pathlib import Path
from trial import HERE, apply, read_json, tool_digest

for row in read_json(HERE / "results.json"):
    app = Path(os.environ["W"]) / "archived" / row["slot"]
    shutil.copytree(Path(os.environ["BASE"]) / "inputs/2", app)
    patches = HERE / "submissions"
    export = patches / (row["slot"] + ".export.patch.gz")
    if export.exists():
        generated = app.with_suffix(".export.patch")
        generated.write_bytes(gzip.decompress(export.read_bytes()))
        apply(app, generated)
    apply(app, patches / (row["slot"] + ".patch"))
    assert tool_digest(app) == row["tree"]
PYTHON
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$P/verify_pause.py" "$W/archived/$slot" "$DB" "$SRC" "$W/regraded/$slot"
done
```

A build or initial setup failure ends a run. Subsequent schedules are blocked. The author’s own tests are scored separately.

## Approval diagnostic

After reconstructing the archived work, copy the second CLI author’s tree. Apply only the one-call change and run the two schedules separately. The [diagnostic evidence](diagnostic.json) retains both responses and identifies the two trees.

```sh
cp -R "$W/archived/2-cli" "$W/try-transition"
git -C "$W/try-transition" apply --no-index < "$P/approval-diagnostic.patch"
python3.13 "$P/verify_pause.py" "$W/try-transition" "$DB" "$SRC" "$W/probe" pause.approve pause.order.approve
```

## Fresh turns

Only the start command below uses paid sessions. In a separate development trial, run `pin` first and commit the new manifest before starting. Preserve the existing manifest for historical evidence. Start verifies exact hashes and will refuse to reuse a sessions directory. Archive the private dispatches, traces, source patches and grades separately.

```sh
args=("$W" "$BASE" "$DB" "$SRC" "$BIN")
python3.13 "$P/trial.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$P/trial.py" grade "${args[@]}" --slot "$slot"
done
python3.13 "$P/trial.py" report "${args[@]}"
```

Recorded shell bytes count UTF-8 output available in completed commands. A starter C# file counts as visible when a complete non-comment line of at least 32 characters unique to that file occurs in shell output. This conservative proxy misses partial lines and can include code echoed by a command. Review command indicators, edits, handoffs and test claims before interpreting the results. Never publish raw model transcripts or fixture credentials.
