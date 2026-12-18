# Repeat the optional read trial

Follow the [response mapping setup](../operation-results/REPRODUCE.md). Set `U` to the sealed #373 run with its starter and CLI. Its private traces and candidate trees are required only for the matched report. Keep the same absolute paths for `Q`, `DB`, `SRC`, `BIN` and module search path. Use a fresh `work` directory.

```sh
gh release download eval-commitment-db76eb0b -R cohesivesystems/cohesive -D "$work/feed"
T="$work/run"
args=("$T" "$U" "$DB" "$SRC" "$BIN")
python3.13 "$Q/optional_trial.py" stage "${args[@]}" --feed "$work/feed" || exit 1
python3.13 "$Q/optional_trial.py" gate "${args[@]}" || exit 1
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$T" "$U" "$work/feed" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
```

The trial used `pin` once before dispatch. Preserve the published assignment. The next block starts **four paid turns**. Grade only after each slot freezes. Keep the private grades outside all participant mounts.

```sh
python3.13 "$Q/optional_trial.py" start "${args[@]}" || exit 1
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/optional_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/optional_trial.py" report "${args[@]}"
```

To regrade without new turns, use the public patch procedure in the guide setup with this starter and these results. Use clean output paths. Keep the second-site check separate.

## Separate preflight comparison

For each of the #373 and current clean starters, copy the tree to a temporary directory and apply only [the #373 second CLI text patch](../operation-results/submissions/2-cli.patch). Allow the development export to regenerate the snapshot. In the application replace `setting.Entity == null || setting.Entity.Paused == true` with `setting.Entity == null || setting.Entity.Paused`. Require exactly two replacements in `PartnerReservationEndpoints.cs` and one in `PartnerRecovery.cs`.

Use the same `registration_trial.compiled_host` with the validation environment and empty `registration_trial.sandbox` as the smoke check. Require a successful build. Run `dotnet run --project Development -- /tmp/work`, record the exit and the `cohesive.check/v1` report and compare to [the evidence](guard-check.json). These copies never enter a session or replace a frozen grade.

For [the live check](guard-live.json), require the same upgraded copy's `trial.tool_digest` to match `guard-check.json` before calling `verify_pause.grade(app, archive, previous, grades, None)` and `registration_results.other_warehouse(app, archive, previous, other, recheck_first=True)`. Both outputs use new private directories. No author sees them.
