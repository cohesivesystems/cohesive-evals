# Conditional warehouse repair (#467)

Five fresh pairs compare the [#463 unconditional reserve](../publication-repair-463) with conditional repair. Both arms use the same ranked starter, SDK and discovery hosts, database preparation, automatic late builds and test runner. The opening prompt is identical. Both authors are asked to include SUBMISSION.md before the pause because earlier passing drafts often lacked it. Assignment and repeat order use seed 467. The combined policy changes cannot identify each component's effect separately.

## Decisions

Both controllers interrupt at the first usage update reaching 32,000 charged tokens or verify an earlier submission. They run publication-test in a clean offline copy with a fresh database. A single cumulative 40,000 charged token meter and 45 minute deadline cover the entire session. The request reaching a threshold can overshoot it. No independent grader evidence reaches the author.

- Unconditional always offers another turn when budget remains, including for a passed draft.
- Conditional stops on a clean pass with changed production and test C# files, one test project, and migration and test command markers in SUBMISSION.md. This is a file checklist and cannot prove adequate coverage or valid instructions. Application correctness and final suite replay remain independent.
- If only instructions are missing on a passing draft, ask for documentation only. Otherwise give the author a bounded list of changed files, project paths, diagnostic locations when available, and their own test output. Feedback is limited to 4,096 characters.
- In the conditional arm, detect the first change to source, tests or instructions at a recorded command, file edit or turn completion. Pause and verify a fresh snapshot once. Stop on a complete pass or return feedback with only the original balance remaining. A command interrupted by budget exhaustion can change files without completing. The final independent replay checks those files too. No automatic rollback is used.

## Reproduction

Use the #463 environment, adding the #463 and current campaign directories to PYTHONPATH. Set PRIOR to the private #463 root, ROOT to a new private directory and BINARY to the same pinned server. Run these commands from this directory.

```sh
RUNNER=../publication-checkpoints-441
python3.13 -m unittest discover
python3.13 conditional.py "$ROOT" "$PRIOR"
python3.13 - "$ROOT" <<'PY'
from pathlib import Path
import sys
from conditional import POLICIES
from controls import qualify
for name in POLICIES:
    qualify(Path(sys.argv[1]) / name, True)
PY
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" prepare
```

Compare pins and order, allowing bounded variation in reference scans. The batch command starts ten paid sessions with serial independent suite replays. The report command runs offline.

```sh
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" batch
python3.13 "$RUNNER/evidence.py" "$ROOT" report
```

Qualification additionally exercised private copies of the #463 slot 0 draft, the same draft with submission commands and the slot 4 broken final. The expected decisions were documentation only, preserve and repair. Keep participant code, fixture rows, logs, transcripts and private snapshots out of the published report.

See [the five-pair comparison](results.md).
