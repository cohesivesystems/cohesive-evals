# Warehouse verification and repair reserve (#463)

Repeat the five standard and five ranked [#460 sessions](../publication-verify-460) with an 80/20 authoring and repair policy in both arms. Reuse the seed, starter, SDK, task, shell, automatic late builds and independent grading. Add the same budget notice to both prompts. This is a paired navigation comparison under the new policy. Comparison with the previous cohort is historical and includes the notice.

## Handoff

The controller watches one thread-wide meter and the original 45 minute deadline. It requests interruption on the first usage update reaching 32,000 uncached input plus output tokens. It waits for acknowledgement and completion, charging any intervening usage. If the author finishes early the controller may start verification sooner. A request that consumes the full 40,000 allowance leaves no repair turn. Overshoot at either boundary is possible because usage arrives in discrete updates.

Copy the current working tree outside the participant mount without generated output. During the pause, run publication-test on that copy in a separate offline container with a freshly restored, prepared database. Keep the snapshot and outcome private. The author sees the result, at most 2,400 characters of diagnostics from their own tests, and the remaining balance. The same author and workspace get one more turn within the original deadline and cumulative budget. No independent grade is provided. There is no rollback or additional author session. The author can run tests again or finish early.

After submission, independently grade the application and replay the final and retained suites as in #460. First pass timing measures participant-issued publication-test commands. The separate verification run does not qualify as an author-issued pass. Elapsed session time includes the verification wait. The draft and final suite comparison includes all intervening edits and may be affected by test variability. Keep setup and missing-project outcomes distinct from behavioral failures.

## Local reproduction

Use the [#460 setup](../publication-verify-460/README.md), adding the #460 and current campaign directories to PYTHONPATH. Set PRIOR to the qualified #460 root, ROOT to a new directory and BINARY to the pinned server. From this directory run the preparation steps.

```sh
RUNNER=../publication-checkpoints-441
python3.13 -m unittest discover
python3.13 repair_phase.py "$ROOT" "$PRIOR"
python3.13 "$RUNNER/controls.py" "$ROOT" "$PRIOR"
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" prepare
```

Compare inputs with pins.json, allowing bounded reference scan variation. The batch command initiates ten paid GPT-6.2 Sol sessions and independent serial replays. The report command reconciles frozen logs locally.

```sh
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" batch
python3.13 "$RUNNER/evidence.py" "$ROOT" report
```

Private qualification also checked the participant verification callback on copied #460 slots 0, 7 and 8. The expected outcomes were a build failure, an assertion failure and a pass. Source snapshots, logs, transcripts, databases and participant patches remain private.

See [the ten-session findings](results.md).
