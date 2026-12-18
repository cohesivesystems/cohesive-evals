# Stage 22 · Building verification from scratch

All 16 GPT-6.2 Sol reviewers built checks that reproduced all 56 expected
observations in a fresh container. **Cohesive used 13.5% fewer charged
tokens** and reached correct output sooner in all eight matched pairs.
It also took more attempts to get there.

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Exact clean replays | 8/8 | 8/8 |
| Valid and fully correct final answers | 8/8 | 8/8 |
| Exact owner sets across both versions | 160/160 | 160/160 |
| Exact displayed names across both versions | 288/288 | 288/288 |
| Correct on first verification command | 0/8 | 0/8 |
| Verification commands with nonzero exit / total | 8/16 | 15/23 |
| Median seconds to first exact output | 50.9 | 44.2 |
| Median nonblank lines of saved code | 112.5 | 69.5 |
| Uncached input | 111,309 | 96,405 |
| Output | 17,530 | 14,996 |
| Total charged tokens | 128,839 | 111,401 |
| Median charged tokens | 15,817.5 | 13,926.5 |

## How reviewers verified the applications

Each reviewer received both unchanged versions, an ordinary library
project, offline dependencies and the [task](task.md). No sample runner,
worksheet or version adapter was supplied. Source review of the
[checks](checks/) found two consistent approaches.

* All eight [conventional reviewers](checks/Run-Conventional-2-1/Program.cs)
  seeded PostgreSQL, ran backfill, read documents and installed triggers
  to observe document writes during ApplyAsync. These observe writes,
  which reflect refreshes in these implementations. An implementation
  that suppressed unchanged writes could break that inference.
* All eight [Cohesive reviewers](checks/Run-Cohesive-2-1/Program.cs)
  read projected rows with PreviewAsync and queried AffectedRoots.
  This exercises the compiled plan offline. It does not test persistence.

Both approaches used the supplied code for each version. Seven events
involve inputs absent from stage 21. We accepted empty sets for those
events as specified in the task. Those seven entries per review are
structural answers, so the 56 observations include 49 executable probes.

Seven Cohesive reviewers first called the stage 21 plan for an absent
UnitName input. Each then attempted an edit using unavailable Python
and hit the same exception again. The eighth Cohesive reviewer and all
eight conventional reviewers initially relied on Python in the verification
script. All recovered in session. The common missing tool complicates
interpretation of the command counts. The SDK-specific difficulty was
deciding when to skip a change for a source the older plan never used.

## Matched observations

Each cell lists conventional C# first and Cohesive second. Time runs from
the user turn to the first successful verification command emitting the
complete correct JSON. It includes reading, coding, builds and execution.
Lines include all nonblank C# and shell lines, including embedded SQL.
Tokens include all uncached input and output through the final response.

| Block | Application / repeat | Tokens | Lines | Seconds |
|---|---|---:|---:|---:|
| 1 | 2 / 1 | 14,488 / 12,923 | 91 / 65 | 49.5 / 42.3 |
| 2 | 3 / 1 | 17,199 / 14,534 | 115 / 65 | 52.5 / 44.8 |
| 3 | 1 / 1 | 17,602 / 13,742 | 130 / 72 | 52.4 / 45.6 |
| 4 | 4 / 1 | 15,010 / 14,692 | 110 / 70 | 47.0 / 44.2 |
| 5 | 2 / 2 | 15,287 / 14,111 | 104 / 82 | 52.4 / 44.3 |
| 6 | 1 / 2 | 15,601 / 13,308 | 110 / 88 | 54.4 / 39.7 |
| 7 | 4 / 2 | 17,618 / 14,365 | 116 / 69 | 49.3 / 46.3 |
| 8 | 3 / 2 | 16,034 / 13,726 | 119 / 69 | 49.4 / 42.8 |

The [earlier executable cohort](../executable/README.md) used 101,203
and 60,457 tokens respectively, a 40.3% advantage with a supplied
harness. This comparison also required saving a reusable check and
printing a specific result. The difference between cohorts cannot isolate
the cost of removing the harness. Four application pairs repeated twice
on one model give limited evidence about other tasks or human reviewers.

## Evidence

The [protocol](protocol.md), [manifest](manifest.json) and
[build controls](controls.json) fix the paired inputs and limits. The
[replay](replay_checks.py) runs each saved entry point in a new offline
container, with an empty database for conventional C#. The
[collector](scratch_results.py) reconciles private session usage and
source hashes with [individual grades](reviews.json) and the
[summary](summary.json). Raw traces stay local. Run check_scratch.py
with the study modules on the Python path to verify the archived evidence.
