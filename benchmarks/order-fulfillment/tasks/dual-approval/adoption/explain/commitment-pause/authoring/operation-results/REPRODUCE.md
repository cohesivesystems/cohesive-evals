# Repeat the response mapping trial

Follow the [guide setup](../starter-guide/REPRODUCE.md). Set `U` to the sealed #370 run with its starter and CLI. Its private traces and candidate trees are required only for the matched report. Keep the same absolute paths for `Q`, `DB`, `SRC`, `BIN` and module search path. Use a fresh `work` directory.

```sh
gh release download eval-commitment-6fb796f0 -R cohesivesystems/cohesive -D "$work/feed"
T="$work/run"
args=("$T" "$U" "$DB" "$SRC" "$BIN")
python3.13 "$Q/response_trial.py" stage "${args[@]}" --feed "$work/feed" || exit 1
python3.13 "$Q/response_trial.py" gate "${args[@]}" || exit 1
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$T" "$U" "$work/feed" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
python3.13 "$Q/response_trial.py" replay "${args[@]}"
```

The replay checks #370's frozen tree and grades the unchanged patch with the updated SDK. The trial used `pin` once before dispatch. Preserve the published assignment. The next block starts **four paid turns**. Grade only after each slot freezes. Keep the private grades and replay outside all participant mounts.

```sh
python3.13 "$Q/response_trial.py" start "${args[@]}" || exit 1
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/response_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/response_trial.py" report "${args[@]}"
```

To regrade without new turns, use the public patch procedure in the guide setup with this starter and these results. Use clean output paths. Keep the second-site check separate.
