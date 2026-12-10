# Constrained picking plans

[Contract](task.md) · [Issue #120](https://github.com/cohesivesystems/cohesive-evals/issues/120) · [Independent subset oracle](plan_oracle.py)

Three cold warehouse checkpoints retain the closed forecast for P016 and eight open, scored orders. Each checkpoint records the actual external scores, source hashes and archive digest. The development runs used the same 40-minute picking capacity, model, 100,000-token authoring budget including cached input and 45-minute time limit. The two native arms had identical starting source. Only the MCP arm had the nine semantic tools.

| Arm | Frozen submission | Qualified reference |
|---|---|---|
| Conventional | Wrote the dynamic-programming selector and transactional store. Build failed because the page reader lacked the requested transaction overload. | Reused that store, wired the endpoints and exposed the existing SQL page read inside its transaction. |
| Cohesive | Assignment read returned 404. | Same solver and transactional assignment code, reusing the existing typed picking relation inside the transaction. |
| Cohesive + MCP | Assignment read returned 404. | Same native source and SDK as the code-only reference. |

All authors hit the token cap. The post-session implementations passed the exact subset oracle on 32 random cost panels, a greedy counterexample and an equal-value tie. Holds, changed effort and a newer forecast invalidated pending proposals. Two concurrent approvals of the same pair produced one 200 and one 409. After restart, the winning approval replayed without adding assignments. Approvals take table locks to stabilize page membership and writer inputs. This workload measures correctness and includes no throughput comparison.

Both native references used the [published transaction reader](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-64e9799d). The first package set omitted the inherited Integrations dependency. The qualification and lockfile restores used the complete release. Eight focused PostgreSQL SDK tests passed, including uncommitted visibility, empty results and rollback. The two native model runs each exhausted 69 abstract states and 414 transitions, ran 64 deterministic schedules of 32 steps, and detected a deliberately partial commit. This verifies the bounded assignment model. Actual application atomicity was exercised separately through PostgreSQL and HTTP.

To reproduce a reference, use repair.py with the arm's checkpoint source, arm name, empty output path and downloaded SDK feed. Run verify_plans.py with the repaired source, the arm's evidence directory and an output file. The original source patches, token usage, grades and transcripts are in evidence/<arm>/session.
