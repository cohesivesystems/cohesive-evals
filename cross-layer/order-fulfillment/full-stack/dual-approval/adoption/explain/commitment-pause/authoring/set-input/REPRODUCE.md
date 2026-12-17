# Repeat the input assignment trial

Follow the [response mapping setup](../operation-results/REPRODUCE.md). Set `U` to the sealed #377 run with its starter and CLI. Its private traces and candidate trees are required only for the matched report. Keep the same absolute paths for `Q`, `DB`, `SRC`, `BIN` and module search path. Use a fresh `work` directory.

```sh
gh release download eval-commitment-c7d94e56 -R cohesivesystems/cohesive -D "$work/feed"
T="$work/run"
args=("$T" "$U" "$DB" "$SRC" "$BIN")
python3.13 "$Q/set_trial.py" stage "${args[@]}" --feed "$work/feed" || exit 1
python3.13 "$Q/set_trial.py" gate "${args[@]}" || exit 1
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$T" "$U" "$work/feed" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
```

The trial used `pin` once before dispatch. Preserve the published assignment. The next block starts **four paid turns**. Grade only after each slot freezes. Keep the private grades outside all participant mounts.

```sh
python3.13 "$Q/set_trial.py" start "${args[@]}" || exit 1
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/set_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/set_trial.py" report "${args[@]}"
```

To regrade without new turns, use the public patch procedure in the guide setup with this starter and these results. Use clean output paths. Keep the second-site check separate.

## Assignment controls

For both clean starters, use `second_site.apply` with the [#377 text patches](../optional-reads/submissions/) for 1-cli and 2-source. In PartnerCommitments.cs remove only the first argument of the single Set targeting Paused. The IDs end in `/paused` and `/set-paused`, respectively. Check that the resulting files match across SDKs.

Use `registration_trial.compiled_host` with the validation environment. On the earlier SDK require a compiler failure in PartnerCommitments.cs. On the new one use `sandbox` and `export(host, 0)` to verify all service checks. Regrade the upgraded trees separately with `registration_trial.grade` and `second_site.other_warehouse(..., recheck_first=True)`.
