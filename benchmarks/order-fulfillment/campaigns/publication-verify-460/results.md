# Automatic late verification results (#460)

**The automatic final replay found two regressions. Neither produced a visible compiler failure during authoring.** Keep the independent replay. For the next experiment, reserve part of the existing budget for a full suite and repair after edits, including edits made outside a login shell.

| Outcome | Standard | Ranked navigation |
|---|---:|---:|
| Official application pass | 5/5 | 5/5 |
| Successful publication-test observed during authoring | 5/5 | 2/5 |
| Last passing suite reproduced | 5/5 | 2/2 |
| Test files different from last passing snapshot | 5/5 | 0/2 |
| Final suite passed on fresh restore | 3/5 | 4/5 |
| Final build failure | 1 | 1 |
| Final behavioral failure after successful build | 1 | 0 |
| Median seconds to first observed pass | 116.0 | 111.5 |
| Median charged tokens before / after first pass | 31,389 / 31,578 | 32,879 / 33,019 |
| Median charged tokens at stop | 41,413 | 40,940 |
| Median gross tokens including cache | 547,292 | 588,926 |
| Median authoring seconds | 177.9 | 168.5 |
| Median net production / test LOC | 30 / 214 | 30 / 197 |
| Median official database reads | 13,697 | 13,687 |

Each arm received automatic builds and final replay. The randomized comparison measures ranked navigation availability. It cannot isolate the effect of verification. In [#451](../publication-ranked-451/results.md), 9/10 submitted suites passed and one of seven previously passing suites regressed. Here 7/10 passed and two of seven regressed. Cohorts are small and independent.

## Did feedback reach the author?

Two recorded commands returned a clean build message, one per arm. Both compilations passed. Ranked repeat 1 also ran publication-test in that command, so the compile duplicated work. The shell preserved the behavioral failure and the author later passed twice. Standard repeat 3 printed a scan count outside the supported receipt path, and the automatic build confirmed compilation. There were zero recorded automatic compiler errors, timeouts or missing projects. These counts measure visible messages. They cannot establish whether a check completed after the controller stopped listening.

All nine passing receipts reconciled with private source snapshots. First and last snapshots replayed successfully in all seven sessions with a receipt. The final replays showed three distinct problems.

- **Standard repeat 5** had malformed C# string interpolation in the submitted test program. The saved version passed. After the pass, the last completed shell command read source. No diagnostic for the final edit reached the author before budget interruption.
- **Standard repeat 4** added an assertion requiring a nonempty result after the scanner set available stock to zero. A diagnostic copy confirmed zero eligible entries. The last edit was a file change without another completed shell check. Compilation alone cannot detect this assertion failure.
- **Ranked repeat 5** failed with CS8602 on the nullable database name during initial test development. No prior suite had passed, so the check was never armed.

The two post-pass regressions changed only test code. No checkpoint replaced a submission. A future check could use a controller-side snapshot and validate the full suite before releasing the remaining budget for corrections. Keep the final application and test grades independent.

## First observed pass by repeat

| Repeat | Standard seconds | Ranked seconds | Standard tokens before / after | Ranked tokens before / after |
|---|---:|---:|---:|---:|
| 1 | 99.1 | 111.1 | 31,359 / 31,502 | 28,934 / 29,075 |
| 2 | 122.0 | 111.8 | 33,390 / 35,640 | 36,823 / 36,963 |
| 3 | 89.1 | — | 27,169 / 28,630 | — |
| 4 | 116.0 | — | 31,389 / 31,578 | — |
| 5 | 131.5 | — | 35,289 / 35,468 | — |

Time starts at the opening user item. Charges are the surrounding usage updates. Dashes indicate no qualifying receipt. Ranked repeats 3 and 4 passed on final replay. Only two pairs have timing on both sides, and the directions differ. All ten sessions stopped at the first usage update crossing 40,000 uncached input plus output tokens.

## Inspection

All five opening CLI queries returned both expected PUT routes first and included the publication. Two later searches for SDK symbols returned empty starter pages. No author used MCP navigation. A no-match response could point to SDK symbol lookup.

| Mean per session | Standard | Ranked |
|---|---:|---:|
| Whole-file source bytes | 28,039 | 35,192 |
| Tokens in whole-file batches | 8,653 | 8,603 |
| Broad inspection tokens | 9,830 | 9,701 |
| SDK discovery tokens | 6,141 | 6,428 |
| Database inspection tokens | 5,755 | 5,419 |

One ranked session returned 81,560 bytes of complete starter files. Median whole-file bytes were 30,919 standard and 27,453 ranked. Complete-file measures exclude partial or modified text and overlap activity groups. These results do not establish consistent token savings.

See [protocol](README.md), [trial metrics](results.csv), [activity accounting](activities.csv) and [frozen inputs](pins.json).
