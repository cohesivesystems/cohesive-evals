# Warehouse starter navigation results (#441)

Keep the prepared shell and test command. Revise search before making the starter index a default. All five indexed authors tried it, and all five opening searches returned zero matches. We found no reduction in token use or whole-file reading.

| Outcome | Standard | Indexed |
|---|---:|---:|
| Independent official pass | 5/5 | 5/5 |
| Observed first pass | 5/5 | 4/5 |
| First checkpoint replay | 5/5 | 4/4 |
| Last checkpoint replay | 5/5 | 4/4 |
| Final participant suite replay | 5/5 | 4/5 |
| Median seconds to first pass among successes | 130.9 | 103.9 |
| Median charged tokens before / after first pass | 33,857 / 35,000 | 35,377 / 36,007 |
| Median final charged tokens | 40,833 | 40,914 |
| Median gross tokens including cache | 674,997 | 680,749 |
| Median session seconds | 160.0 | 163.6 |
| Median net production / test LOC | 31 / 148 | 32 / 145 |
| Median official reads | 13,715 | 13,695 |

All ten sessions ended on a usage update crossing 40,000 uncached input plus output tokens. Final charges mask differences in how the budget was spent. Timing begins with the opening user item. Charges surrounding the command are two separate medians, since there is no exact token count at test completion.

## Matched outcomes

| Repeat | Standard first pass (s) | Indexed first pass (s) | Standard tokens before / after | Indexed tokens before / after |
|---|---:|---:|---:|---:|
| 1 | 134.8 | Missing | 35,957 / 36,101 | Missing |
| 2 | 130.9 | 103.1 | 34,839 / 35,000 | 36,560 / 36,716 |
| 3 | 107.1 | 100.9 | 33,857 / 34,008 | 34,194 / 34,355 |
| 4 | 138.4 | 150.6 | 33,049 / 35,299 | 39,392 / 39,544 |
| 5 | 110.2 | 104.6 | 29,795 / 29,938 | 33,552 / 35,297 |

In the four complete pairs the median within-pair difference was 5.9 seconds faster with the index. Both surrounding token readings were higher in each indexed run. Suite scope differed. In repeat 2 the indexed first pass exercised one location and the final suite expanded to four. Excluding that pair leaves three differences of −6.2, +12.2 and −5.6 seconds. Five pairs on one task cannot establish a general speed advantage.

Indexed repeat 1 passed the official grader with 113 net production LOC and no test project. The author retrieved whole files, built a custom database and reflection probe, read SDK XML and rewrote the command handler. No successful suite was lost. Six of nine passing authors changed files after their last receipt. All nine final suites still passed. Eleven receipts matched retained digests across nine sessions. First and last replay used distinct source trees in two sessions.

## Inspection and adoption

| Mean per session | Standard | Indexed |
|---|---:|---:|
| Exact starter file bytes returned | 20,325 | 30,308 |
| Charged tokens in whole-file batches | 8,030 | 9,227 |
| Broad inspection tokens | 7,756 | 11,252 |
| SDK discovery tokens | 8,436 | 8,210 |
| Database inspection tool tokens | 7,461 | 3,853 |
| Mixed activity tokens | 3,218 | 6,238 |

These diagnostics overlap. Indexed returned 49% more complete-file bytes on average. Mixed commands complicate comparisons by activity. The comparison tests the optional tool and cue together. All navigation went through the CLI, so this provides no separate estimate for MCP.

Seven of twelve navigation pages were empty. The lookup checks one contiguous substring per field. Authors combined route, stock, scanner and publication keywords into one search. Four recovered with shorter queries. The fifth also missed with a type and a registration name. Preserve exact route and symbol matches, then rank individual terms across related fields and show a bounded set of nearby alternatives. Replay the failed searches and unrelated negative controls before spending another authoring budget.

See [protocol and reproduction](README.md), [trial metrics](results.csv) and [activity totals](activities.csv). No source checkpoints, participant code, transcripts or database contents are included.
