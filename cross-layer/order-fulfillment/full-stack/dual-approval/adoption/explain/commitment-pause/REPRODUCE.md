# Reproduce the commitment pause comparison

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

To grade an archived submission without inference, reconstruct the starter from `$BASE/inputs/2`, apply its submission patch at the application root and run the same verifier with that copy in place of `$W/reference`. Keep the clean pre-upgrade `$SRC` separate. Application tests are additional evidence and are never the grader.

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
