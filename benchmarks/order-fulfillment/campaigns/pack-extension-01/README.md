# Pack extension across four fulfillment starters

[Task and controls](../../tasks/pack-extension/README.md) · [Frozen plan](../../tasks/pack-extension/freeze.json) · [Cohesive starter and package hashes](cohesive-inputs.json)

## Design

Five blocks each launch four concurrent, isolated Codex sessions in seeded order. Each session uses gpt-6.2-sol with a 45-minute limit and 60,000 uncached input plus output tokens. The controller stops on a usage update, so a final turn can overshoot. Every arm receives the same business contract, its own architecture instructions and its own starter. Each trial starts from a restored database. No previous trial's edits carry forward.

For Cohesive we froze the [enhanced package documentation from #293](../../../sdk-discovery/evidence/atomic-summaries-01/README.md) at ebc9922b on the 689adb2b runtime binaries, with the b77c7b00 discovery tooling and read-only CLI access. The application package bytes are checked against the prior experiment and the complete starter and CLI trees are hashed. This is a private benchmark freeze. No new public SDK version was released. MCP was disabled.

| Starter | Production lines | Test lines | Command approach |
|---|---:|---:|---|
| Cohesive | 913 | 124 | Process.Atomic, transitions, relation query and PostgreSQL binding |
| Native Alchemy | 449 | 54 | Shipment aggregate and PostgreSQL warehouse |
| Raw SQL Alchemy | 359 | 45 | Direct PostgreSQL transaction |
| Conventional C# | 535 | 3 | Domain code and Npgsql transaction |

The comparison measures the whole development setup. Differences in starter size, existing tests, language and required architecture all contribute. Five attempts per setup on one task give descriptive results only.

## Results

[All 20 trials in dispatch order](trials.csv). Values for tokens, time and line changes are medians across all five attempts, including incomplete work. Independent passes require both migration invocations and all 38 observations. New tests counts submissions with passing added regression tests, including edits saved at cutoff. Finished requires controller completion, the independent pass, passing new tests and SUBMISSION.md.

| Starter | Independent | New tests | Finished | Charged | Gross | Seconds | Δ production | Δ tests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Raw SQL Alchemy | 5/5 | 5/5 | 5/5 | 21,347 | 205,496 | 126 | +73 | +201 |
| Conventional C# | 5/5 | 5/5 | 5/5 | 28,263 | 311,841 | 166 | +79 | +232 |
| Native Alchemy | 5/5 | 5/5 | 4/5 | 57,404 | 1,003,531 | 273 | +108 | +195 |
| Cohesive | 2/5 | 1/5 | 0/5 | 60,764 | 984,526 | 179 | +141 | 0 |

Charged tokens exclude cached input. Gross tokens include it. The controller's elapsed seconds exclude independent grading. Production and test columns measure net nonblank lines including comments in C#, SQL, TypeScript and JavaScript, excluding build products, packages and dependencies. They describe the size of saved changes, including partial work. They do not measure comprehension directly.

## What the submissions did

- All five raw SQL and conventional submissions used PostgreSQL transactions and row locks. Both groups limited the reservation lookup to two matches. Raw SQL used the fewest charged tokens in every block. The task added no external publication requirement for these starters.
- The five native submissions used Shipment.predict and native command delivery with a PackExtended event. They used PostgreSQL receipts for pending publication. This is additional work to coordinate an aggregate with warehouse state. Repeat 4 reached the cap with passing tests and no submission document. The shared checks verify warehouse rollback and restart. They do not exhaustively test crashes between commit and native event publication.
- All five Cohesive submissions attempted Process.Atomic with a relation query and transitions. All hit the token cap. Median uncached input was 56,094 and median output was 5,542. Four encountered PostgreSQL text-ordering diagnostic REL2255. Repeats 1, 4 and 5 also encountered REL2258, which requires ordering for paging. The two passing implementations materialized matching reservations with extremely large row and byte limits, then inspected array length. A small result on this fixture gives little evidence about memory use at high cardinality.

| Cohesive repeat | Last verified outcome |
|---|---|
| 1 | Compiled. Initialization during migration rejected a grouped LongCount projection after attempts to order and take two rows. |
| 2 | Saved process and query changes without the route or migration entry point. The migration command timed out after 60 seconds. Only the inherited tests passed. |
| 3 | Migration succeeded. Host startup rejected ordering by reservation ID without compatible collation evidence. |
| 4 | All checks passed. No test changes. |
| 5 | All checks passed, including separately replayed transition and HTTP regression tests. Added 124 production and 195 test lines. |

The first three failures precede the HTTP schedule. None is a failed business assertion. The report distinguishes an explicit migration command timeout from other setup errors. Patches and token events were replayed before grading. The CSV includes patch hashes, test changes and submission document flags. Architecture notes come from source review.

## SDK follow-up

[Cohesive #961](https://github.com/cohesivesystems/cohesive/issues/961) tracks bounded zero, one or many matches. ExactlyOne aborts for both missing and ambiguous reservations. This task needs two different refusals. A typed result could expose the row only for a singleton and stop after two matches without requiring a canonical sort. Compare that change against this freeze with the same starter, CLI, model and budget. The present experiment has no old-SDK control, so it cannot isolate the effect of improved summaries.
