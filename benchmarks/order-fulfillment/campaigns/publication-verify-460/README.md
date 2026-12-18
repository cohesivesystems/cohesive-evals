# Automatic verification of late warehouse test edits (#460)

Repeat the five standard and five ranked [#451](../publication-ranked-451) trials with automatic verification in both conditions. Keep the paired order, application, SDK, prompts, prepared database and usage policy fixed. Differences against #451 are historical. The paired comparison measures access to ranked navigation with verification enabled.

## Checks

After publication-test succeeds in /work, it records a fingerprint of the tests directory outside the workspace. A login shell exit hook checks for added, deleted or changed files, excluding bin, obj and .git directories. On change it rebuilds the test project from a clean temporary copy with a 90 second build timeout. It reports the outcome and up to 1,600 bytes of build diagnostics in the shell output. It preserves command status, suppresses repeated diagnostics on unchanged inputs and never treats compilation as a passing suite. No automatic repair or rollback is applied.

The hook runs in the same offline container as the author. Its state and output are advisory. Edits through other tools are visible at the next login shell exit. Commands that bypass the hook, override traps, truncate output or run through the budget cutoff can leave no visible feedback. Test builds may run project build targets. The hook does not invoke the test executable. Time and model-visible output count within the existing turn budget.

After each frozen pair, the runner independently replays the final suites and the first and last passing checkpoints on fresh restores, serially. Identical first and last snapshots share a replay. Final replay is authoritative for participant tests. The official evaluator grades the submitted application independently.

## Reproduction

Use the Python paths and pinned environment from #451 with this directory and the #451 directory also on PYTHONPATH. Set PRIOR to the private #451 root and ROOT to a new private directory. BINARY is the same executable server. No prior participant source enters a new author session.

```sh
RUNNER=../publication-checkpoints-441
python3.13 -m unittest discover
python3.13 late_build.py "$ROOT" "$PRIOR"
python3.13 "$RUNNER/controls.py" "$ROOT" "$PRIOR"
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" prepare
```

The staging check uses the archived failing and passing sources privately on a disposable restore. It requires no check for a timestamp-only change, CS8752 for the broken edit, no duplicate message, a successful build after repair and a missing-project message after deletion. Both reference suites must also pass. Verify the resulting pins against the published file before authoring.

```sh
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" batch
python3.13 "$RUNNER/evidence.py" "$ROOT" report
```

The batch starts ten paid sessions. If independent replay is interrupted, use the runner's evidence.py replay mode with the affected slot numbers. Existing digest-matched outcomes are reused. Keep source, transcripts, staging copies, test logs and fixture data private.

See [the ten-session findings](results.md).
