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

## Separate checks after the cutoff

For 2 CLI and 2 source, start from reconstructed copies of each submitted application. Run the same development export under the same validation login. Never refresh a scored tree.

```sh
export U
python3.13 - <<'PYTHON'
import os
from pathlib import Path
from registration_trial import IMAGE, VARIABLE, VALIDATION, compiled_host, command, sandbox
for slot in ("2-cli", "2-source"):
    work = Path(os.environ["U"]) / "archived" / slot
    with compiled_host(work, environment={VARIABLE: VALIDATION}, image=IMAGE) as (host, build):
        build.check_returncode()
        with sandbox(host):
            run = command(host, "dotnet", "run", "--project", "Development", "--", "/tmp/work", check=False)
            print(slot, run.returncode, [line for line in run.stdout.splitlines() if line.startswith("cohesive.check/v1 ")])
PYTHON
```

The CLI application stops at registration. The source application gets through all four checks. Neither observation counts as a successful check by an author.

## Unscored second-warehouse probe

This follow-up was selected after seeing the grades. Reconstruct the submitted applications in `U/archived` and the earlier 2 source in `X/archived` as above. Keep new outputs separate. Use the same real membership table and a trusted identity for the second site.

```sh
export U X DB SRC
python3.13 - <<'PYTHON'
import os
from pathlib import Path
from registration_results import other_warehouse
root = Path(os.environ["U"])
prior = Path(os.environ["X"])
for name, work in [
    ("reference", root / "reference"),
    ("355-2-source", prior / "archived/2-source"),
    ("1-cli", root / "archived/1-cli"),
]:
    print(name, other_warehouse(work, Path(os.environ["DB"]), Path(os.environ["SRC"]),
                                root / "followup" / name))
PYTHON
```

An initial fixture check used `reviewer`, whose token is fixed to `local`. The reference correctly denied that call with 403. The probe uses the `remote` identity whose token names `other`, with an active membership and control permission there. It never changes the scored panel.

For [scope observations](scope-observations.json), replay the original `control.scope` alone, without the extra pause. Before each `Pause.reserve` call, read `SELECT partition_key, paused FROM public.<table> ORDER BY 1` from the isolated fixture. The tables for 1 source, 1 CLI and 2 source are respectively `cohesive_partner_commitment_policies`, `cohesive_partner_commitments` and `cohesive_partner_commitment_policy`. These implementation-specific observations are diagnostic only. Ports 5088 and 5089 serve local, port 5090 serves other.
