# Review reassigned warehouse work

[Issue #110](https://github.com/cohesivesystems/cohesive-evals/issues/110) · [Author packet](task.md) · [Independent grader](verify_moves.py)

Each participant starts with its own actual PostgreSQL archive and a native Elasticsearch snapshot containing its promoted alias, documents and versions. All three restored into fresh clusters. The evaluator compared the complete A, B and H documents and versions and read the pages through the cold application. The source manifests of the two native arms are identical.

The serial SQL writer moves line P020-0 from order P020 at A to P001 at B, reverses it and repeats the original move. Both orders cease to be complete tickets while the line is moved. The grader checks both full pages, the cutoff replacement at A, three stable distinct review items, and the unchanged version at H. It also exercises rollback, a same-parent rewrite, independent consumer outages, restarts and replay. The inherited app fails the review-list assertion with 404. Authoring limits carry forward unchanged.

| Frozen session | Reported tokens at cutoff | Review list | Post-session repair |
| --- | ---: | --- | --- |
| Conventional | 125,918 | 404 | Passed |
| Cohesive | 118,593 | 404 | Passed |
| Cohesive + MCP | 118,042 | 404 | Passed |

All three sessions stopped on the first usage report above 100,000 total tokens. Cached inputs count toward this limit. These sessions provide no evidence of a relative implementation advantage. Each session's final source patch, usage, trace and two-store archives are under its evidence directory.

Each repair captures the old and new order in the writer transaction and gives each committed move its own persistent identity. The review worker consumes batches of 64 and commits the review and its acknowledgement together. Search keeps its own dirty locations and pause state. A replay can deliver an event again while the review identity stays stable. Conventional reads the ordered review ledger with Npgsql. The native arms use a parameterless typed relation from [SDK #622](https://github.com/cohesivesystems/cohesive/pull/622).

All three repairs passed the real two-store check and the deferred-commit fault check. The latter held the review transaction open to failure while search caught up at both locations, then verified one pending event across restart and the same review after replay. The native bounded model traversed 120 reachable states and 1,200 edges. Both native arms passed 64 deterministic 32-step schedules and rejected an implementation that deduplicated by parent pair. This bounded result concerns the delivery model. The PostgreSQL and Elasticsearch evidence comes from the separate integration runs.

## Lean and Rust reference

The [maintainer qualification](lean-rust/SUBMISSION.md) restores both stores
from the Lean/Rust cutover run and exercises the same reassignment grader,
a failed review commit, pause during delivery and replay across batches.
It is separate from the frozen authoring sessions above.
