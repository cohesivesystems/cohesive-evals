# Stage 21 · Expiration gaps and maintainability

**GPT understood the change on both stacks. Implementing it took more
work on the pinned Cohesive SDK in all eight matched pairs.** A second
start-based history had taken seven lines per Cohesive author in
[stage 20](../second/README.md). An exclusive end changed both the winning
value and the owners to refresh. All eight authors introduced a SQL view
and explicit transactional refresh logic. Conventional authors edited their
existing SQL and change handling.

The [requirement](requirement.md) applies only to equipment. If a new
offer starts at 20 and expires at 30, an assignment at 30 uses the live
catalog even if an older version had no expiration. Renaming this offer
does not affect that assignment. Deleting it can expose the older version
and requires a refresh. The [fixture](Expiry.cs.txt) checks that distinction
as well as inserts, extensions, shortened windows, moves, masked catalog
changes, rollback and retry.

## Comprehension and impact prediction

Sixteen independent read-only reviews used the original stage 20 code and
contract. Each reviewer answered the same [questions](questions.md) about
18 display probes and 10 change events before and after the proposed rule.
Implementation authors did not see the questions or answers.

| Exact observations across eight reviews | Conventional C# | Cohesive |
|---|---:|---:|
| Current displayed names | 144/144 | 144/144 |
| Current owner sets | 79/80 | 80/80 |
| Proposed displayed names | 144/144 | 144/144 |
| Proposed owner sets | 79/80 | 80/80 |
| Changed observations identified | 96/96 | 96/96 |
| Unchanged observations correctly excluded | 128/128 | 128/128 |
| Entire review correct | 7/8 | 8/8 |
| Charged tokens | 84,674 | 67,962 |

In conventional review 2-1, event 5, the reviewer omitted H from both
owner sets for a market transfer. That leaves the change classification
correct. The [answers](reviews.json) and [key](reading.json) show why
exact values and change detection need separate scores. Repeated questions
on four pairs of applications give little evidence of a comprehension
difference. These are agent results, with no human reviewers.

## Implementation effort

| Across eight independent authors per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Charged tokens to draft | 125,151 | 380,374 |
| Charged tokens for review | 86,549 | 76,752 |
| Total charged tokens | 211,700 | 457,126 |
| Median per session | 24,362.5 | 59,233 |
| Token budget stops during review | 0 | 3 |
| Added plus removed lines | 217 | 1,142 |
| Median changed lines | 21.5 | 141.5 |
| Changed regions | 49 | 46 |
| Median members added, edited or removed | 3 | 6 |
| Median final application SLOC | 564 | 241.5 |

Cohesive consumed 2.16 times the charged tokens and changed 5.26 times
the lines. The difference arose during drafting. All three capped reviews
were assigned executable checks and retained their last saved code.
The lower review total on Cohesive is budget constrained. Despite the
larger edits, the final Cohesive files remained shorter. The total number
of changed regions was similar.

| Starter | Review | C# tokens | Cohesive tokens | C# changed lines | Cohesive changed lines |
|---|---|---:|---:|---:|---:|
| 1 | build | 18,032 | 59,596 | 26 | 137 |
| 1 | exercise | 20,749 | 58,870 | 36 | 143 |
| 2 | build | 22,561 | 52,624 | 16 | 160 |
| 2 | exercise | 30,264 | 60,408 | 17 | 145 |
| 3 | build | 24,593 | 57,854 | 11 | 145 |
| 3 | exercise | 24,132 | 60,218 | 46 | 139 |
| 4 | build | 29,354 | 46,981 | 14 | 133 |
| 4 | exercise | 42,015 | 60,575 | 51 | 140 |

Charged tokens count uncached input plus output. Changes compare final
Search.cs with each starter. A changed signature counts as removal and
addition. Contracts, the SDK and offline probes are excluded. Compare the
[conventional submission](results/Conventional-1-1-final.cs) and
[Cohesive submission](results/Cohesive-1-1-final.cs) with the reviewed
[conventional](Conventional.cs) and [Cohesive](Cohesive.cs) references.

