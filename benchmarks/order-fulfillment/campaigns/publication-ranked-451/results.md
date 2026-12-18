# Warehouse ranked navigation results (#451)

Ranked lookup fixed the opening misses. It reduced complete-file reading on average, without a measured saving in charged tokens. Keep the feature opt-in while testing a shorter response and earlier test verification.

| Outcome | Standard | Ranked index |
|---|---:|---:|
| Official pass | 5/5 | 5/5 |
| Passing command observed during authoring | 4/5 | 3/5 |
| First and last saved suites passed replay | 4/4 | 3/3 |
| Final submitted suite passed replay | 5/5 | 4/5 |
| Median seconds to observed first pass | 114.8 | 125.1 |
| Median tokens immediately before / after first pass | 30,879 / 30,991 | 34,879 / 35,022 |
| Median charged tokens at stop | 41,614 | 41,770 |
| Median gross tokens including cache | 695,886 | 578,687 |
| Median authoring seconds | 160.9 | 201.0 |
| Median net production / test LOC | 32 / 200 | 33 / 258 |
| Median official database reads | 13,703 | 13,706 |

All ten GPT-6.2 Sol sessions stopped on a usage update crossing the 40,000 uncached input plus output budget. Actual charges ranged from 40,029 to 47,211. The ceiling constrains final usage. Gross usage includes cached input. Test size, elapsed time and coverage varied widely.

## First successful command

| Repeat | Standard seconds | Ranked seconds | Standard tokens before / after | Ranked tokens before / after |
|---|---:|---:|---:|---:|
| 1 | 111.7 | 120.5 | 29,437 / 29,579 | 30,016 / 32,310 |
| 2 | 118.0 | — | 32,321 / 32,402 | — |
| 3 | 89.9 | 125.1 | 26,673 / 27,743 | 36,510 / 36,637 |
| 4 | 146.7 | 143.1 | 36,152 / 37,049 | 34,879 / 35,022 |
| 5 | — | — | — | — |

Dashes indicate no qualifying receipt. All three submissions without receipts passed final suite replay. Timing starts with the opening user item. Token readings bracket completion, with separate medians among successes. In the three complete pairs the median time difference was 8.8 seconds slower with ranking. Standard repeat 3 first passed with one delivery, then exercised five at 168.4 seconds and 34,842 / 34,994 tokens. Its ranked counterpart exercised five at first pass. These small samples and differing test scopes make a general speed claim premature.

## Navigation and activity

All five indexed authors used CLI navigation once. No author used MCP navigation. Each six-row response put both required PUT routes first and included the publication. In [#441](../publication-checkpoints-441/results.md) all five opening searches were empty. The historical comparison is descriptive. The fresh randomized comparison offers the combined ranked tool, source lines and cue against standard.

| Mean per session | Standard | Ranked index |
|---|---:|---:|
| Exact whole starter file bytes | 23,445 | 17,788 |
| Charged tokens in whole-file batches | 8,032 | 8,966 |
| Broad inspection tokens | 9,084 | 9,718 |
| SDK discovery tokens | 7,669 | 4,633 |
| Database inspection tokens | 7,731 | 7,296 |
| Edit tokens | 1,574 | 3,208 |
| Opening tokens | 264 | 2,743 |
| Mixed tokens | 5,303 | 4,896 |

Whole-file bytes fell 24%, while associated batch charges rose 12%. Exact matching misses partial reads. Batches include adjacent output. The inherited categories use usage-update boundaries, so the opening and discovery differences cannot be attributed solely to navigation. Whole-file metrics overlap the activity categories. See the [complete breakdown](activities.csv).

## A late test compilation regression

Nine receipts from seven sessions matched the retained snapshots. The only final failure was indexed repeat 4 (slot 6). Only the test program changed after a passing snapshot, which reproduced at 15,051 scans. Five single-argument calls to a helper with a params array used target-typed construction and produced CS8752. On a disposable copy, naming the element type explicitly at those five calls yielded a pass at 15,774 scans. The official grade and final build failure remain recorded. A useful next check is a clean build after a post-pass test edit, with the last passing snapshot available for comparison.

See [protocol and archived controls](README.md), [trial metrics](results.csv) and [pins](pins.json). Private source, transcripts and fixture rows are excluded.
