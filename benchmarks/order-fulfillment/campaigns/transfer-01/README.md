# Matched fulfillment transfer study

[Completed Codex results and failure diagnosis](codex-results.md)

[Study #253](https://github.com/cohesivesystems/cohesive-evals/issues/253) tests whether the
[SDK discovery improvements](https://github.com/cohesivesystems/cohesive/issues/788)
carry into application development. Keep the [isolated screen](../../../sdk-discovery/README.md)
and this study separate. The screen asks whether authors find and use native capabilities.
The application study measures working changes and maintenance effort.

The [fixed plan](../../../../experiments/fulfillment-transfer-v1.json) identifies six stacks,
two controller versions, three repeats, the requests and their input hashes. Seed 253 shuffles
model/repeat groups and stacks within groups. Each provider processes its own order. A repeat
carries one author's stack-specific changes forward in fresh controller sessions.

| Task | Starting point | Independent grade |
|---|---|---|
| Partial release | Held order with three remaining | 33 HTTP checks across two migrations and restart |
| Remainder | Apply the release patch, grant two and ship one | Two serial schedules and three races |
| Ranked picking | Apply the remainder patch and cancel through HTTP | 120-order cohort, ordered pages and restart |
| Dispatch view | Release code and a clone of the pre-cancellation database plus a control order | Committed and rolled-back writer changes, version preservation and resync |

All six arms receive the same business requests. The packet specifies runtime-specific build,
test and repeatable migration commands. A failed parent blocks its descendants. Ranked picking
does not gate dispatch. Each child starts from verified files and a restored database.
The evaluator replays the patch and performs the prerequisite operations, excluding any
experiments performed by the author on their private database. No repair is applied.

The two Cohesive arms have identical code, packages and tests. Both include the improved
packaged guides. Only cohesive-mcp announces and exposes the CLI and the read-only catalog.
There is no application export. This comparison measures the additional tools and announcement.
It cannot isolate the guides effect. The separate discovery screen includes the old guides.

## SDK coordination

Use the pinned catalog, docs and wire inputs in [qualification.json](../../../sdk-discovery/qualification.json)
from SDK PRs [760](https://github.com/cohesivesystems/cohesive/pull/760),
[798](https://github.com/cohesivesystems/cohesive/pull/798) and
[796](https://github.com/cohesivesystems/cohesive/pull/796).
Use the same prepared guides packages in both studies. Build required application adapters
from a Git archive with those patches. No active SDK worktree contents enter the study.
Record failure patterns and candidate revisions in the SDK audit. Evaluate new revisions as
separate cohorts. Never substitute rebuilt archives or a branch tip into a running repeat.

## Operation

Use Python 3.13, Docker, .NET 10.0.402 and the [controller prerequisites](../../tasks/driver/README.md).
The [input builder](../../tasks/driver/transfer_inputs.py) prepares a fresh local root for
a new cohort using the discovery inputs, an SDK Git checkout and the pinned local application
images. It does not dispatch models. A fresh pack can change adapter DLLs and archive hashes even from the same commits.
A second local build passed the startup checks with a different Cohesive tree digest.
The original six verified input trees and discovery artifacts are retained locally in
`.benchmark-runs/transfer-01`. Keep this directory private and outside version control. Review the generated
candidate plan, including any source changes, before starting a separate cohort. Use the original
prepared directory for an existing cohort.

Run from the repository root with absolute paths. The first command below is for a new cohort only.

```sh
export PYTHONPATH="$PWD"
driver=benchmarks/order-fulfillment/tasks/driver
python3.13 "$driver/transfer_inputs.py" "$new_root" "$sdk_repo" "$inputs"
```

The next commands consume provider quota. Run at most one process per provider per root.
Use --first to stop after the first scheduled slot. Completed slots are skipped on resume.
An interrupted session or setup failure needs investigation before another dispatch.

```sh
python3.13 "$driver/transfer.py" "$root" "$inputs" "$exec_server" codex
python3.13 "$driver/transfer.py" "$root" "$inputs" "$exec_server" claude
```

Summarize without a model call.

```sh
python3.13 "$driver/transfer_report.py" "$root"
```

Keep raw controller traces local. The grade and submitted tests are separate outcomes.
The stop threshold is 60,000 uncached input plus output tokens or 45 minutes. The final
usage event can cross the threshold. Retain the actual charge and stop reason. Gross tokens
include cached input. Each slot records before/after nonblank source lines, including comments,
for C#, JavaScript, TypeScript and SQL. Tests are separate. Net change can hide large rewrites.
The TypeScript fixtures include existing tests, so a passing test command alone does not
establish that an author added coverage. Use complete matched groups to compare stacks.
Always show blocked slots alongside medians for attempted changes.

[First completed trajectory](first-trajectory.json) is an initial pipeline check from
Claude on conventional TypeScript. Its own tests passed at each step. The ranked page
returned U+E000 in position 50 where the evaluator expected U+10000 by UTF-16 ordinal
order. The request says ordinal without specifying the encoding. Flag this ambiguity when
interpreting the result. The request and grader remain fixed during the cohort.