## Defects and measurement limits

| Frozen outcome | Conventional drafts / finals | Cohesive drafts / finals |
|---|---:|---:|
| Passed 77 checks and new-process readback | 1 / 1 | 6 / 6 |
| Unsupported SQL observation | 7 / 7 | 0 / 0 |
| Named failure at EV-11-1 | 0 / 0 | 1 / 1 |
| Runtime exception before expiration checks | 0 / 0 | 1 / 1 |

The [official grades](results/results.json) stay frozen. The primary named
failure persisted in the draft and final of Cohesive 2-2. The grader
recognized assignment reads only from the base table. This application
projected every assignment through a one-to-one SQL view. Applying the same
key and page checks to that view [passed both unchanged sources](view.json).
This is an observer false positive.

Cohesive 1-1 introduced a genuine regression that escaped executable review.
The concrete PostgreSQL ApplyAsync rejected an unrelated DispatchLabel
event in Load Search. The failure occurred on both checkpoints and is
classified as runtime, separate from the named behavioral endpoint.
[Changing just the dispatch](diagnosis.json) to use the
IMaterializedView interface on a copy of the final restored all 77 checks
and readback. That repaired copy is excluded from the original results.

The conventional SQL observer accepted an endpoint array but missed scalar
cutoffs with and without a Boolean flag. All 10 distinct unchanged sources
covering 14 blocked checkpoints passed the [separate replay](replay.json),
including cold readback. The diagnostic extension passed 20 standalone
observer checks. With the diagnostics there was one confirmed application
regression on Cohesive and none observed on conventional C#. The frozen
grades alone cannot estimate comparative escape rates.

## Interpretation and reproduction

The pinned SDK 80ee8a5a exposes AsOf with starts only. The next experiment
should add a nullable exclusive-end selector and derive both selection and
owner windows from it. Separately, test that unrelated change types are
handled consistently through the concrete and interface APIs. Keep this
baseline frozen. Four starter pairs and two correlated repetitions per
starter support descriptive comparisons only.

Use the [stage 20 environment](../second/README.md#reproduction), placing
this folder before the second folder on PYTHONPATH. PREVIOUS points to the
stage 20 run. The [protocol](protocol.md) retains the same budgets, feeds
and grade schedule. Run check_expiry.py to verify the published evidence
without dispatch. For local qualification use an empty RUN directory.

```sh
python3.13 check_expiry.py
set -- "$MATCHED" "$NATIVE_FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 - "$@" <<'PY'
import argparse
from pathlib import Path
import sys
from expiry import checks, editions
keys = ("matched", "locked", "matrix", "binary", "previous", "output")
args = argparse.Namespace(**dict(zip(keys, map(Path, sys.argv[1:]), strict=True)))
with checks():
    editions.qualify(args, True)
    editions.qualify(args, False)
PY
python3.13 expiry_faults.py "$NATIVE_FEED" "$MATRIX" "$RUN"
python3.13 expiry_study.py prepare "$@"
python3.13 expiry_study.py validate "$@"
```

Both references passed. All eight unchanged starters failed EV-21-1
after 71 inherited checks. The [four controls](faults.json) failed at
their assigned checks. Initial local qualification encountered naming
collisions in the reference and fixture, fixed before the implementation
packets were sealed. The first read controller import failed before any
dispatch. Correcting its module path enabled all 16 sessions.

For separately authorized replication, prepend the matched review directory
to PYTHONPATH only while running review21.py with BINARY, PREVIOUS, a fresh
reading directory and a fresh reviews directory. Run read_scores.py on
their parent. Use expiry_study.py live, grade and export with the six paths
above for fresh implementation sessions. This run graded pairs as they
sealed. Build the existing quality profiler before export. `replay_expiry.py`
takes the same six paths. The view and dispatch checks
use NATIVE_FEED, MATRIX and RUN and target the recorded incidents only.
Raw logs, workspaces and transcripts stay local.
