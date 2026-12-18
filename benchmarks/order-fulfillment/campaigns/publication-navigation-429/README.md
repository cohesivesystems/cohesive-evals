# Publication test timing and navigation

[Experiment #429](https://github.com/cohesivesystems/cohesive-evals/issues/429) · [Preparation #427](https://github.com/cohesivesystems/cohesive-evals/issues/427) · [Trials](results.csv) · [Activity](activities.csv) · [Order](order.json) · [Pins](pins.json)

## Findings

Both arms passed all independent application grades. Guided authors avoided two common shell failures. The combined tooling and guide did not reduce median time or charged usage to a passing five-edit test.

| Measure | Standard | Guided |
|---|---:|---:|
| Independent application passes | 5/5 | 5/5 |
| Observed successful test command | 5/5 | 4/5 |
| Observed pass with five-delivery evidence | 4/5 | 4/5 |
| Final participant suite on fresh restore | 3/5 | 4/5 |
| Median first successful command (s) | 105.0 | 113.8 |
| Median adjacent charges at first successful command | 31,273 / 31,466 | 35,017 / 36,009 |
| Median first pass with five-delivery evidence (s) | 106.6 | 113.8 |
| Median adjacent charges at that pass | 30,494 / 31,474 | 35,017 / 36,009 |
| Median final charged tokens | 40,812 | 41,159 |
| Median gross tokens | 751,464 | 618,834 |
| Median net production / test LOC | 30 / 164 | 32 / 178 |
| Median official scan entries | 13,698 | 13,697 |

The first-pass medians include only observed successes. Three pairs had five-delivery passes on both sides. Guided was faster in one and used fewer tokens at the following notification in one. All ten turns stopped at the token limit. The capped totals and small sample preclude a general cost claim.

### What the command measured

Both arms received [the same instructions](testing.md) and the read-only [publication-test](publication-test) executable. It builds the application and one executable .NET 10 test project separately, runs the test and requires one positive PUBLICATION_SCANS total at or below 48,000. A missing project, build failure, test failure, invalid report and budget failure have distinct outcomes. Only the independent evaluator enforces the complete task. It verified five records, two injected search failures and the scan allowance on every submission.

First success requires an observed command completion with exit zero and a valid receipt. Time runs from the opening user item to completion, including any edits in the same shell command. The two usage columns are cumulative uncached input plus output at the immediately preceding and following controller notifications. They are separate observations, not an exact meter at completion. Missing milestones stay empty.

The shell runner trusts the suite's measured count and cannot establish edit coverage. Standard slot 4 passed after two edits at 97.279 seconds and 5,457 scans. Its frozen suite expanded to five edits and passed replay. There is no later recorded command success for that slot. The sensitivity analysis excludes this partial run. The other eight successful authors had AssertDelivered(5) in the recorded commands before their first successful completion. We reviewed those commands for delivery checks and meter usage. This textual signal is specific to these submissions. It cannot replace independent grading.

### What changed after the first pass

- Standard slot 3 added a page check. Two damaged interpolated strings broke compilation. Restoring both on a private copy yielded a pass at 11,169 scans.
- Standard slot 8 introduced a local args variable in a top-level test program. Renaming it fixed CS0136 and the replay passed at 13,457 scans.
- Guided slot 9 expected 50 eligible orders even after stock at W1 fell below one unit. Expecting an empty page for that edit yielded a pass at 14,738 scans.

These diagnostic corrections did not change results. No submission used enable_seqscan=off. All ten used the publication template. The opt-in author restore now runs VACUUM ANALYZE before author access and cloning, matching the grader. The reference passed at 13,731 and 13,724 scans. Historical checkpoints remain unchanged. The prior [#426 investigation](../publication-first-426) used a different protocol, so it is not a randomized control for these shared changes.

## Source inspection

Guided sessions mounted Bash in place of dash and ripgrep 14.1.0, and received [the compact navigation guide](navigation.md). Standard retained the original shell and packet without the map. All five standard sessions hit missing rg, four had literal brace paths and all five returned the full order contract heading. Guided had zero of each.

| Mean per session | Standard | Guided |
|---|---:|---:|
| Broad inspection tokens | 10,142 | 6,182 |
| SDK discovery tokens | 5,509 | 6,572 |
| Database inspection tokens | 5,743 | 8,386 |
| Bytes in complete starter C# files returned | 14,161 | 22,061 |
| Tokens in batches returning complete starter files | 3,815 | 6,962 |

The earlier inspection classifier includes shell listings and log reads. The additional whole-file metric matches unchanged starter file bodies exactly in command output, once per file per command. It misses partial and edited files. Batch tokens can include adjacent output, and mixed groups are separate. These measures overlap. Guided slot 1 returned ten complete files across six distinct files. Bash made broad multi-file reads easier. The experiment cannot attribute changes separately to Bash, rg or the guide.

Keep the prepared database and test command. Prioritize preserving the last verified test project when authors make additional edits. For a follow-up, hold shell tooling fixed and compare a route and symbol index with the current full-file suggestion. Evaluate against unseen changes.

## Reproduction

Use the Python paths, Docker images and exec server from [#421](../publication-defaults-421). Set PRIOR to its private archive and ROOT to a new directory. Copy PRIOR/standard-prompt.txt to ROOT. Extract /bin/bash from the pinned SDK image to ROOT/shell/bash. Extract /usr/bin/rg from the Ubuntu noble arm64 ripgrep 14.1.0-1 package to ROOT/shell/rg. Mark both executable. The harness checks both hashes. The guide and tools are external to the writable starter. No author data is copied from earlier sessions.

```sh
python3.13 qualify_navigation.py "$ROOT" "$PRIOR"
python3.13 navigation.py "$ROOT" "$BINARY" prepare
python3.13 navigation.py "$ROOT" "$BINARY" batch
python3.13 outcomes.py "$ROOT" replay 0 1 2 3 4 5 6 7 8 9
python3.13 outcomes.py "$ROOT" report
python3.13 -m unittest discover -s .
```

The batch requires authorization for new private model sessions. Dispatch five shuffled pairs with GPT-6.2 Sol, 45 minutes and 40,000 charged tokens each. The same 2c9eb077 application packages, c3d728e6 discovery deployment, frozen stores, HTTP contract, task and independent evaluator apply throughout. Replay and reporting consume already frozen evidence and do not dispatch authors.
