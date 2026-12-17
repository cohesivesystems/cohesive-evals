# Reproduce the registration trial

Follow [#355](../export-preflight/REPRODUCE.md) through staging its starter and CLI in `X`. Preserve that run. Use the same environment, controller, Python path, Docker images, private previous application and checkpoint. The live tests and the author sandbox require Docker. Only `start` requests model sessions.

## Validate the controls

```sh
work=$(mktemp -d)
U="$work/run"
args=("$U" "$X" "$DB" "$SRC" "$BIN")
gh release download eval-commitment-ba3f5041 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/registration_trial.py" stage "${args[@]}" --feed "$work/feed"
python3.13 "$Q/registration_trial.py" smoke "${args[@]}"
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$U" "$BASE" "$work/feed" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
```

Compare the smoke output with [smoke.json](smoke.json). Keep the reference's concurrent schedules within their allowed orderings. Every planted defect must reach its own named assertion. The SDK prepares the declared delivery command only when the validation connection is present.

## Regrade without a model

Use the [archived reconstruction loop](../fresh/REPRODUCE.md#regrade-without-a-model) with the newly staged `U`. Change the study folder from `fresh` to `registration-trial`. Verify the four tree hashes before running the independent grader. No validation connection is supplied during grading.

## New authoring only

Use a separate evidence directory on a separate branch. Preserve existing assignments, grades, working directories and submissions. Commit the new smoke output and assignment before starting. The controller rejects a reused sessions directory.

```sh
python3.13 "$Q/registration_trial.py" pin "${args[@]}"
# Commit the assignment before dispatch.
python3.13 "$Q/registration_trial.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/registration_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/registration_results.py" "${args[@]}" "$work/reported"
```

For the comparison step the original private #355 frozen traces and candidate trees must still be in `X`. Verify the actual invocation, output and subsequent edits before classifying a correction. Public patches allow regrading, but cannot recover what an author saw while editing.
