# Stage 2 · Partial delivery calibration

**All 16 first-check drafts passed all 19 obligations.** Every final matched
its draft byte for byte. Every submission preserved all ten inherited checks,
passed three feature checks and six interaction checks. No defect or repair
was observed. The experiment cannot rank stacks by defect rate.

[Method](METHOD.md) · [Input manifest](manifest.json) · [Scores](scores.json) ·
[Drafts and finals](submissions)

## Effort

Four GPT-6.2 Sol sessions per stack, all completed within budget. Changes are
median physical lines added plus removed relative to each stack's own starter.
One trial counts once even when draft and final both pass.

| Stack | Passing drafts | Passing finals | Distinct finals | Lines changed | Regions | Median charged tokens |
|---|---:|---:|---:|---:|---:|---:|
| Conventional C# | 4/4 | 4/4 | 1 | 6 | 1 | 9,204.5 |
| Cohesive C# | 4/4 | 4/4 | 1 | 8 | 2 | 9,097.5 |
| Conventional TypeScript | 4/4 | 4/4 | 4 | 10 | 3 | 8,393.5 |
| Alchemy Domain | 4/4 | 4/4 | 2 | 8 | 3 | 11,610 |

Token totals across four sessions per stack follow. Charged tokens equal
gross tokens minus cached input. Output includes reported reasoning.

| Stack | Gross | Cached input | Output | Charged |
|---|---:|---:|---:|---:|
| Conventional C# | 412,187 | 375,590 | 5,822 | 36,597 |
| Cohesive C# | 429,964 | 393,207 | 4,960 | 36,757 |
| Conventional TypeScript | 416,877 | 385,550 | 4,365 | 31,327 |
| Alchemy Domain | 611,640 | 565,312 | 6,103 | 46,328 |

Cohesive cost 160 more charged tokens in total (+0.4%) and used fewer in
one of four blocks. Alchemy cost 15,001 more than conventional TypeScript
(+47.9%) and used more in every block. These are repeated trials on a
single reviewed starter per stack. The design cannot separate a framework
effect from the supplied starter, cache reuse or familiarity.

## What changed

The existing applications already persisted receipts, enforced exclusive
reservations and projected each accepted change. The new rule fit into a
small decision branch. The [conventional C# solution](submissions/1-Conventional-final.cs)
added a guarded switch arm. The [Cohesive solution](submissions/1-Cohesive-final.cs)
registered a transition and routed the command to it. All four retained
the existing state difference for history instead of adopting the reference's
typed receipt emission. The [Alchemy solution](submissions/1-alchemy-final.ts)
reused the existing Delivered event and the [conventional TypeScript example](submissions/1-conventional-ts-final.ts)
shared logic with whole delivery.

The next task should force a change to the reservation rule itself.
Transferring an in-transit load must check a replacement, preserve the
previous assignment in history, and release only the correct vehicle on a
retry. Keep cumulative lineages and report repeated input hashes.
