# Where twelve-input Load Search spends time

**The largest extra cost was evaluating and assembling the relation.** The adapter produced 8,192 flat results for 512 documents. Building those results and folding them back into four collections accounted for about 101 of 144 MiB allocated on a rebuild. Persisting dependencies also cost about 98 ms. The final conversion to application DTOs took about 3 ms.

These [diagnostic samples](profile.csv) are separate from the [six-pair benchmark](README.md#reference-runtime). Compare stacks within the same series. Conventional rebuilds here took 267–333 ms and Cohesive rebuilds took 714–942 ms. Each column below is a median across three fresh processes, so individual medians need not sum to the total.

| Rebuild phase | Conventional ms | Cohesive ms | Cohesive MiB |
| --- | ---: | ---: | ---: |
| Key scans and source reads | 190 | 251 | 3.5 |
| Prepare inputs, collect dependencies and acquire evidence in memory | — | 76 | 36.1 |
| Interpret, materialize flat rows and assemble documents | — | 236 | 101.3 |
| Document writes, checkpoints and publication | 96 | 121 | 0.8 |
| Serialize and insert dependencies | — | 98 | 1.7 |
| Other setup and control | 1 | 11 | 0.1 |
| **Entire rebuild** | **287** | **741** | **143.7** |

The conventional reference maps directly while reading and writing. Dashes mean it has no separate SDK phase. Driver calls include waiting, decoding and nearby application work. MongoDB finds were similar at 81 ms conventional and 77 ms Cohesive. The SQL paths issued 157 and 261 source SELECTs respectively. The dependency insert itself took about 97 ms across 26 pages. The explicit evaluator preparation lookup took less than 0.1 ms. That boundary excludes building the sources and evaluator.

For a **64-owner refresh**, the same extra work was visible on a smaller scale. Cohesive took 80 ms overall, including 7 ms of input preparation, 22 ms of interpretation and assembly, and 12 ms of dependency writes. Conventional took 30 ms. For **one owner**, reads dominated at roughly 10 of 15 ms on Cohesive and 8 of 10 ms conventional.

## What changed when we varied the inputs

* **Same number of children, fewer combinations.** Two Stops, two Shipments, two Events and two Notes produce 16 combinations per Load. Keeping two Stops and changing the other counts to four, one and one produces eight combinations. The SQL result count stayed at 5,224 and MongoDB returned 83 documents. Flat rows fell from 8,192 to 4,096. Total allocations fell from 143.7 to 106.8 MiB. The median rebuild went from 741 to 696 ms with overlapping ranges. The allocation effect is clearer than the timing effect.
* **Same documents, larger pages.** Going from 20 to 40 Loads per page cut SQL source SELECTs from 261 to 131 and MongoDB finds from 78 to 39. Read time fell from 251 to 132 ms. The median rebuild took 660 ms and still allocated 139.7 MiB. The 64-owner refresh barely changed at 79 ms. Larger pages need sufficient headroom under each source limit.
* **Avoid projecting duplicate children.** The [assembler](https://github.com/cohesivesystems/cohesive/blob/90f30c6b76508fb2ea66ec524404e3a97407c6e2/src/Cohesive.Relations/Execution/NestedQueryResultAssembler.cs#L30-L47) creates a new projected child before checking whether its ID was already seen. This fixture attempts 32,768 projections for 4,096 distinct children. In a separate scratch build we checked the ID first, compared repeated fields with the existing child using Matches and only projected the first occurrence. Across two runs per version, assembly allocations fell from 36.8 to 15.9 MiB and overall allocations from 145.0 to 123.3 MiB. Whole rebuild medians were 731 and 737 ms. This isolated change did not demonstrate a latency win. It passed the workload checks only and is absent from the SDK and the scored references.

The next experiment should assemble independent sibling collections without enumerating their Cartesian product for eligible rooted views. Compare against the general evaluator for duplicate conflicts, ordering, optional lookups, dependencies and execution limits. That would address both [flat materialization](https://github.com/cohesivesystems/cohesive/blob/90f30c6b76508fb2ea66ec524404e3a97407c6e2/src/Cohesive.Relations/Execution/RelationQueryInMemoryInterpreter.cs#L1646) and assembly. Measure dependency persistence separately to keep its durability guarantees visible.

## Measurement boundaries

We instrumented a temporary Release build of SDK 90f30c6b and the references at eval commit e7fb780. Sequential phase markers used Stopwatch timestamps and process-wide GC.GetTotalAllocatedBytes(false) deltas. Allocation attribution is approximate across threads and small phases. Each process used the benchmark's warmup, source changes, exact write checks and full document verification, with expected arrays adjusted for the changed child counts. No model submissions were timed.

In the CSV, the phases series compares plain (conventional), normal (Cohesive), skew (redistributed children) and large (40-root pages). The projection series alternates normal and reuse in ABBA order with extra markers inside materialization. Run numbers give order within a series. The six groups from reads through control partition each operation. Individual intervals were truncated to whole microseconds. Totals use an independent timer. Truncation loses under 1 ms per rebuild in the phases series and 13–17 ms in the projection series with four additional intervals per flat row. Later columns are subsets of those groups. Missing SDK phases are encoded as zero. Group denotes the 64-owner rename. Timings include instrumentation, local Docker latency and scheduling noise.
