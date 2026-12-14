# Matched Gemini 4 Neon diagnosis on Cohesive v3 and v4

[Issue #244](https://github.com/cohesivesystems/cohesive-evals/issues/244) follows [the six-arm 60K study](../neon/README.md). Neon reached the budget in all six Cohesive sessions there. Did grouped dependency storage reduce the work needed to diagnose and repair the same application?

## Findings

**The matched trials show no consistent advantage for grouped v4.** Each layout used fewer charged tokens in three pairs. V4 used more shell output in five of six pairs. The earlier 35% decrease in median shell bytes disappeared once the inputs and SDK were matched. Only one session finished within budget, so these costs describe work through the stop and cannot estimate time or tokens to completion.

| Measure | Default v3 | Grouped v4 |
|---|---:|---:|
| Faulty files repaired | 2/4 | 1/4 |
| Clean files preserved | 2/2 | 2/2 |
| Passing submissions | 4/6 | 3/6 |
| Submitted diagnoses | 0/6 | 1/6 |
| Budget stops | 6/6 | 5/6 |
| Median input LOC | 77.5 | 77.5 |
| Median charged tokens | 235,767.5 | 222,902 |
| Median charged tokens before last request | 184,048.5 | 189,783 |
| Median shell bytes | 178,588 | 183,967 |
| Median thinking tokens | 12,709.5 | 14,157 |
| Total charged tokens | 1,373,179 | 1,362,650 |

The combined 2,735,829 charged tokens include 2,445,892 uncached input and 289,937 output, including 163,608 thinking tokens. Another 8,823,991 cached input tokens were excluded. The median within-pair change (v4 minus v3) was −948.5 charged tokens and +19,019.5 shell bytes. V4 used 0.8% fewer charged tokens in aggregate. The first crossing can dominate a comparison. On pair 2, v4 had used 28,989 more tokens than v3 before the last request but ended 34,996 below v3.

| Pair | Confirmed faults | LOC | First layout | v3 charged | v4 charged | Behavioral outcome |
|---|---|---:|---|---:|---:|---|
| 1 | Clean | 80 | v3 | 250,294 | 271,869 | Both unchanged |
| 2 | Move and rollback | 80 | v3 | 239,758 | 204,762 | Both faults remained on both layouts |
| 3 | Clean | 73 | v4 | 246,600 | 242,567 | Both unchanged |
| 4 | Order and arrival | 75 | v3 | 202,393 | 204,529 | Both faults remained on both layouts |
| 5 | Arrival and move | 75 | v4 | 202,357 | 197,881 | Both repaired |
| 6 | Order and rollback | 88 | v4 | 231,777 | 241,042 | Only v3 repaired |

All 12 submissions built. Only three changed the source, and all three passed all checks. On pair 5, [v3](5/v3.cs) and [v4](5/v4.cs) both restored delivery of complete images. Each took 26 shell calls. V3 spent 18,594 thinking tokens and v4 spent 18,593. Only v4 submitted an answer, correctly locating both faults, predicting all four observations and supplying assertions that caught both assigned single faults. On pair 6, [v3](6/v3.cs) restored explicit ordering and atomic delivery. [V4](6/v4.cs) left both faults in place.

The remaining 11 sessions supplied no answer file. Their missing structured responses receive no diagnostic credit. We cannot tell whether Neon internally diagnosed those cases correctly. Only one pair differed in repair outcome, and only one differed in answer submission. Each source has just one observation per layout. A comparison focused on diagnosis would benefit from requesting a saved preliminary answer before edits and measuring when that file first appears.

## Design

Each of the six earlier Cohesive inputs supplies one pair. Both sides use the [same SDK feed](../readers/README.md#reproduce) from the earlier grouped arm, including the common replay build of Cohesive.Relations. The adapter defaults to individual dependency rows (v3). Calling GroupDependenciesByRoot() selects grouped storage (v4). The call is the entire difference in each pair. One earlier v4 file had that call on its own line. We placed it inline to preserve the same source lines in both variants. These are storage choices within a single SDK build. The earlier comparison also varied SDK builds, authors and cases.

The [assignment](../matched_cases.py) shuffles the six cases with seed 244. Each layout goes first on one clean case and two faulty cases. Three workers run independent conversations in pairs 1 then 5, 2 then 6 and 3 then 4. Each pair runs sequentially. The same four unconfirmed leads, offline project, SDK documentation, container and [blind task](../blind/task.md) are provided. The [controller](../matched_neon.py) gives every session 45 minutes or 200,000 uncached input plus output tokens, including thinking. It retains the first crossing and discards unexecuted calls. The 60K study is a historical comparison. The new prompt states the larger budget, so truncating these runs at 60K cannot reproduce the earlier decisions.

Before dispatch we verified both clean baselines and all assigned symptoms for each pair on PostgreSQL and MongoDB. A clean case reuses its baseline trace. The [grader](../matched_report.py) checks the same four observations and 16 behavioral checks as the earlier study. We also ran each fault alone on every baseline to evaluate the submitted assertions. These 48 single-fault executions use no model calls. A clean file can pass behavior without any diagnosis. Missing answers, incorrect answers, regression coverage and executable outcomes are recorded separately in [results.json](results.json).

## Reproduction

Follow the [Neon prerequisites](../neon/README.md#reproduction) including the neon_python shell function, pinned controller, PYTHONPATH, Docker, SDK and cloc. From relations/sequence/materialized-view use absolute R and CAL paths and a fresh X. The third loop sends 12 live tasks to Google. Keep logs and raw artifacts outside Git. For each loop, wait for successful workers before continuing.

```sh
mkdir "$X"
for i in 0 1 2; do
  neon_python twelve/authors/matched_cases.py "$X" "$R" "$CAL" --lane "$i" 3 &
done
wait
neon_python twelve/authors/matched_neon.py "$X" "$R" "$CAL"
for i in 0 1 2; do
  neon_python twelve/authors/matched_cases.py "$X" "$R" "$CAL" --lane "$i" 3 --isolated &
done
wait
for i in 0 1 2; do
  neon_python twelve/authors/matched_neon.py "$X" "$R" "$CAL" --lane "$i" &
done
wait
neon_python twelve/authors/matched_report.py "$X" "$R" "$CAL"
neon_python twelve/authors/matched_report.py "$X" "$R" "$CAL" --output "$X/results"
```

This run overlapped isolated checks and grading with the live sessions. The reporter can grade completed submissions incrementally. With --output it verifies the plan, reconciles usage against each event stream and checks hashes before writing the paired inputs, submissions and results. No API key is needed for either reporting step.
