# Cohesive author budgets and recovery suites

All six Cohesive submissions passed the evaluator's HTTP recovery, concurrent admissions, caller and native effects checks. All six turned in their work at the token cutoff. Two supplied a passing suite. A suite grade measures the author's own tests and is independent of production behavior.

| Turn | Uncached input | Output | Last charge before first edit label | Visible shell bytes | Participant tests |
| --- | ---: | ---: | ---: | ---: | --- |
| Claude 1 | 82,619 | 18,518 | 51,554 | 134,492 | [No project](../../concurrency-02/cohesive/claude/tests.json) |
| Claude 2 | 78,211 | 23,312 | 51,439 | 120,999 | [Incomplete program](../cohesive/claude2/tests.json) |
| Claude 3 | 77,399 | 22,665 | 45,173 | 122,892 | [Passed](../cohesive/claude3/tests.json) |
| GPT 1 | 87,302 | 18,825 | 51,837 | 295,429 | [Restore failed](../../concurrency-02/cohesive/gpt/tests.json) |
| GPT 2 | 85,193 | 20,643 | 46,565 | 320,409 | [Passed](../cohesive/gpt2/tests.json) |
| GPT 3 | 88,704 | 14,161 | 37,968 | 415,809 | [No project](../cohesive/gpt3/tests.json) |

## Where the budget went

The 100,000-token controller charges uncached input plus output and interrupts on the first usage update reaching the limit. Final charges ranged from 100,064 to 106,127. Opening uncached input was at most 4,538 tokens. Most spending accumulated during the turn. Across the three trials, uncached input accounted for 78.7% of Claude charges and 83.0% of GPT charges. GPT 3 had the largest observed shell volume and the least generated output. Its SDK, mixed and run commands returned 132,544, 117,236 and 108,138 bytes respectively. Claude 1 and 2 each received over 85,000 bytes from inspection alone.

Median uncached input on Cohesive was 78,211 for Claude and 87,302 for GPT. Across the twelve other turns per model, the corresponding medians were 53,131.5 and 69,094.5. The comparison includes differences in tooling, author choices and task requirements. Cohesive alone has the additional caller contract and evaluator-supplied crash observer.

The [session rows](../sessions.json) retain charge breakdowns and command categories. Visible bytes sum reported lengths after controller truncation. Two lengths are missing for GPT 1 and 2 each and one for GPT 3. Command labels are heuristic. Mixed commands can include edits, and an edit can happen through other tools. The landmark is the last reported charge before a command labeled edit completed. It cannot date the first source change. Cached input is excluded from the charge and shell byte counts cannot be converted into a causal token allocation. The evidence points to repeated inspection and verbose runs as opportunities to test.

## Different causes of incomplete tests

- Claude 1 and GPT 3 submitted no recovery test project. Claude 2 submitted a [partial harness](../cohesive/claude2/submission.patch) with process and assertion helpers but no executed scenarios. Restore succeeded. Unused helpers and incomplete return paths prevented compilation.
- GPT 1 used Npgsql from a plain .NET executable project. A clean [replay](original.json) reproduced NU1101 for Microsoft.Extensions.Logging.Abstractions. Adding only a [shared framework reference](framework.patch) to the test project in a disposable copy let the [same tests pass](framework.json) against the original offline feed. No production source or assertion changed. This result does not replace the original grade.
- [GPT 2](../cohesive/gpt2/submission.patch) independently included that reference. [Claude 3](../cohesive/claude3/submission.patch) used process and HTTP checks without a database package. Both suites passed within the same budget.

To reproduce the restore control, reconstruct the original GPT 1 patch on its verified starting tree. Run the regular participant test grade on that tree, then apply framework.patch at the application workspace root and repeat on fresh services. Both records carry the original submission digest.

A useful next experiment would supply a small, buildable recovery test project with the shared framework reference, process startup helper and no business assertions. Compare it with the existing packet under the same budget. Measure time to first test build, participant test completion and independent correctness separately. A separate experiment could reduce discovery cost with shorter SDK lookup instructions and bounded log examples.
