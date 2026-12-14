# TypeScript Load Search comparison

[Issue #230](https://github.com/cohesivesystems/cohesive-evals/issues/230) extends the [sustained update comparison](../README.md#sustained-updates-after-analyze) to Node.js. The [four-arm run](../typescript-comparison.json) compares three TypeScript implementations with conventional C#. The [six-arm run](../typescript-sdk.json) adds Cohesive #741 and #749. Each trial gets its own PostgreSQL and MongoDB databases. There are no authoring agents or token budgets in this experiment.

**Conventional TypeScript is a useful baseline.** In the six-arm run it split incremental cycles 3–3 with grouped Cohesive and rebuilt faster in five of six rounds. The TypeScript arms changed rank between series. There is no consistent latency winner among them.

## Six-arm comparison

All 36 trials passed, including the exact write checks and comparisons of all 2,048 documents before and after the final rebuild. The table reports milliseconds. Average the calls of each kind within each process, then take the median across six processes per arm. For cycles, sum all 63 changes before averaging the eight cycles. Compare paired wins within the same round.

| Operation | C# | TypeScript | Effect | Alchemy Domain | Cohesive #741 | Cohesive #749 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Reassign a stop | 5.61 | 4.91 | 6.69 | 5.11 | 5.68 | 5.80 |
| Rename vacated facility | 1.22 | 1.21 | 1.66 | 1.34 | 1.47 | 1.48 |
| Rename new facility | 6.63 | 5.73 | 7.71 | 5.82 | 5.71 | 5.70 |
| Rename single-owner facility | 5.50 | 6.29 | 6.98 | 5.56 | 6.19 | 5.96 |
| Rename 64-owner facility | 23.91 | 21.68 | 28.76 | 20.75 | 24.34 | 24.17 |
| Rename 2,047-owner facility | 618 | 543 | 693 | 535 | 604 | 635 |
| Full cycle | 918 | 808 | 1,051 | 805 | 893 | 922 |
| Rebuild | 592 | 589 | 579 | 573 | 1,309 | 845 |

Grouped #749 won three cycles against #741 and all six rebuilds. Its median paired rebuild reduction was 39%. Against conventional TypeScript its paired cycle differences ranged from 1.2% faster to 31.7% slower, with a median 2.7% slower. It won two cycles against Effect and one against Alchemy. Conventional TypeScript beat #741 on five cycles and all six rebuilds. Keep grouped storage opt-in for now.

The four-arm and six-arm runs are separate experiments. For example, Alchemy beat Effect on cycles in two of eight pairs in the first experiment and six of six in the second. The broad refresh dominated each cycle. The host was shared, and these short local runs cannot establish a production ranking or isolate language costs.

| Median MiB | C# | TypeScript | Effect | Alchemy Domain | #741 | #749 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Allocated per cycle | 32.0 | 81.8 | 82.6 | 108.4 | 95.2 | 94.8 |
| Allocated per rebuild | 25.5 | 58.5 | 59.3 | 78.2 | 82.9 | 82.3 |
| Peak resident memory | 131 | 143 | 161 | 230 | 165 | 164 |
| Documents and indexes after churn | 19.09 | 19.08 | 19.11 | 19.08 | 18.45 | 18.45 |
| Separate dependency table and indexes | — | — | — | — | 11.27 | 6.75 |

Cohesive uses the [73-line reference](../references/Cohesive.cs) with 28,736 dependency memberships stored individually on #741 or grouped in 2,048 rows on #749. Both layouts used 929 PostgreSQL driver calls per cycle and 423 per rebuild, counting a batch as one call. The MongoDB counts matched the four other arms. Fewer driver calls coincided with higher rebuild latency. These measurements include the cost of publishing dependency state and provide no breakdown of server time.

The [six-arm runner at measurement time](https://github.com/cohesivesystems/cohesive-evals/blob/4b45e6e43c9d6d1e3b103fd39f85ab9be1810ccc/relations/sequence/materialized-view/twelve/typescript_compare.py) used the earlier storage-count helper. The current runner passes the equivalent explicit grouping flag to the updated helper after each process exits.

## Four-arm comparison

All 32 trials passed. The table gives the median of eight process means per arm. A cycle comprises 20 reassignments, 20 vacated-key renames, 20 new-key renames and three shared-key updates. Rebuild is the final verified replacement after all eight cycles in a trial.

| Operation in ms | C# | TypeScript | Effect | Alchemy Domain |
| --- | ---: | ---: | ---: | ---: |
| Reassign a stop | 4.28 | 4.54 | 4.40 | 4.66 |
| Rename vacated facility | 0.94 | 1.10 | 1.12 | 1.23 |
| Rename new facility | 5.17 | 5.15 | 5.10 | 5.43 |
| Rename single-owner facility | 5.78 | 5.08 | 4.94 | 5.34 |
| Rename 64-owner facility | 19.35 | 20.06 | 18.75 | 19.42 |
| Rename 2,047-owner facility | 484 | 499 | 485 | 528 |
| Full cycle | 715 | 739 | 722 | 774 |
| Rebuild | 500 | 540 | 524 | 640 |

Conventional C# had the lower cycle time in six of eight pairs against conventional TypeScript. Effect was faster in five of eight pairs against conventional TypeScript. The median paired difference was 3% in Effect’s favor with individual differences ranging from 35% faster to 17% slower. Alchemy took longer than Effect in six of eight pairs for both cycles and rebuilds. The shared storage paths do most of the work, particularly for the broad update. These data give little reason to choose between conventional TypeScript and Effect on latency alone.

| Median MiB | C# | TypeScript | Effect | Alchemy Domain |
| --- | ---: | ---: | ---: | ---: |
| Allocated per cycle | 32.1 | 83.0 | 83.4 | 104.4 |
| Allocated per rebuild | 25.5 | 59.7 | 59.2 | 78.2 |
| Peak resident memory | 131 | 142 | 159 | 187 |
| Document table and indexes after churn | 19.08 | 18.18 | 19.11 | 18.18 |

Alchemy allocated about 21 MiB more per cycle than Effect. This implementation creates a command, events and envelopes per replaced root. The comparison measures that whole projection path. It does not attribute bytes to individual constructors.

## How the implementations differ

| Arm | Application lines | Implementation |
| --- | ---: | --- |
| [Conventional C#](../references/Conventional.cs) | 239 | Npgsql, MongoDB.Driver, explicit transactions and async methods |
| [Conventional TypeScript](conventional.ts) | 186 | Node.js, pg, MongoDB and async iteration |
| [Effect](effect.ts) | 207 | Typed database service and Effect programs for checkpointed scans and incremental delivery |
| [Alchemy Domain](alchemy.ts) | 263 | Effect orchestration plus a local aggregate and view for each replacement document |

Counts include comments, SQL and whitespace. Each TypeScript total includes the same 163 lines of [storage and lookup code](store.ts). Alchemy also includes the 44-line Effect module. C# uses a separate shared contract. TypeScript types live alongside the implementation. The transport, fixtures, package locks and instrumentation are excluded. These counts describe these references only.

Each of the four conventional-storage references owns its reverse queries, checkpoint transaction, publication swap and replacement logic. A stop or other child move visits both distinct owners. Shared changes find owners by paging indexed SQL queries over the current source. All four use source indexes in place of a separate dependency table. The workload uses stable sources during each backfill and serial committed deliveries.

Alchemy uses `Domain.Aggregate.predict` to derive a header event and a collections event from a complete root snapshot. `Domain.View.evolve` folds both events into a new document. PostgreSQL owns publication and restart state. This exercises local Alchemy projection code. Hosted Alchemy delivery, event persistence, distributed workers and Temporal workflows are outside this experiment. Effect and Alchemy share the conventional pg and MongoDB calls. The comparison isolates these specific layers, with no claim about all idiomatic implementations of either framework.

## Controls and measurement

The [runner](../typescript_compare.py) stages disposable copies of the frozen scorer and benchmark. The [bridge](Bridge.cs) forwards the same typed changes to a persistent [Node worker](worker.ts) over a private JSON-lines pipe. The scorer controls source mutations, write triggers, failures and document expectations. During qualification the worker opens a fresh PostgreSQL session per operation. The underlying pg query arguments go through the existing C# query classifier. MongoDB command monitoring exposes bulk lookup keys.

Each arm must match the original C# result on all [eleven checks](../README.md#obligations), including rollback, restart, overflow and publication. Withholding an equipment-type update must fail at the chain check. Withholding a moved shipment must fail at the move check. A failed control stops the timing run.

Two seeded, shuffled four-round blocks in the first series and one six-round block in the second balance each arm's position and immediate predecessor. Each round runs all four processes serially. Each process backfills 2,048 loads with five stops per load, warms up once and runs database-wide ANALYZE. Eight measured cycles follow, using 20 roots per page and a 100-row bound per related source. The fixture checks the exact written keys on every delivery and compares all documents against independent expectations before and after the last rebuild.

The timer encloses only the implementation call. Node records its own elapsed time, excluding pipe transport. Each reference reuses a connected client during measurement. C# uses Npgsql tracing and Node counts pg calls. SQL counts exclude transaction control and represent driver commands, which can differ from wire round trips. MongoDB counts are find commands. For conventional C# and all TypeScript arms, every cycle issues 1,270 SQL commands and 444 finds. The final rebuild issues 931 SQL commands and 309 finds. Source changes, fixture verification and observer calls are excluded.

Allocation observations use the change in V8’s cumulative heap allocation counter or .NET’s GC.GetTotalAllocatedBytes. Each includes process-wide activity during the measured calls. Neither measures retained memory or total native allocations. Compare allocation magnitudes within a runtime. Peak RSS uses the Node worker’s OS high-water mark through the last rebuild and the repository’s /usr/bin/time helper for the .NET process, which also hosts the fixture. Node excludes the separate C# scorer. The process boundaries differ, so RSS provides context only. PostgreSQL table sizes include indexes and dead space and can vary with maintenance.

An initial pilot stopped when the .NET process API returned zero peak RSS on macOS. Both reported runs use the OS measurement and reopen Node SQL connections during qualification. The [original four-arm runner](https://github.com/cohesivesystems/cohesive-evals/blob/969b6446579201b571d71b0b6ab26356b584157a/relations/sequence/materialized-view/twelve/typescript_compare.py) predates the optional SDK flag.

## Reproduce

Use the pinned PostgreSQL and MongoDB images from the [fixture instructions](../README.md#reproduce), .NET 10, Node.js 26 with V8's cumulative allocation counter, npm and Python 3.13. From the materialized-view directory with the repository root on PYTHONPATH, choose a new output directory and run

```sh
python3.13 twelve/typescript_compare.py /tmp/load-search-typescript
python3.13 twelve/typescript_compare.py /tmp/load-search-six --sdk /path/to/cohesive
```

The second command requires a trusted SDK checkout containing both commits recorded in [the sustained comparison](../grouped-sustained.json). The runner installs the locked packages in the output directory with lifecycle scripts disabled. It keeps build logs and raw observations there. The report records the runtime versions, image IDs, source digests, controls and all trial records. The offline tests check these inputs, the balanced orders and event-level traffic totals without timing thresholds.
