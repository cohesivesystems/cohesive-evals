## Replay qualification

The typed query passed all 163 isolated page checks per scale, including every location through all four changes. It failed the frozen load thresholds in all six measured trials. Across 115,200 foreground reads, 114,867 failed, including 114,213 client timeouts. Of the responses with a page, 0 had a hash outside the frozen location's allowed pages. PostgreSQL also reported 53300 (too many clients) in the retained host logs. Read errors and visibility failures count against qualification. The client keeps issuing foreground requests on the original clock; the serial writer can fall behind when the database is saturated. Elapsed time includes this backlog. Client p99 includes timed-out attempts and is consequently close to the client timeout.

| Orders | Repetition | Failed foreground reads / 19,200 | GET p99 | Changes over 2 s / 6,000 | Unseen before supersession or probe deadline | Elapsed |
|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 1 | 19,092 | 6.00 s | 2,854 | 2,545 | 14.6 min |
| 100,000 | 2 | 19,078 | 5.97 s | 3,186 | 2,700 | 14.7 min |
| 100,000 | 3 | 19,129 | 5.99 s | 3,135 | 2,537 | 15.1 min |
| 1,000,000 | 1 | 19,190 | 5.99 s | 5,936 | 4,131 | 17.7 min |
| 1,000,000 | 2 | 19,189 | 5.98 s | 5,829 | 3,721 | 17.7 min |
| 1,000,000 | 3 | 19,189 | 5.99 s | 5,954 | 4,318 | 17.9 min |

**Early stop.** In every repetition and at both scales, the original SQL used an index-only scan on `pick_queue`. It visited 50 candidates initially and 58 after the shared SKU went out of stock (50 returned, 8 rejected). The typed plan returned the same 50 rows but sequentially scanned the order table, grouped all 100 local candidates, and fed 100 eligible groups initially or 92 after the shortage into the final sort. The outer `Limit` capped output only. At 1M, PostgreSQL can split the sequential scan among workers; the raw EXPLAIN row counts are per-loop averages.

The SQL plan probes one candidate's reservations at a time. The compiled graph joins and aggregates sets before ranking; the recorded plan also uses nested loops with many join-filter rejections. Both differences can contribute to the load result. These measurements apply to this graph, compiler revision, dataset and deployment. They do not isolate the cost of any single operator or rule out a different typed formulation.

[Original SQL results](../RESULTS.md) · [Paired plans, counters, errors and raw samples](evidence) · [Isolated controls](evidence/controls.json)
