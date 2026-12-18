# Repeat the starter guide comparison

Use [the #369 setup](../second-site/REPRODUCE.md) with its original private run directory as `U`, including the clean starter, CLI, reference, controls and qualification results. The comparison uses the frozen #369 traces and candidate trees. Set `Q`, `DB`, `SRC`, `BIN` and the Python import path as in that campaign. Use absolute paths and a new scratch directory.

```sh
args=("$work/run" "$U" "$DB" "$SRC" "$BIN")
python3.13 "$Q/guide_trial.py" stage "${args[@]}"
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
```

The trial ran `guide_trial.py pin` before dispatch and committed the resulting assignment. Preserve those pins. The command below rechecks them and starts **four paid sessions**. Grade a slot only after its first submission is frozen. The grader uses separate containers, databases and output directories.

```sh
python3.13 "$Q/guide_trial.py" start "${args[@]}" || exit 1
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/guide_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/guide_trial.py" report "${args[@]}"
```

For regrading without authors, reconstruct each app from the sealed guide starter with `trial.apply`. Apply the decompressed export patch when present, followed by the public text patch. Check `trial.tool_digest` against `results.json` before invoking `verify_pause.grade`. Run `registration_results.other_warehouse` with a new output folder and `recheck_first=True` only when startup succeeded.

## Review the private traces

Match the SHA-256 in the published first grades. Use `measure.metrics` with its completed-command callback to count commands from one. Locate the first output containing the full text of that arm's stripped `DEVELOPMENT.md`. Identify the first submitted application edit by reviewing completed file changes and shell writes, excluding temporary projects and build products. A patch between commands is recorded against the preceding command count. For a shell command that edits the app, count only earlier commands.

Read the last `budget.Meter(CALIBRATION)` charge before the edit event, using `budget.token_update` over the trace in event order. Sum UTF-8 bytes of reported shell output through the preceding command. If no application edit occurred, report a null first edit and include all recorded command output up to the stop. Missing outputs are counted separately. This is a descriptive review of recorded events, not per-command billing.

## Separate registration confirmation

After grading, replay the development export for 1 CLI and 2 source with `registration_trial.compiled_host`, the same `VARIABLE` and `VALIDATION`, and `sandbox(host)` as in the [earlier procedure](../registration-trial/REPRODUCE.md). Use the frozen candidates without edits. Record the exit and the line prefixed `cohesive.check/v1`, including an early failure at registration. The normal migration smoke helper expects execution to reach the delivery-schema check and therefore cannot capture this early stop. Match the source tree digests to the first grades.
