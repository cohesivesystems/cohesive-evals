# Load Search with twelve inputs

The [three-way 100K comparison](lean-rust/Results.md) measures conventional C#, Cohesive C# and Lean/Rust on the same workload. The [method](lean-rust/Benchmark.md) explains the original schema and the additional ordinal indexes.

The [evolution references and scorer](evolution/README.md) cover stages 8–14, from a customer reference field to two independently published views.

The [SDK baseline for Load Search](#sdk-baseline-for-load-search) pins cdf7180b for subsequent trials. It includes both full comparison schedules and a separate first-publication check.

The [blind multi-defect benchmark](authors/blind/README.md) asks readers to triage four leads, fix confirmed faults and leave clean files unchanged. The [Gemini 4 Neon extension](authors/neon/README.md) uses the same 18 cases. The [matched 200K comparison](authors/matched/README.md) pairs both Cohesive layouts on each of six inputs.

The [diagnosis and repair experiment](authors/repair/README.md) tests whether readers can explain stale documents, repair owner routing and write a regression case that catches the original defect.

See the [reader experiment](authors/readers/README.md) for predictions, dependency tracing and a graded change across six arms, the [randomized guide comparison](authors/randomized/README.md) for the fixed SDK experiment and [application LOC](authors/LOC.md) for the six-arm breakdown.

The [36-trial authoring comparison](authors/repeated/README.md) reports token usage across six configurations and a separate replay with three additional recovery and collection checks.

How much application code does it take to keep four ordered child collections and several shared lookups current? This extends the [materialized Load Search case](../README.md) using the [SDK's twelve-input graph](https://github.com/cohesivesystems/cohesive/blob/90f30c6b76508fb2ea66ec524404e3a97407c6e2/src/Cohesive.Relations.Tests/LoadSearchPageTests.cs) on real databases. The references both passed the [recorded qualification](qualified.json).

The [monitored flat repeat](#flat-latency-under-monitored-load) found a 0.71 ms cycle difference with CPU headroom and nearly identical move p95s. The [binding and projection investigation](#binding-and-projection-allocations-on-the-utf-8-sdk) saved 16 MiB per replacement by changing key sorting in an isolated trial.

The [production UTF-8 comparison](#production-utf-8-document-writes) saved about 98 MiB per replacement versus the previous SDK. Flat rebuilds were slower than the previous SDK and faster than conventional C#.

The [document serialization profile](#document-serialization-allocations) found that a reusable UTF-8 buffer saves about 98 MiB per 100,000-load rebuild with the same PostgreSQL statements.

The [full comparison with the updated SDK](#full-comparison-after-read-scheduling-and-document-transport-changes) found 22–35% faster replacement rebuilds and 14–26% faster incremental cycles than conventional C# by mean elapsed time. Allocation remained higher.

The [read scheduling and payload trials](#earlier-reads-and-postgresql-payloads) cut high-fanout SDK latency by 14–15% at the cost of roughly 1 MiB per rename.

The [source and persistence profile](#source-acquisition-and-document-persistence) found about 22 ms of JSONB conversion overhead on both sides. Cohesive had less overlap between SQL and MongoDB reads.

The [compiled scalar check experiment](#compiled-scalar-output-checks) reduced projection CPU by 18–23%, with mixed results through commit.

The [compiled reader profile](#compiled-projection-readers) measured about 2.6 ms in output validation per large rename, the largest component inside the reader.

The [binding trials and projection breakdown](#request-reuse-snapshot-capacity-and-projection-detail) found a reproducible allocation saving from larger snapshot buffers, with little change in median latency.

The [400/800-root profile](#where-high-fanout-refreshes-spend-client-cpu) locates about 28 ms of extra SDK CPU in input handling and projection per large rename. JSON adds less than 0.6 ms.

The [page-size comparison](#larger-pages-for-high-fanout-changes) cut mean SDK latency for a 4,451-root rename by 44% at 400 roots per page. Conventional C# gained more from larger pages.

The [monitored skewed repeat](#skewed-incremental-latency-under-monitored-load) found no repeat of the p95 regression across 104 pairs. The large facility rename dominated slow cycles.

The [full comparison with individual commits](#full-comparison-with-individual-commits) covers 100,000 loads. Cohesive won all eight skewed replacement builds and 22 of 24 flat incremental cycles. Skewed cycle means were close, with longer SDK tails.

The [optimized batch comparison](#optimized-batches-against-conventional-c) covers both SDK changes against conventional C#. Cohesive led in 60 of 80 backlog streams. At size 32 it allocated 17–23% less per change than the previous SDK.

The [size-32 investigation](#allocation-and-lookup-costs-around-size-32) traced over half the allocation gap to change-key extraction. Skipping two reverse queries saved about 0.3 ms per transaction in paired blocks, with large outliers still present.

The [matched C# and Cohesive batch-size comparison](#batch-sizes-against-conventional-c) measures 4–64 changes per commit. Size 64 drained the most queued work. Waiting to fill it increased median latency at 2,000 changes/s.

The [SDK batch API](#sdk-batch-application) drained four-change groups faster than sequential calls in all 48 paired streams, with a median 2.44× speedup and identical commit counts.

The [competing writer experiment](#competing-writers-and-repeated-owners) found a median 2.02× speedup from combining repeated owner refreshes inside a transaction. It also demonstrates two ways that dropping notifications can leave documents stale.

The [transaction batch experiment](#durable-batches-of-single-root-changes) found that committing eight ready changes together raised backlog throughput by 29%. Waiting to fill a batch increased latency at a steady 250 changes/s.

The [single-root investigation](#single-root-latency-and-first-use) separates first-use compilation from later spikes. Combining the owner check and root read saved 0.21 ms on the median paired move, with worse p99 in the trial.

The [combined SDK comparison](#fresh-generation-inserts-and-scalar-snapshot-reads) found 11–12% faster replacements than conventional C#. In the extended flat run, cycles 13–52 used 3.9% more client CPU and finished 4.5% sooner.

The [document and update profile](#document-persistence-and-synchronous-update-cpu) measured 33% lower PostgreSQL write time and 6% lower mean first-build latency in a disposable SDK trial. Projection, input admission and request preparation dominated synchronous CPU on 200-root updates.

The [first-build and CPU investigation](#skewed-first-builds-and-flat-update-cpu) found similar skewed first-build times in six fresh pairs. The flat update CPU penalty fell from 21.2% in cycles 1–12 to 3.2% in cycles 13–52.

The [flat update replay](#flat-incremental-latency-and-forward-lookups) found similar mean latency over 96 pairs. Reusing forward request dictionaries saved 1.4–1.8% of total allocation in a separate probe.

The [uninstrumented SDK comparison](#compact-child-grouping-and-page-identity-reuse) confirmed lower allocations in all 356 matched operations. Timing varied, with a slowdown for flat busy-facility updates.

The [page collection diagnostic](#page-collections-and-owner-tracking) measured about 10% lower allocation on replacements and incremental cycles in a disposable prototype. Child grouping accounts for about half the savings.

The [combined SDK comparison](#bounded-lookup-capacity-and-deferred-placement) reduced allocations in every paired operation, saving 11–12% per replacement and about 11% per incremental cycle. Latency varied by run order.

The [allocation investigation](#remaining-managed-allocations) separates page setup costs from per-root costs and measures a dictionary capacity experiment.

The [default thread-pool comparison](#postgresql-generation-retirement) measures 100K replacements and incremental updates. Separate source-backed documents cut PostgreSQL retirement time by 88–89%.

The [compiled snapshot reader](#compiled-snapshot-projection) reduced projection CPU by 58% and total client CPU by 17% in the skewed Linux comparison.

The [skewed Linux profile](#skewed-linux-rebuild-phases) isolates projection CPU and a 100,000-call dependency cascade during retirement, even with no stored memberships.

The [Linux comparison](#linux-thread-pool-comparison) found lower CPU with spinning disabled in 31 of 32 pairs. Elapsed time improved in 18 of 32.

The [untraced macOS thread-pool comparison](#thread-pool-comparison-without-tracing) shows how the runtime setting changes the client CPU ranking. Cohesive used 18.5% less CPU at default and 16.0% more with spinning disabled.

The [whole-client profile](#whole-client-cpu-sampling) found thread yielding and spinning in 52% of running samples. A process-wide spin-limit experiment cut client CPU by 48% on macOS.

The [CPU profile](#cpu-profile-of-validated-pages) puts typed projection at 8.3% of client CPU. Forward lookups and field reads dominate the detailed projection measurements.

The [page position experiment](#page-positions-for-admitted-rows) saves another 55–56 MiB per 100K-load replacement. Timing varied across batches.

The [validated snapshot experiment](#validated-typed-snapshots) fixes the mutable-row failure and saves about 20% of managed allocation across rebuilds and updates.

The earlier [typed page experiment](#direct-typed-page-projection) reduced managed allocation by about 32% and exposed a snapshot failure with mutable inputs.

The [forward identity index experiment](#shared-forward-identity-indexes) saved about 17 MiB per replacement. Skewed replacements slowed in both execution orders.

The [child collection experiment](#child-collection-allocations) saved about 68 MiB per 100K replacement. Total flat replacement time rose 7.6% across three batches, so the integrated SDK remains the baseline.

The [current 100K comparison](#current-100k-reference-comparison) covers rebuilds and updates on flat and skewed data. With both references overlapping independent reads, Cohesive saved 9–11% of total replacement time and allocated about 1.95× as many managed bytes.

The [three-way provider comparison](#batching-and-independent-provider-reads) reduced median flat update time from 157 to 130 ms by batching metadata and overlapping independent reads.

The [direct row benchmark](#direct-access-to-admitted-page-rows) reduced replacement allocations to 1.96× conventional C#. The [longer latency investigation](#flat-update-latency-after-direct-row-access) found similar warm cycle times across six process pairs.

The [field storage benchmark](#packing-fields-into-page-storage) saved another 4.9% per 100K replacement and 4.7–4.8% per mixed cycle.

The [snapshot reuse benchmark](#reusing-validated-input-snapshots) reduced managed allocations by about 12% per replacement and 11% per mixed update cycle.

The [100K allocation profile](#allocation-profile-at-100k) measured 2.43× the conventional allocation volume on replacements. Input binding accounts for 402–432 MiB per SDK replacement.

The [dependency allocation rerun](#allocations-with-source-lookups) saved about 110 MiB per 100K replacement. Elapsed time varied across runs.

The [published SDK comparison](#published-sdk-source-lookups) measured 37–45% less total replacement time and 21–24% less total cycle time with opt-in source lookups.

The [source index experiment](#deriving-reverse-lookups-from-source-indexes) cut replacement time by 41–45% and exposed a correctness tradeoff when owner changes arrive late.

The [100K reference comparison](#comparing-the-two-references-at-100k) found faster conventional rebuilds and similar one-root move times. Cohesive spent 5.7–6.3 seconds per replacement writing dependencies.

The [interleaved rebuild and update benchmark](#interleaved-rebuilds-and-sustained-updates) measured 20 rebuilds and 336 incremental changes. Dependency WAL fell 98.6%, while the rebuild timing gap varied by distribution.

The [100,000-load SDK comparison](#publication-statistics-and-unchanged-dependency-arrays) eliminated unchanged dependency WAL and sped up the busiest facility rename. Replacement rebuilds took longer.

The [reverse lookup and WAL diagnostics](#reverse-plans-and-unchanged-membership-wal) reproduce slow plans for both sparse and busy origins. Heap locks explain WAL on unchanged memberships.

The [scale study](#scale-and-key-sharing) compares synthetic flat and skewed demand at 10,000 and 100,000 loads. The busiest origin at 100,000 loads affected 4,451 documents.

The [committed rebuilds](#committed-rebuilds-across-generations) show why dependency costs changed across generations. After GIN posting trees appeared, median dependency writes settled near 18 ms.

The [dependency replay](#dependency-packing-and-gin-maintenance) measured 6.5–11.8 ms for GIN maintenance and 2.9–3.6 ms for SQL packing with the index present, depending on generation history.

The [persistence and round-trip comparison](#persistence-and-database-round-trips) reduced median rebuild time by 34.5% by fitting this fixture into 11 pages instead of 26.

The [compact child projection](#compact-child-fields-and-collection-assembly) reduced grouped rebuild allocations by 15%. The [latency investigation](#end-to-end-latency-investigation) found substantial warmup after the first cycle. The earlier end-to-end slowdown did not recur consistently.

The [single-owner and evaluator changes](#single-owner-tracking-and-deferred-evaluator-binding) reduced grouped rebuild allocations by about 8% across two series. Rebuild timing was mixed.

The [buffered GIN comparison](#buffered-gin-maintenance) supports keeping immediate index maintenance.

The [optimized rebuild profile](#rebuild-costs-after-single-key-paging) separates GIN maintenance costs from .NET allocation sites.

The [single-key optimization](#single-key-paging-in-the-sdk) on SDK #764 improved grouped reverse lookup for widely shared keys. On the optimized build grouping won five of six sustained cycles against default storage, up from two of six in the [earlier comparison](#storage-on-the-same-sdk-revision).

The [six-arm comparison](typescript/README.md) adds conventional TypeScript, Effect and Alchemy Domain. Grouped Cohesive and conventional TypeScript each won three of six incremental cycles. Conventional TypeScript rebuilt faster in five of six rounds.

The [six-arm authoring pilot](authors/README.md) compares GPT and Claude submissions. The [rebuild diagnostic](#where-rebuild-time-goes) measures PostgreSQL costs on the final replacement.

See the [combined SDK results](#combined-sdk-results) for the three optimizations together and the [sustained update comparison](#sustained-updates-after-analyze) for results on reused databases.


## SDK baseline for Load Search

Use [cdf7180b](https://github.com/cohesivesystems/cohesive/commit/cdf7180bf325fcb5dc68340dcdb2e91af9aec20b) for the next round of Load Search evaluations. The [baseline manifest](sdk-baseline.json) pins the full SDK revision, its parent, the report digests and measured assemblies. Resolve the SDK by commit for new trials and record any new package hashes. Keep historical trials on their recorded versions. This is an evaluation baseline. Release and merge decisions remain separate.

The decision uses mean allocation within 10% of conventional C# for each build and cycle workload, no material repeatable latency loss versus C#, and unchanged correctness checks. The 10% criterion applies to allocation only. The remaining flat startup cost against the previous SDK is small enough to accept given the repeatable allocation reduction and faster replacements versus C#.

### Full comparison with sorted keys

The SDK copies each distinct key set into the reader's private array and sorts it in ordinal order. The two inputs already have unique keys, so a stable sort adds no ordering guarantee. The [tests](https://github.com/cohesivesystems/cohesive/blob/cdf7180bf325fcb5dc68340dcdb2e91af9aec20b/src/Cohesive.Relations.Tests/RootedPageTests.cs) cover shared keys, reader isolation and ordering with and without stored dependencies.

Means are elapsed ms / client CPU ms / managed MiB. Each distribution has two initial publications, eight replacements and 24 cycles per implementation. Each cycle commits two stop moves and five facility changes separately. Wins compare the candidate with C# in the same schedule and step.

| Distribution | Operation | Conventional C# | Parent 08cc2820 | Sorted cdf7180b | Elapsed vs C# | Wins |
|---|---|---:|---:|---:|---:|---:|
| Flat | Initial | 9,200 / 6,639 / 765.7 | 7,246 / 6,248 / 810.7 | 7,471 / 6,328 / 791.3 | −18.8% | 1/2 |
| Flat | Replacement | 7,756 / 3,980 / 743.2 | 5,806 / 3,295 / 792.5 | 5,494 / 3,170 / 776.0 | −29.2% | 8/8 |
| Flat | Cycle | 164.04 / 65.31 / 7.49 | 153.14 / 76.68 / 8.18 | 144.90 / 72.86 / 8.02 | −11.7% | 18/24 |
| Skew | Initial | 7,343 / 5,805 / 758.3 | 7,533 / 6,222 / 804.3 | 7,910 / 6,860 / 787.1 | +7.7% | 0/2 |
| Skew | Replacement | 7,067 / 3,643 / 734.7 | 5,761 / 3,248 / 788.6 | 5,061 / 2,979 / 772.5 | −28.4% | 8/8 |
| Skew | Cycle | 340.07 / 165.86 / 35.24 | 259.86 / 162.91 / 38.59 | 259.84 / 160.45 / 37.84 | −23.6% | 24/24 |

Sorting saved 16.5 MiB per flat replacement and 16.1 MiB per skewed replacement compared with the parent. Compared with C#, replacement allocation was 4.4% and 5.1% higher, cycle allocation 7.1% and 7.4% higher. Flat cycles used 11.6% more client CPU than C#. The candidate beat its parent in 9/16 replacements and 25/48 cycles. The evidence for lower allocation is stronger than for a speedup over the parent.

| p95 elapsed ms | Conventional C# | Parent | Sorted |
|---|---:|---:|---:|
| Flat cycle | 269.11 | 296.13 | 222.10 |
| Flat move | 9.60 | 7.32 | 7.26 |
| Flat busiest rename | 45.28 | 66.11 | 55.05 |
| Skew cycle | 464.44 | 311.14 | 357.14 |
| Skew move | 6.07 | 8.83 | 7.79 |
| Skew busiest rename | 399.22 | 252.73 | 301.85 |

The full schedules had uncontrolled host load. All timings include first use and outliers. Flat moves averaged 4.52 ms vs 4.15 ms for C#. Excluding just the first move per schedule gives 3.00 vs 3.70 ms. There are 48 moves per distribution and only 24 observations per cycle or busiest rename, so individual spikes can move the nearest-rank p95.

### Checking initial publications

The candidate was slower than its parent on all four first builds in the full schedules. To check whether that carries over to fresh starts, the [repeat](first-publication.json) uses all six permutations of the three implementations for each distribution. The [runner](first_publication.py) shortens the timing program to one verified publication per fresh process and database. It samples host CPU availability before each group and retains every observation. Times measure publication through commit, excluding process launch, fixture setup and verification.

| Mean initial ms | Conventional C# | Parent | Sorted | Sorted vs parent | Sorted wins vs C# |
|---|---:|---:|---:|---:|---:|
| Flat | 8,210 | 5,747 | 5,950 | +3.5% | 6/6 |
| Skew | 7,240 | 6,287 | 5,818 | −7.5% | 6/6 |

The skewed initial loss against C# did not repeat. Flat startup remained slower than the parent in five of six repeats, averaging 203 ms more. Skewed startup was faster than the parent in five of six. These small samples support a baseline choice but give limited precision for startup or tail latency.

### Reproduction

The [first](sorted-refresh.json) and [reverse](sorted-refresh-reverse.json) schedules ran Linux workers with default .NET thread-pool settings, 50-root pages, four concurrent Cohesive reads and 100,000 loads per distribution. All three arms passed all 11 checks and failed both negative controls at the intended checks in each schedule. The verifier covered 60 publications and 1,008 commits. Tests compare SQL statement IDs, calls and rows against the previous workload.

Both orders reuse the [first UTF-8 run](#production-utf-8-document-writes) for the conventional and parent hosts. Only Cohesive.Relations.dll changes in the candidate. The two clean builds of that assembly have separate hashes. The archives record all host hashes and image IDs. The commands require the original build directories with matching inputs, including the [retirement](retirement.py) build for the fresh-process check. To inspect the recorded timings without those binaries, run just the summary command from the materialized-view directory.

```sh
python3.13 twelve/store_refresh.py /tmp/sorted-first /tmp/utf8-first "$sdk" --sorted-keys
python3.13 twelve/store_refresh.py /tmp/sorted-reverse /tmp/utf8-first "$sdk" --sorted-keys --reverse
python3.13 twelve/first_publication.py /tmp/first-publication "$retirement_build" /tmp/sorted-first
python3.13 twelve/store_refresh_summary.py twelve/sorted-refresh.json twelve/sorted-refresh-reverse.json
```

## Flat latency under monitored load

**The earlier flat rebuild regression and 17.98 ms move p95 did not repeat.** On the 177 incremental pairs with CPU headroom, UTF-8 was 0.71 ms slower per seven-commit cycle (+1.2%). The sign changed across batches. Keep UTF-8 for the [measured reduction in allocation](#production-utf-8-document-writes). The repeat does not establish equal latency or explain every spike.

The [first run](utf8-flat.json) and [independent repeat](utf8-flat-repeat.json) compare the string adapter fc4c3e4a (`cohesive`) and UTF-8 adapter 08cc2820 (`compiled`). Each run used two fresh batches with opposite worker orders. All means and nearest-rank percentiles below are milliseconds. Counts are matched pairs. UTF-8 wins count faster elapsed times at the same position.

| Flat workload | Pairs | String mean | UTF-8 mean | String p95 | UTF-8 p95 | UTF-8 wins |
|---|---:|---:|---:|---:|---:|---:|
| Replacement, all | 16 | 4,393 | 4,111 | 5,799 | 5,117 | 13 |
| Replacement, CPU headroom | 14 | 4,235 | 4,013 | 4,884 | 4,796 | 11 |
| Cycle, all | 208 | 60.70 | 61.08 | 67.05 | 69.77 | 94 |
| Cycle, CPU headroom | 177 | 59.86 | 60.57 | 65.90 | 67.18 | 82 |
| Single-root move, all | 416 | 1.646 | 1.689 | 2.318 | 2.345 | 201 |
| Single-root move, CPU headroom | 354 | 1.613 | 1.645 | 2.318 | 2.313 | 171 |

The four batches' mean UTF-8 cycle differences with headroom were +2.09, −1.81, +2.76 and −0.36 ms. The first batch of each run favored strings and the second favored UTF-8. Batch order coincides with fresh fixtures, database creation order and time on the host. Within batches, both adapters took turns going first. The pooled UTF-8 difference was +0.27 ms when strings led the pair and +1.15 ms when UTF-8 led it. These paired comparisons cannot separate all of those effects.

On qualifying cycles, PostgreSQL execution averaged 30.07 / 30.65 ms for strings / UTF-8, including 13.84 / 14.41 ms in the same document upsert. Client CPU averaged 35.35 / 35.48 ms and GC pauses 0.59 / 0.52 ms. The write difference is close to the total elapsed difference but varies by batch. The clocks overlap and cannot establish causality. Mean allocation fell from 9.26 to 8.18 MiB per cycle and 890.83 to 792.57 MiB per replacement.

**Slow moves.** All four first moves for each adapter recorded over 5 ms of JIT time. Excluding just those first moves, p95 across 412 pairs was 2.302 / 2.313 ms. A later UTF-8 move still took 12.33 ms with 1.53 ms client CPU, 0.22 ms recorded SQL execution and no measured JIT or GC pause. This leaves an unexplained delay. CPU admission cannot isolate scheduling, I/O or network waits.

### Flat repeat design

The [runner](utf8_flat.py) uses 100,000 flat loads, 50-root pages, four concurrent reads and default .NET worker settings. Only the adapter differs between SDK workers. A common executable adds JIT, GC and work item counters. Each worker publishes once, replaces the generation four times and executes 52 cycles. Across four batches the verifier checked 40 publications and 2,912 individual updates. Initial publications warm the workers and remain in the archive.

Before each pair the harness samples macOS CPU idle every 0.5 seconds until it reaches 70% or six seconds elapse. The headroom subset requires at least 70% immediately before the pair and at least 60% during **each** turn, including verification. It excludes both sides together. These are host averages, with no exclusive CPU reservation. The full sample includes every missed threshold. The second run corrected an error label left over from the skewed runner. Both runs launched flat workers.

## Binding and projection allocations on the UTF-8 SDK

**Sorting one private array per request saved 16.5 MiB on flat replacements and 16.1 MiB on skewed replacements.** This is about 2% of total managed allocation. The [trial](binding_bytes.py) ran on disposable copies of [08cc2820](https://github.com/cohesivesystems/cohesive/commit/08cc2820f209d9a441bf48ecd062f5779caa88ff). The published SDK is unchanged. Test this small change for latency before considering a change to ownership or snapshot storage.

### Synchronous allocation by region

Mean MiB per 100,000-load replacement and per 4,451-root facility rename. Counters cover specific synchronous work inside the SDK. They exclude provider reads, document persistence and other client activity.

| Region | Flat replacement | Skewed replacement | Skewed rename |
|---|---:|---:|---:|
| Root admission and initial setup | 11.90 | 11.90 | 0.53 |
| Traversal setup | 5.94 | 5.94 | 0.27 |
| Batch scheduling outside request preparation | 8.64 | 8.64 | 0.39 |
| Prepare lookup requests | 71.03 | 73.13 | 3.41 |
| Admit provider rows | 67.89 | 67.54 | 2.96 |
| Attach rows to owners | 19.38 | 19.20 | 0.86 |
| Validate coverage and placement | 0.61 | 0.61 | 0.03 |
| **Measured binding** | **185.38** | **186.95** | **8.45** |
| Forward indexes | 22.72 | 21.64 | 0.85 |
| Child grouping | 17.72 | 17.72 | 0.79 |
| Root and child construction plus collection arrays | 51.35 | 51.35 | 2.29 |
| Other projection work | 8.01 | 8.01 | 0.36 |
| **Measured projection** | **99.79** | **98.71** | **4.28** |

Three observations narrow the next choices.

- [Request preparation](https://github.com/cohesivesystems/cohesive/blob/08cc2820/src/Cohesive.Relations/Authoring/RootedPage.cs#L240) allocates 44.16 / 46.87 MiB creating and filling forward owner maps. Initial dictionary capacity alone accounts for 32.54 / 32.06 MiB. The remaining 26.87 / 26.26 MiB of preparation includes producing the sorted keys. The measured saving below comes from this last region.
- Scalar projection into validated snapshots accounts for 41.87 / 41.38 MiB across roots and acquired rows. Identity-set capacity costs 8.44 / 8.58 MiB within admission. Owner arrays alone cost 16.89 / 16.72 MiB within attachment. These are nested counters. Preserving snapshot isolation and rejecting duplicate or unrelated rows constrain further changes.
- [Typed projection](https://github.com/cohesivesystems/cohesive/blob/08cc2820/src/Cohesive.Relations/Authoring/TypedPageProbe.cs#L119) builds 100,000 documents, 800,000 child records and 400,000 collection arrays. The construction counter includes scratch list growth. Most of this output must survive the page. Forward indexes and grouping account for roughly 40 MiB of temporary structures. The [earlier forward-map trial](#what-would-reusing-forward-dictionaries-save) found that wider entries consumed some of the potential saving.

### Sorting private key arrays

The current reader calls `Order(StringComparer.Ordinal).ToArray()` on sets of distinct IDs or dictionary keys. The trial copies the keys once and calls `Array.Sort(keys, StringComparer.Ordinal)`. Distinct ordinal keys remove any dependency on sort stability. Each provider still receives its own array. The original owner dictionaries, key checks, dependency budgets, immutable snapshots and validation remain in place.

| Workload | Total MiB, current → trial | Request preparation MiB, current → trial |
|---|---:|---:|
| Flat replacement | 792.55 → 776.06 | 71.03 → 54.59 |
| Skewed replacement | 788.59 → 772.52 | 73.13 → 57.05 |
| Flat cycle | 8.175 → 8.019 | 0.762 → 0.606 |
| Skewed cycle | 38.579 → 37.834 | 3.794 → 3.047 |

The [baseline](binding-bytes.json) and [sorting trial](binding-bytes-sorted.json) each ran three publications and twelve cycles per distribution. The means exclude the initial publication and first cycle. All 12 publications and 336 changes passed verification. The [thread counters](BindingBytes.cs) measure synchronous allocation deltas without crossing provider awaits. EventPipe traces lost no events. Sampled string-array allocation in lookup preparation fell from 17.79 to 7.98 MiB per flat replacement. Sampled bytes are approximate. The table uses process and synchronous allocation counters. The traced runs do not establish a throughput gain.

### Reproducing the two investigations

From materialized-view, reuse the retirement source tree and the first [UTF-8 comparison](#utf-8-comparison-reproduction) host directory. The [summary](utf8_summary.py) reads the four archived reports. To analyze a fresh run, substitute the four output `report.json` files for the respective archives.

```sh
python3.13 twelve/utf8_flat.py /tmp/flat-a "$retirement_build" /tmp/utf8-first
python3.13 twelve/utf8_flat.py /tmp/flat-b "$retirement_build" /tmp/utf8-first
python3.13 twelve/binding_bytes.py /tmp/binding "$retirement_build" /tmp/utf8-first "$sdk"
python3.13 twelve/binding_bytes.py /tmp/sorted "$retirement_build" /tmp/utf8-first "$sdk" --sort-keys
python3.13 twelve/utf8_summary.py
```

## Production UTF-8 document writes

**The updated SDK saved about 98 MiB per replacement and 11% of managed allocation per incremental cycle versus the previous SDK.** It still allocated 6.8–7.3% more than conventional C# for replacements and 9.4–9.5% more for cycles. Mean elapsed time beat C# on all six workloads. Compared with the previous SDK, UTF-8 took 4.4% longer on flat replacements and 5.8% longer on flat cycles. Treat this as a memory optimization.

[SDK 08cc2820](https://github.com/cohesivesystems/cohesive/commit/08cc2820f209d9a441bf48ecd062f5779caa88ff) sends nullable UTF-8 slices in a PostgreSQL text array. Each view retains at most one idle buffer of up to 128 KiB. The write owns the buffer until batch execution succeeds. Failed and cancelled writes discard it. Other client encodings retain the string path. The [allocation experiment](#document-serialization-allocations) used a sequential prototype. This comparison runs the published implementation without allocation probes.

### Rebuilds and incremental updates

Mean elapsed ms / client CPU ms / managed MiB for 100,000 loads. The last column compares UTF-8 elapsed time with conventional C# and counts faster matched observations. A cycle contains seven separately committed changes.

| Distribution | Operation | Conventional C# | SDK fc4c3e4a | SDK 08cc2820 | Change vs C# and wins |
|---|---|---:|---:|---:|---:|
| Flat | Initial | 8,959 / 6,600 / 761.1 | 8,392 / 6,146 / 908.9 | 6,665 / 5,814 / 808.3 | −25.6%, 2/2 |
| Flat | Replacement | 8,074 / 4,145 / 742.3 | 5,819 / 3,215 / 890.8 | 6,075 / 3,300 / 792.5 | −24.8%, 8/8 |
| Flat | Cycle | 111.28 / 51.26 / 7.48 | 89.20 / 54.71 / 9.18 | 94.38 / 55.43 / 8.18 | −15.2%, 21/24 |
| Skew | Initial | 7,326 / 5,970 / 758.3 | 6,372 / 5,739 / 906.3 | 6,151 / 5,556 / 807.7 | −16.0%, 2/2 |
| Skew | Replacement | 7,117 / 3,655 / 734.6 | 5,057 / 2,890 / 886.5 | 5,122 / 2,978 / 788.6 | −28.0%, 7/8 |
| Skew | Cycle | 296.14 / 146.43 / 35.23 | 240.12 / 148.90 / 43.47 | 236.96 / 149.31 / 38.59 | −20.0%, 24/24 |

The new SDK won 15/16 replacement pairs and 45/48 cycles against C#, and 6/16 replacements and 20/48 cycles against the previous SDK. Skewed replacements took 1.3% longer than the previous SDK. Skewed cycles averaged 1.3% less elapsed time but won only 9/24 pairs. The clearest improvement over the previous SDK is allocation. In both schedules the new SDK allocated about 792.5 MiB per flat replacement and 788.5–788.6 MiB per skewed replacement.

### Latency and run conditions

Nearest-rank p50 / p95 milliseconds. Each distribution has 48 single-root moves and 24 cycles. Cycle and busy-rename p95s are the second slowest observation in each group.

| Distribution | Operation | Conventional C# | SDK fc4c3e4a | SDK 08cc2820 |
|---|---|---:|---:|---:|
| Flat | Cycle | 84.08 / 207.00 | 72.52 / 176.96 | 78.48 / 206.55 |
| Flat | Move | 2.23 / 5.72 | 1.79 / 7.25 | 1.87 / 17.98 |
| Flat | Busy, 200 roots | 16.54 / 35.87 | 14.06 / 31.73 | 13.38 / 37.45 |
| Skew | Cycle | 283.88 / 355.96 | 230.54 / 292.04 | 228.65 / 270.15 |
| Skew | Move | 1.90 / 3.49 | 1.54 / 3.21 | 1.56 / 3.95 |
| Skew | Busy, 4,451 roots | 243.93 / 267.17 | 195.49 / 241.41 | 194.08 / 214.83 |

The three slowest UTF-8 flat moves (29.25, 22.91 and 17.98 ms) all occurred in the first schedule. One was the worker's first move. The other two used under 3 ms of client CPU each and under 0.6 ms of measured SQL execution each. The available counters cannot assign the remaining time to a specific cause. The reverse schedule's slowest UTF-8 flat move was 7.00 ms.

Flat cycle means in table order were 148.62 / 115.84 / 126.43 ms in the first schedule and 73.95 / 62.56 / 62.33 ms in reverse. UTF-8 flat replacement time increased versus the parent in both orders (+5.1% and +2.9%). Host CPU headroom was uncontrolled. Both schedules retain all observations, including first use. With two initial builds per arm and distribution, the initial means are especially sensitive to conditions.

### UTF-8 comparison reproduction

The [first schedule](utf8-refresh.json) and [reverse schedule](utf8-refresh-reverse.json) repeat the [full workload](#full-comparison-after-read-scheduling-and-document-transport-changes) with default .NET thread-pool settings, 50-root pages and four concurrent SDK reads. Both use the first store-refresh build's application hosts. The arms are conventional C# (`conventional`), fc4c3e4a (`cohesive`) and 08cc2820 (`compiled`). Only the PostgreSQL adapter DLL differs between SDK arms. The [runner](store_refresh.py) checks host hashes, images and thread-pool settings. All arms passed the 11 checks and detected both seeded defects in both orders. Verification covered 60 publications and 1,008 changes. Statement IDs, call counts and affected rows matched the prior workload.

Retain `/tmp/store-first` from the [previous comparison](#reproducing-the-full-comparison). Run the [summary](store_refresh_summary.py) with either report for one schedule or both reports together.

```sh
python3.13 twelve/store_refresh.py /tmp/utf8-first /tmp/store-first "$sdk" --utf8
python3.13 twelve/store_refresh.py /tmp/utf8-reverse /tmp/store-first "$sdk" --utf8 --reverse
python3.13 twelve/store_refresh_summary.py /tmp/utf8-first/report.json /tmp/utf8-reverse/report.json
```

## Document serialization allocations

**Sending UTF-8 slices directly to Npgsql saved about 98 MiB per 100,000-load replacement.** The prototype closed 65–67% of the total allocation gap on rebuilds and about 60% on incremental cycles. Allocation still exceeded conventional C# by 6.6–7.2% on rebuilds and 9.2–9.4% on cycles. The published SDK remains unchanged.

### Where the bytes go

Mean managed MiB per operation. Each cell shows total / synchronous document packing. The last column is the prototype's remaining total allocation above C#. A cycle consists of seven committed changes. Replacement means exclude the initial build.

| Workload | Conventional C# | SDK fc4c3e4a | UTF-8 trial | Remaining gap |
|---|---:|---:|---:|---:|
| Flat replacement | 743.15 / 110.22 | 890.84 / 143.09 | 792.34 / 45.11 | 49.19 |
| Skewed replacement | 735.47 / 109.84 | 886.54 / 142.70 | 788.41 / 45.11 | 52.95 |
| Flat cycle | 7.49 / 1.13 | 9.19 / 1.45 | 8.18 / 0.45 | 0.69 |
| Skewed cycle | 35.28 / 5.48 | 43.48 / 7.10 | 38.58 / 2.23 | 3.31 |

Two comparisons answer different questions. The current SDK allocates about **33 MiB more** for packing than C# per replacement, roughly 22% of the total gap. Both serialize to UTF-16 strings. C# creates one JSON array string per page, while the SDK creates a string for each document. Bypassing strings entirely saves **98 MiB** because it removes work shared by both approaches. Outside the synchronous packing window, total allocation changed by less than 0.6 MiB per replacement between SDK arms. The driver did not offset the savings with comparable allocations.

The [EventPipe trace](document-trace.json) sampled the skewed path separately. Across two warm replacements per SDK arm, the current transport averaged 97.28 MiB of allocation ticks per replacement at `JsonReaderHelper.TranscodeHelper`. The prototype had no corresponding site among the top sampled sites. Under `AddDocuments`, the prototype still averaged 30.81 MiB of `WriteStackFrame[]` from `System.Text.Json` and 11.85 MiB of array enumerators for items and visits. Reusing the writer still leaves a serializer invocation per document. These are sampled estimates covering the entire batch construction method, including parameter setup. The table uses exact current-thread byte deltas around packing alone.

**Outside serialization**, the skewed prototype spent approximately 442 MiB acquiring sources, 187 MiB binding and validating inputs, 98 MiB projecting and 9 MiB indexing document identities. C# spent about 567 MiB acquiring sources and 48 MiB projecting. C# builds some lookups during acquisition, so compare the combined work through identity construction. That stage costs roughly 121 MiB more in the SDK. The prototype's packing advantage offsets about 65 MiB of it. The largest remaining opportunity is in binding and projection. A single-root move saves only about 1 KiB in packing.

### Timing and scope

Mean milliseconds through commit, including first-use changes. The last column counts matched observations where the prototype was faster than the current SDK.

| Workload | Conventional C# | SDK fc4c3e4a | UTF-8 trial | Wins |
|---|---:|---:|---:|---:|
| Flat replacement | 7,695 | 6,534 | 6,481 | 4/8 |
| Skewed replacement | 7,854 | 6,158 | 5,793 | 4/8 |
| Flat cycle | 105.61 | 96.20 | 90.29 | 13/24 |
| Skewed cycle | 404.58 | 331.49 | 306.27 | 16/24 |

Timing varied by schedule. The prototype was 4.5% faster on flat replacements in the first schedule and 4.6% slower in reverse. Skewed cycles improved in both orders. Use these instrumented runs to assess allocation. A production change warrants a fresh uninstrumented latency comparison.

The [probe](DocumentProbe.cs) reuses an `ArrayBufferWriter<byte>` and an `Utf8JsonWriter` in each sequential worker. The SDK sends nullable `ReadOnlyMemory<byte>` slices as explicit PostgreSQL `text[]` parameters with the existing SQL and transaction. The probe starts at 32 KiB and replaces buffers over 128 KiB before the next page. It measures cumulative managed allocation, excluding retained capacity and server memory from the comparison. Production code should give each active write exclusive buffer ownership through batch completion, respect the connection encoding, bound retained capacity, and test null projections, escaping, oversized payloads, cancellation and concurrent views. The diagnostic's static state assumes one operation at a time.

### Allocation profile reproduction

The [first](document-allocations.json) and [reverse](document-allocations-reverse.json) schedules used the [full comparison](#full-comparison-after-read-scheduling-and-document-transport-changes) workload, default thread-pool settings and 50-root pages. The [runner](document_allocations.py) instruments disposable copies. Archive labels are `conventional` for C#, `cohesive` for SDK strings and `compiled` for UTF-8. The two SDK workers share binaries. All 60 publications and 1,008 changes passed write-set and document verification. Archive tests also compare SQL calls, affected rows and payload lengths after accounting for C# array punctuation. The fixture uses default JSON escaping.

The conventional diagnostic materializes its deferred DTO sequence before serialization to separate projection from packing. Its total includes this temporary array. Phase allocations use approximate process counters across asynchronous work. The packing counter includes key and value arrays on the SDK side and excludes provider setup. The [trace run](document_trace.py) recorded three publications and twelve cycles per SDK worker without lost events. It excludes the first publication and first cycle from site totals. Divide each rebuild group's sampled bytes by two for a per-replacement estimate.

Use the original retirement build and the first full comparison directory from the section below. The [summary](store_refresh_summary.py) reads the archived pair by default and accepts new report paths after `--packing`.

```sh
python3.13 twelve/document_allocations.py /tmp/doc-first "$retirement_build" /tmp/store-first "$sdk"
python3.13 twelve/document_allocations.py /tmp/doc-reverse "$retirement_build" /tmp/store-first "$sdk" --reverse
python3.13 twelve/document_trace.py /tmp/doc-trace /tmp/doc-first
python3.13 twelve/store_refresh_summary.py --packing
```

## Full comparison after read scheduling and document transport changes

**Cohesive completed all 16 replacement rebuilds faster than conventional C# and won 42 of 48 incremental cycles.** Compared with the previous SDK, the new revision cut mean replacement time by 21% on flat and 20% on skewed data. Incremental cycles improved by 9% and 16% respectively. Both schedules favored the updated SDK on these means. The changes cost about 28 MiB more per replacement than the previous SDK.

### Committed work at 100,000 loads

Mean elapsed ms / client CPU ms / managed MiB. The final column compares updated SDK elapsed time with conventional C# and counts faster matched observations. Each cycle includes two single-root moves and five facility renames.

| Distribution | Operation | Conventional C# | SDK 109ba501 | SDK fc4c3e4a | Change vs C# and wins |
|---|---|---:|---:|---:|---:|
| Flat | Initial | 15,533 / 8,145 / 754.5 | 12,171 / 7,847 / 875.2 | 9,155 / 7,097 / 908.1 | −41.1%, 2/2 |
| Flat | Replacement | 11,001 / 5,293 / 742.4 | 9,068 / 4,587 / 862.8 | 7,158 / 3,985 / 890.8 | −34.9%, 8/8 |
| Flat | Cycle | 129.35 / 59.74 / 7.48 | 121.21 / 68.49 / 8.90 | 110.60 / 66.85 / 9.18 | −14.5%, 19/24 |
| Skew | Initial | 9,436 / 6,965 / 750.9 | 9,173 / 7,004 / 872.5 | 7,214 / 6,348 / 903.7 | −23.5%, 2/2 |
| Skew | Replacement | 9,724 / 4,845 / 734.7 | 9,488 / 4,741 / 858.4 | 7,626 / 4,193 / 886.5 | −21.6%, 8/8 |
| Skew | Cycle | 509.60 / 236.91 / 35.23 | 448.91 / 246.81 / 42.08 | 377.06 / 225.78 / 43.47 | −26.0%, 23/24 |

Relative to C#, the new SDK allocated 20–21% more during replacements and 23% more during incremental cycles. Flat cycles also used 12% more client CPU. The skewed 4,451-root rename accounted for 128 of the 133 ms saved per cycle. Its mean fell from 443.91 ms for C# and 373.42 ms for the previous SDK to 315.64 ms.

### Latency spread and first use

Nearest-rank p50 / p95 in milliseconds. Each distribution has 48 moves and 24 observations for each other row, so the cycle and busy-rename p95s are the second slowest observations.

| Distribution | Operation | Conventional C# | SDK 109ba501 | SDK fc4c3e4a |
|---|---|---:|---:|---:|
| Flat | Cycle | 123.23 / 169.69 | 112.10 / 180.34 | 104.41 / 173.38 |
| Flat | Move | 3.00 / 5.62 | 2.73 / 6.95 | 2.53 / 8.93 |
| Flat | Busy, 200 roots | 22.65 / 31.15 | 22.27 / 33.23 | 18.81 / 39.74 |
| Skew | Cycle | 479.40 / 724.27 | 403.28 / 695.06 | 397.72 / 535.32 |
| Skew | Move | 3.17 / 7.72 | 2.77 / 11.16 | 2.93 / 4.80 |
| Skew | Busy, 4,451 roots | 414.03 / 645.66 | 328.05 / 521.50 | 327.67 / 427.62 |

Flat p95s remain higher than C#. Mean move time was 3.60 vs 3.59 ms on flat data and 3.85 vs 3.57 ms on skewed data for the updated SDK and C# respectively. The slowest move for each arm and distribution was a worker's first. Excluding only the first move per worker gives 2.89 vs 3.34 ms flat and 2.80 vs 3.30 ms skewed.

**Order sensitivity.** Flat initial times went from 8.20 / 7.52 / 5.97 seconds in the first schedule to 22.87 / 16.83 / 12.34 in reverse order, in table order. Skewed cycles averaged 392 / 338 / 304 ms in the first schedule and 627 / 559 / 450 ms in reverse. The size of the advantage is sensitive to run conditions. The large-page [diagnostic](#earlier-reads-and-postgresql-payloads) isolated the changes separately. This comparison measures them together at the original 50-root limit.

All arms passed the 11 checks and detected both seeded defects in each schedule. The verifier checked 60 publications and 1,008 individual changes. SQL call and row counts matched the previous workload for every operation. The new upsert and fresh insert have distinct statement IDs 40 and 41.

### Reproducing the full comparison

The [first schedule](store-refresh.json) and [reverse schedule](store-refresh-reverse.json) use the [original full comparison](#full-comparison-with-individual-commits) with independent Linux workers, default .NET thread-pool settings and 50-root pages. Cohesive allows four concurrent reads. Archive arms are conventional C# (`conventional`), [109ba501](https://github.com/cohesivesystems/cohesive/commit/109ba50181e350c9135420083d9e0d758213bf58) (`cohesive`) and [fc4c3e4a](https://github.com/cohesivesystems/cohesive/commit/fc4c3e4ad167df96dc32accada4843c3af6a2ff1) (`compiled`). The [runner](store_refresh.py) verifies the application binaries against the previous comparison and swaps only the Relations and PostgreSQL assemblies for the candidate.

Each worker publishes 100,000 loads once, replaces the generation four times, then executes 12 cycles. Each cycle moves a stop away and back and renames five facilities, with one commit per change. The timer includes application through commit. Source mutations, SQL statistics collection and verification are separate. Workers rotate positions and reverse order in the second schedule. These runs include first use and all outliers. Host CPU headroom was uncontrolled.

Keep the original `/tmp/full-first` hosts and use an SDK checkout containing both revisions. The [summary](store_refresh_summary.py) accepts either or both new reports as arguments and defaults to the checked-in pair.

```sh
python3.13 twelve/store_refresh.py /tmp/store-first /tmp/full-first "$sdk"
python3.13 twelve/store_refresh.py /tmp/store-reverse /tmp/full-first "$sdk" --reverse
python3.13 twelve/store_refresh_summary.py /tmp/store-first/report.json /tmp/store-reverse/report.json
```

## Earlier reads and PostgreSQL payloads

**Starting MongoDB earlier and sending individually serialized documents cut mean latency by 14.7% at 400 roots per page and 13.9% at 800.** The combination was faster than the control in 22 of 24 matched rounds at 400 and 23 of 24 at 800. It allocated an additional 1.14 and 0.85 MiB per large rename. Try both changes in the SDK with regression coverage for missing documents and a scheduling rule that preserves batching on other graphs. Then compare with conventional C# on the same host, including small updates and rebuilds.

Each cell gives mean / nearest-rank p95 milliseconds through commit for a 4,451-root facility rename. There are only 24 observations per cell, so p95 is the second slowest observation. Treat it as descriptive. Allocation is mean managed MiB at 400 / 800.

| Schedule and payload | 400 roots/page | 800 roots/page | MiB |
|---|---:|---:|---:|
| Control | 150.94 / 184.33 | 139.42 / 157.21 | 29.73 / 28.33 |
| Early reads | 144.15 / 179.02 | 133.14 / 157.87 | 29.69 / 28.26 |
| Flat array | 144.08 / 160.67 | 139.28 / 162.24 | 29.37 / 27.77 |
| Early reads + flat array | 136.55 / 157.04 | 128.44 / 141.23 | 29.43 / 27.84 |
| Strings | 140.62 / 151.71 | 131.59 / 154.29 | 30.85 / 29.18 |
| Early reads + strings | 128.78 / 155.51 | 119.99 / 133.02 | 30.86 / 29.18 |

The combined strings variant saved 22.17 / 19.43 ms on average and 18.70 / 17.14 ms at the median of paired differences. Both batch orders favored it. Requiring both observations to have at least 70% host idle immediately before the cycle and 60% during the cycle including verification left 21 / 23 pairs, with savings of 19.53 / 17.47 ms. The sum of all seven timed changes fell from 188.78 to 161.03 ms at 400 and from 173.97 to 151.12 ms at 800.

**Read scheduling.** With the original payload, early reads increased SQL and MongoDB overlap from 1.38 to 10.61 ms at 400 and from 0.85 to 6.64 ms at 800. MongoDB time without SQL fell from 8.79 to 0.11 ms and from 5.78 to under 0.01 ms. Source acquisition fell by 7.35 / 5.59 ms, with the same number of driver calls. The complete rename saved 6.80 / 6.28 ms on average and about 4 ms at both sizes under the headroom filter.

**Document ingestion.** Holding the original schedule fixed, strings shifted JSONB conversion into execution. At 400 roots, planning fell from 25.29 to 0.75 ms while execution rose from 42.83 to 56.19 ms. Planning plus execution fell from 68.12 to 56.94 ms at 400 and from 66.99 to 56.50 ms at 800. Including client serialization, setup and writes, persistence fell from 77.09 to 67.09 ms and from 74.77 to 66.32 ms. Flat arrays used less memory, but the full rename at 800 showed opposite effects across batches and a mean saving of only 0.14 ms.

### Trial design and reproduction

The [runner](store_trials.py) crossed two read schedules with three payloads in disposable copies of SDK `109ba501`. Each of two fresh 100,000-load fixtures started with five verified publications using the control at 50 roots per page. Twelve rounds rotated all twelve combinations of schedule, payload and page size. The second worker ran the complete sequence in reverse. Both used the default .NET thread pool and four concurrent reads. The [archive](store-trials.json) contains all 288 cycles and 2,016 committed changes. Each timed change ended at commit. The verifier checked affected keys and documents outside the timer. This compares SDK variants only.

The control reads seven SQL inputs together. The early schedule first reads carriers, customers, equipment and stops, which unlock the remaining lookups. It moves shipments, tracking events and dispatch notes into the second SQL batch alongside equipment types. That batch runs concurrently with MongoDB reads of facilities, preferences and profiles. Both schedules use one root query, two SQL batches and three MongoDB calls per page.

All variants upsert into the same JSONB column with the same conflict clause, trigger and transaction. The control sends a JSON array of root and body pairs to `jsonb_to_recordset`. Flat sends a text array of keys and one JSON array of bodies, pairing `unnest` and `jsonb_array_elements` by position. Strings sends two text arrays, unnesting aligned keys and individually serialized bodies and casting each body to JSONB. Both alternatives derive bodies from the same key array. These measurements cover populated documents. A production change would also have to preserve SQL NULL for roots with no projected body, which differs from JSON `null`.

Use the same inputs as the [phase profile](#phase-measurements). The [summary](store_trial_summary.py) reads the checked-in archive. To summarize a new run, pass `/tmp/store-trials/report.json` to the summary command.

```sh
python3.13 twelve/store_trials.py /tmp/store-trials "$retirement_build" /tmp/full-first "$sdk"
python3.13 twelve/store_trial_summary.py
```

## Source acquisition and document persistence

**The extra time is concentrated between reading source rows and producing documents.** Cohesive finished source acquisition 3.9–4.6 ms earlier and spent 1.2–3.4 ms less in document writes. By the time the DTOs were ready, Cohesive had spent 13.4–15.5 ms more than conventional C#. The total difference through commit was about 15 ms. Conventional C# builds several lookups during acquisition. Compare through DTO construction to include that work on both sides.

### Large rename on 4,451 roots

Mean milliseconds across 40 matched renames per size. Each cell lists conventional C# / Cohesive. The row through DTOs includes source acquisition, binding and projection. Reverse lookup, serialization, writes and commit are separate. The full rename also includes transaction setup, version checks and other control work.

| Measurement | 400 roots/page | 800 roots/page |
|---|---:|---:|
| Reverse lookup including cursor exhaustion | 7.26 / 9.85 | 5.01 / 7.47 |
| Source acquisition | 62.31 / 58.39 | 50.59 / 46.00 |
| Acquisition through DTOs | 64.26 / 79.72 | 52.86 / 66.30 |
| Client CPU through DTOs | 40.06 / 67.96 | 31.74 / 56.82 |
| Document writes, excluding commit | 82.82 / 79.45 | 77.18 / 76.00 |
| Commit | 2.33 / 1.65 | 1.70 / 1.66 |
| Full rename | 160.84 / 175.68 | 140.90 / 156.23 |

Under the [CPU headroom filter](#load-controls-and-reproduction), 24 pairs at 400 and 27 at 800 qualified. The elapsed gap through DTO construction was still 12.5 and 13.3 ms. The complete rename took 144.6 / 158.3 ms at 400 and 131.7 / 146.7 ms at 800.

### Where reads overlap

The [driver timeline](StoreTimeline.cs) measures each provider until it finishes reading and materializing its rows. The first three rows partition the union of provider intervals. Time with multiple MongoDB calls active counts once. The outer acquisition clock also includes small gaps between calls. The final two rows measure different scopes and are not additive.

| Mean ms per rename | 400 roots/page | 800 roots/page |
|---|---:|---:|
| PostgreSQL active alone | 45.86 / 44.27 | 41.19 / 37.78 |
| PostgreSQL and MongoDB active together | 15.27 / 2.38 | 9.30 / 0.93 |
| MongoDB active alone | 1.04 / 11.48 | 0.00 / 7.16 |
| PostgreSQL source statement execution | 38.27 / 30.57 | 35.94 / 28.32 |
| Root driver call including joined fields where applicable | 15.53 / 6.61 | 10.59 / 4.94 |

C# joins forward fields into the root read, reads stops and overlaps the remaining SQL collections with the three MongoDB providers. The SDK batches seven independent SQL traversals together. Its next batch reads equipment types alongside MongoDB. This leaves little SQL work to overlap with the name lookups. MongoDB-only time bounds the possible saving from perfect overlap at the measured durations. An experiment could split the first SQL batch after carriers, customers, equipment and stops, then start MongoDB while reading the remaining collections and equipment types. Preserve the same dependency checks and measure whether the schedule affects both latency and CPU.

### What the write clock includes

The persistence phase includes conventional delete plus insert or the SDK upsert, with the same write-monitor trigger. The earlier aggregate `writeMs` field counted only insert or upsert on the server. These figures include the delete using the stored per-statement evidence. WAL includes the trigger's writes. PostgreSQL buffer reads can hit the operating system cache.

| Mean per rename | 400 roots/page | 800 roots/page |
|---|---:|---:|
| PostgreSQL write execution, ms | 48.63 / 46.68 | 46.17 / 45.63 |
| Write wall time less execution, ms | 34.19 / 32.77 | 31.01 / 30.37 |
| Write WAL, MiB | 5.19 / 4.63 | 4.13 / 5.12 |
| Source shared blocks read | 5,091 / 4,207 | 4,643 / 3,944 |
| Write shared blocks dirtied | 632 / 736 | 611 / 732 |

### Replaying the exact payloads

A separate run enabled PostgreSQL planning counters. After each verified rename, the [replay](PayloadProbe.cs) sent the original serialized strings over the same connection in a new transaction. One command checked the text byte length. Another cast the same text parameter to JSONB and checked the array length. Each ran once per page, without changing documents. The first pair warmed up the connection. Eight more pairs alternated order.

| Diagnostic | 400 roots/page | 800 roots/page |
|---|---:|---:|
| Actual write planning, ms | 23.64 / 25.92 | 22.43 / 22.99 |
| Actual write execution, ms | 49.22 / 47.27 | 48.96 / 43.79 |
| Actual write wall time, ms | 78.39 / 77.94 | 75.56 / 70.13 |
| Serialized payload, MiB | 2.16 / 2.27 | 2.16 / 2.26 |
| Text byte length, ms | 2.54 / 2.66 | 2.34 / 2.26 |
| JSONB array length, ms | 24.21 / 24.28 | 24.33 / 24.68 |
| JSONB replay planning, ms | 21.52 / 21.71 | 21.96 / 22.37 |

The JSONB replay added 21.6–22.4 ms per rename, mostly charged to planning in this configuration. This is consistent with conversion accounting for much of the apparent write gap on both sides. Planning also includes other work. The replay uses scalar queries, and changing the plan strategy could move conversion into execution. These timings do not establish a saving from preparing statements. Each arm and size has one live write observation here and eight replays of its payload. The first C# diagnostic averaged 57% host idle. Use the main matched profile for comparisons between implementations.

### Store profile reproduction

Two mirrored batches on pinned Linux images used default .NET worker settings, four concurrent SDK reads and 100,000 skewed loads. The [main profile](store-profile.json) verified 20 publications and 1,120 individual changes. The [payload diagnostic](payload-costs.json) verified two additional publications and 28 changes. It used opposite size orders for the two arms. An initial payload-only check motivated rerunning with the live write planning counters retained. The table uses the latter run. Instrumentation stays in disposable copies of SDK 109ba501 and the application hosts.

Use the same directories as the [phase profile](#phase-measurements). The [summary](store_summary.py) reads both archives. The frozen statement IDs are in the [statement list](current-overlap.json).

```sh
python3.13 twelve/store_profile.py /tmp/store-profile "$retirement_build" /tmp/full-first "$sdk"
python3.13 twelve/payload_costs.py /tmp/payload-costs "$retirement_build" /tmp/full-first "$sdk"
python3.13 twelve/store_summary.py
```

## Compiled scalar output checks

**Compiling one predicate per DTO cut projection CPU by 23% at 400 roots per page and 18% at 800.** The gains through commit were smaller and varied by page size. Keep the existing SDK implementation for now. The trial adds expression compilation and retains the general fallback, with no consistent improvement in tail latency.

The [disposable implementation](guard_probe.py) combines output guards in constructor order, short-circuiting on failure. The [specialized check](GuardProbe.cs) accepts ordinary strings and Int64 values that pass the same Int32 range conversion as the validator. It runs the original predicate for every other representation and every constrained field. This matters because the [general validator](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive/Model/ObservationValidator.cs#L1079-L1092) also accepts some date and time representations for string fields. Presence, nullability, snapshot admission, scalar slot checks and the general evaluation fallback remain intact.

### Results for the 4,451-root rename

Means in milliseconds except where marked. Each row compares 32 matched rounds. Wins count lower values for the compiled variant. P95 uses nearest rank across each arm, so the second slowest observation determines it.

| Metric | Original 400 | Compiled 400 | Wins | Original 800 | Compiled 800 | Wins |
|---|---:|---:|---:|---:|---:|---:|
| Projection CPU | 8.78 | 6.73 | 29/32 | 9.02 | 7.40 | 23/32 |
| Projection elapsed | 8.45 | 6.61 | 29/32 | 8.58 | 7.12 | 24/32 |
| Rename CPU | 73.20 | 70.62 | 20/32 | 65.68 | 66.25 | 13/32 |
| Rename elapsed | 158.37 | 155.50 | 19/32 | 146.34 | 147.05 | 19/32 |
| Rename p95 | 176.81 | 184.00 | — | 172.28 | 181.69 | — |
| Rename managed MiB | 29.37 | 29.37 | — | 27.81 | 27.70 | — |
| Seven-change cycle elapsed | 190.92 | 188.77 | 20/32 | 179.99 | 181.07 | 20/32 |

Projection CPU improved in both batches at both sizes. At 800 the mean rename was 4.26 ms slower in the first batch and 2.85 ms faster in the second. The median paired change favored compilation by 3.55 ms at 400 and 2.28 ms at 800. The higher p95 readings warrant caution given the sample count.

The [low-load criteria](#load-controls-and-reproduction) retained 25 complete pairs at 400 and 21 at 800. Projection CPU fell by 1.83 and 1.60 ms respectively. Mean rename time fell by 4.43 and 1.54 ms. The full sample remains primary because the filter includes CPU consumed by each operation.

### Verification and reproduction

Before timing, each worker compared the compiled predicate against the original validator on 26 values across 32 combinations of field level (root or child), scalar type, presence, nullability and constraints. Cases included undefined, null, string and date/time representations, integer boundaries and overflow, fractional numbers, nonfinite values, arrays and bytes. All 832 decisions matched per worker, with 148 accepted and 684 rejected. This matrix exercises the supported scalar paths and fallback, without claiming exhaustive equivalence.

Two fresh Linux workers ran sequentially against the same SDK revision 109ba501 with default thread-pool settings and four concurrent SDK reads. Each worker precompiled both variants, made five 50-root publications, then ran 16 rounds rotating the four size and variant combinations. Worker two reversed the schedule. All ten publications and 896 separately committed updates passed the document and write-set checks using direct projection. Compilation cost is outside the measurements. Only the outer phase timers were active during measurement.

Use the same directories as the [phase profile](#where-high-fanout-refreshes-spend-client-cpu). The [summary](guard_summary.py) reads the [archived comparison](guard-trials.json).

```sh
python3.13 twelve/fanout_trials.py /tmp/guard-trials "$retirement_build" /tmp/full-first "$sdk" --guards
python3.13 twelve/guard_summary.py
```

## Compiled projection readers

**Output validation is the largest measured reader cost.** The 4,451-root facility rename checks 40,059 projected records, including eight children per load. The final output checks took about 2.6 ms at either page size. Forward lookups and scalar copies each took about 1.5–1.8 ms. Even eliminating all output check time would save only a small part of the [roughly 28 ms client CPU gap through projection](#where-high-fanout-refreshes-spend-client-cpu).

The [compiled reader](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive.Relations/Authoring/CompiledPageReader.cs) follows relationships, reads scalar fields and checks the contract of each projected slot. The [typed factory](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive.Relations/Authoring/TypedPageProbe.cs#L58-L114) separately validates the target fields before constructing the DTO. The two contracts can differ.

### Cost per large rename

Each cell is the mean elapsed time in ms after subtracting the mean empty stopwatch interval per call. Each size has 16 observations per variant. The grouped and individual readings come from separate cycles and overlap in scope.

| Grouped measurement | 400 roots | 800 roots |
|---|---:|---:|
| Build forward indexes | 0.32 | 0.18 |
| Follow forward relationships | 1.66 | 1.78 |
| Copy scalar fields and check slot contracts | 1.50 | 1.54 |
| Validate output fields | 2.57 | 2.57 |

| Individual measurement | Calls | 400 roots | 800 roots |
|---|---:|---:|---:|
| Read and extract forward key | 35,608 | 0.47 | 0.51 |
| Resolve key and fetch target row | 35,608 | 1.19 | 1.32 |
| Read scalar from snapshot | 111,275 | 0.83 | 0.80 |
| Check scalar slot contract | 111,275 | 0.24 | 0.23 |

Resolving the target costs more than extracting the key. The individual scalar measurements omit some work included in the grouped copy, including the generated expression's slot access. Clock overhead is substantial at this scale. Projection with the original reader took 8.47 / 8.90 ms at 400 / 800. Group clocks raised that to 15.23 / 15.43 ms, and per-field clocks to 23.64 / 23.34 ms. Subtracting an empty bracket cannot undo changes in code generation, cache behavior or scheduling. Use the measurements to rank costs, with the [unmetered benchmark](#larger-pages-for-high-fanout-changes) as the latency reference.

### Independent validation timing

A fourth variant repeated the original output checks three extra times with the original reader and no inner clocks. For each round we divided the projection CPU difference from control by three. The median added process CPU per pass was **2.92 / 2.46 ms**, positive in all 32 comparisons. Repeated checks see warm data, so this is a cross-check on scale. It does not predict savings from a particular optimization.

The [CPU headroom filter](#load-controls-and-reproduction) retained seven complete rounds at 400 and eight at 800, requiring all four variants to qualify. Output validation remained largest at 2.48 / 2.13 ms, followed by forward lookups at 1.42 / 1.53 ms. Median CPU per additional guard pass was 2.73 / 2.47 ms.

The [follow-up experiment](#compiled-scalar-output-checks) tests a direct output check for unconstrained, single-valued strings and integers when the compiler can prove equivalence with the [general validator](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive/Model/ObservationValidator.cs#L372-L415). Preserve nullability, presence, integer ranges and fallback for unproven contracts. This investigation leaves SDK behavior unchanged.

### Reader profile reproduction

An initial diagnostic rotated six positions for the first six rounds and then repeated a fixed order. We excluded that run, fixed rotation and added the independent validation timing. The [archived run](reader-profile.json) uses two fresh SDK workers sequentially. Each ran five publications at 50 roots followed by eight rounds of all four variants at both sizes. The schedule rotates every position and reverses for the second worker. Default .NET thread-pool settings and four concurrent SDK reads stay fixed. Ten publications and 896 individually committed updates passed document and write-set verification. Archive tests check the direct path, counts and order.

The [instrumentation](reader_probe.py) and [clocks](ReaderProbe.cs) run in a disposable build of 109ba501. Use the same directories as the [phase profile](#where-high-fanout-refreshes-spend-client-cpu). The [summary](reader_summary.py) includes raw and adjusted readings.

```sh
python3.13 twelve/fanout_trials.py /tmp/reader-profile "$retirement_build" /tmp/full-first "$sdk" --readers
python3.13 twelve/reader_summary.py
```

## Request reuse, snapshot capacity and projection detail

**The larger snapshot buffer saved about 5% of total allocation without a clear latency improvement.** Reusing request dictionaries saved another roughly 0.4–0.6 MiB on its own. Neither change earned a default SDK change in this experiment. These are disposable variants of 109ba501. The [previous comparison](#where-high-fanout-refreshes-spend-client-cpu) measured conventional C# separately.

### Binding experiments

The [trial runner](fanout_trials.py) changes two things independently.

- **Reuse** keeps a stack of request dictionaries local to one page. A dictionary becomes available only after all reads in its batch finish and its rows have been matched to owners. Clearing the dictionary leaves the owner sets referenced by downstream rows intact. This can save allocations across batches but does little for several simultaneous requests.
- **Larger** raises the scalar snapshot chunk limit from 1,024 to 8,192 fields. This keeps two children per load in one chunk at these page sizes, avoiding a second representation of the admitted rows. Each backing array has at most 64 KiB of element storage on this fixture. The trial preserves scalar validation, immutable storage, decimal fallback, duplicate checks and dependency limits. Total allocation does not measure peak live memory.

Each row represents 20 verified 4,451-root renames. Times are milliseconds. Allocation is managed MiB per rename. Wins compare elapsed time against the same round's control at the same size.

| Roots | Trial | Mean | Median | Binding CPU | Total MiB | Wins |
|---:|---|---:|---:|---:|---:|---:|
| 400 | Control | 159.11 | 155.95 | 12.08 | 29.54 | — |
| 400 | Reuse | 157.78 | 155.26 | 12.48 | 28.97 | 9/20 |
| 400 | Larger | 162.07 | 155.91 | 11.90 | 28.11 | 10/20 |
| 400 | Both | 167.07 | 157.11 | 12.43 | 27.65 | 9/20 |
| 800 | Control | 144.14 | 143.46 | 11.10 | 27.90 | — |
| 800 | Reuse | 149.02 | 148.01 | 10.57 | 27.54 | 5/20 |
| 800 | Larger | 146.44 | 142.66 | 10.15 | 26.39 | 9/20 |
| 800 | Both | 164.22 | 144.25 | 10.02 | 26.02 | 10/20 |

The larger buffer allocated less in 40/40 comparisons. With the [host headroom filter](#load-controls-and-reproduction) applied to both observations, the mean elapsed differences for that variant were −0.98 ms at 400 (13 pairs) and −0.08 ms at 800 (18 pairs). The combined 800-root mean includes a 513.97 ms observation with 436.43 ms inside the database write. That one observation makes the mean a poor estimate of the typical difference.

### Inside direct projection

The [separate timing probe](FanoutProbe.cs) recorded 20 renames per size using the original binding and snapshot logic. The times below are approximate elapsed milliseconds per rename after subtracting the mean cost of an empty bracket scaled by call count. The probe uses synchronous thread allocation counters. Clock overhead, scheduling and overlapping runtime work limit precision. These regions omit some loop and index setup costs and should not be summed to reconstruct uninstrumented latency.

| Region | 400 roots | 800 roots |
|---|---:|---:|
| Group child positions and prepare slots | 0.61 | 0.76 |
| Order roots through first iteration | 0.26 | 0.21 |
| Read and validate roots, copy fields | 2.02 | 2.11 |
| Find first child positions | 0.53 | 0.60 |
| Read and validate children, extract rank | 3.44 | 3.44 |
| Construct child DTOs and append | 0.65 | 0.64 |
| Sort children | 0.18 | 0.17 |
| Allocate and fill collection arrays | 1.02 | 0.79 |
| Construct root DTOs | 0.18 | 0.18 |

Root and child reads account for about 5.5 ms across 4,451 roots and 35,608 children. Child ordering is cheap here because every collection has two items. A useful next probe would separate forward lookups, scalar field access and output guards inside the [compiled readers](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive.Relations/Authoring/TypedPageProbe.cs#L120-L161) before changing projection code.

### Trial reproduction

Two fresh SDK workers ran sequentially with default .NET worker settings. Each published five generations at size 50, then ran ten rounds of all five variants at both sizes. Each round rotated the starting position. The second worker reversed the schedule. Every trial used the same instrumented binary, switching variants between cycles. The detailed stopwatch ran only in the fifth variant. All ten publications and 1,400 separately committed changes passed the original write-set and document checks with direct projection. These observations apply to this data distribution. A production change would need separate coverage of unusual shapes and boundary sizes.

Use the same directories as the [phase profile](#where-high-fanout-refreshes-spend-client-cpu). The [summary](fanout_trial_summary.py) reads the [complete trial archive](fanout-trials.json).

```sh
python3.13 twelve/fanout_trials.py /tmp/fanout-trials "$retirement_build" /tmp/full-first "$sdk"
python3.13 twelve/fanout_trial_summary.py
```

## Where high-fanout refreshes spend client CPU

**Input handling and projection explain most of the difference.** For a facility rename affecting 4,451 loads, these steps together cost Cohesive an extra 28.3 ms of process CPU at 400 roots per page and 27.9 ms at 800. They also account for about 6.8 MiB of the 7.4–7.5 MiB allocation gap. JSON adds only 0.14 and 0.55 ms of CPU respectively. Doubling the page limit halves the number of pages from 12 to 6, but much of the extra work still scales with the rows.

### Phase measurements

Means over 40 renames per size and implementation. Each cell shows conventional C# / Cohesive. Allocations are approximate managed MiB. The last row includes reverse routing, transaction control, document identity checks, command setup and writes as applicable.

| Phase | CPU ms at 400 | CPU ms at 800 | MiB at 400 | MiB at 800 |
|---|---:|---:|---:|---:|
| Source reads and input binding | 39.87 / 60.67 | 30.57 / 50.52 | 14.17 / 19.41 | 12.61 / 17.86 |
| Projection | 2.05 / 9.53 | 1.79 / 9.76 | 2.12 / 3.72 | 2.12 / 3.63 |
| Document JSON | 4.52 / 4.66 | 4.25 / 4.79 | 5.11 / 5.42 | 5.23 / 5.57 |
| Entire rename | 57.04 / 85.98 | 44.74 / 75.69 | 21.76 / 29.26 | 20.29 / 27.73 |

The two implementations organize input work differently. Conventional C# joins some inputs in PostgreSQL and builds several lookups while reading. Its projection starts at stop grouping. The SDK separately prepares requests, admits immutable snapshots, matches rows to owners and then performs grouping and typed projection. **The closest comparable boundary is through completed DTOs.** At 400, elapsed time to read, bind and project totaled 62.2 / 81.1 ms. At 800 it totaled 52.7 / 71.4 ms. Projection alone includes different tasks in each implementation.

### Inside Cohesive binding

These costs are included in the first row above. The measured SDK source calls outside this breakdown used another 46.81 and 37.77 ms of CPU respectively. The provider clock spans concurrent reads through their join, so it includes driver work and overlaps I/O.

| Binding step | CPU ms at 400 | CPU ms at 800 | MiB at 400 | MiB at 800 |
|---|---:|---:|---:|---:|
| Admit roots and set up page | 1.08 | 0.85 | 0.61 | 0.60 |
| Prepare lookup keys and owners, schedule requests | 4.69 | 4.74 | 3.64 | 3.50 |
| Admit related rows to snapshots | 5.79 | 5.12 | 3.30 | 3.29 |
| Match related rows to owners | 2.27 | 2.03 | 0.70 | 0.67 |
| Final coverage and placement check | 0.03 | 0.02 | <0.01 | <0.01 |
| Total binding | 13.85 | 12.76 | 8.25 | 8.06 |

Request preparation and related-row admission together account for 84% of binding allocations. A useful next experiment is to isolate the owner sets and sorted key arrays in [request preparation](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive.Relations/Authoring/RootedPage.cs#L219-L274) for high-sharing inputs. Any change must preserve distinct-owner accounting, overflow detection and snapshot validation. The phase measurements do not identify individual allocation sites. A separate projection probe could split [grouping](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive.Relations/Authoring/IndependentCollections.cs#L123-L144) from [typed construction and ordering](https://github.com/cohesivesystems/cohesive/blob/109ba50181e350c9135420083d9e0d758213bf58/src/Cohesive.Relations/Authoring/TypedPageProbe.cs#L120-L158).

### Controls and reproduction

The [runner](fanout_profile.py) uses disposable instrumented copies of 109ba501 and the prior trial's verified reference sources. Two mirrored batches each ran five 50-root publications per worker followed by 40 seven-change cycles alternating 400 and 800. Both the size order and the initial worker reverse in batch two. Default .NET worker settings and four concurrent SDK reads remain fixed. All 20 publications and 1,120 updates passed the document and write-set checks. The archive tests check page counts, all 11 input admissions and attachments per SDK page, direct projection without fallback, and one JSON serialization per page.

The [low-load filter](#load-controls-and-reproduction) retained 27 pairs at 400 and 25 at 800. The extra CPU through projection remained 27.8 and 26.2 ms. Across both batches separately the difference ranged from 25.7 to 30.8 ms. The [unmetered comparison](#larger-pages-for-high-fanout-changes) remains the latency benchmark. The profiler adds boundaries and materializes the conventional deferred document sequence into an array before serialization. SDK JSON includes enumeration of the root/body envelope. Process clocks include background activity, and allocation deltas use the approximate process counter, which can shift bytes between adjacent phases. Timers exclude source mutation and independent verification.

Run from materialized-view with the original retirement source build, first full refresh output and SDK checkout containing 109ba501. The [summary](fanout_profile_summary.py) reads the [archived profile](fanout-profile.json).

```sh
python3.13 twelve/fanout_profile.py /tmp/fanout-profile "$retirement_build" /tmp/full-first "$sdk"
python3.13 twelve/fanout_profile_summary.py
```

## Larger pages for high-fanout changes

**400 roots is a good starting point for this workload.** Raising the page limit from 50 to 400 reduced the 4,451-root facility rename from 90 pages to 12. Cohesive averaged 184 ms instead of 329 ms, winning all 40 within-round comparisons. Conventional C# improved more, from 349 to 161 ms. At 400 the SDK took 14% longer and allocated 34% more than C# on the rename.

### Latency and cost

Each cell with two numbers gives conventional C# / Cohesive. These are all 40 cycles per size per implementation, including first use and load spikes. The rename is one of the seven separately committed changes in the cycle. Percentiles use nearest rank.

| Roots per page | Pages | Rename mean ms | Rename p95 ms | Cycle mean ms | Cycle p95 ms |
|---:|---:|---:|---:|---:|---:|
| 50 | 90 | 349 / 329 | 522 / 476 | 409 / 385 | 628 / 559 |
| 100 | 45 | 253 / 258 | 362 / 348 | 300 / 307 | 423 / 413 |
| 200 | 23 | 201 / 222 | 350 / 341 | 246 / 266 | 410 / 402 |
| 400 | 12 | 161 / 184 | 209 / 245 | 204 / 225 | 263 / 312 |
| 800 | 6 | 154 / 178 | 200 / 260 | 199 / 225 | 278 / 337 |

Mean costs for the large rename follow. SQL calls count PostgreSQL statement executions. They can share a driver round trip. Client CPU and database execution may overlap.

| Roots per page | SQL calls | Client CPU ms | SQL execution ms | Managed MiB | GC pause ms |
|---:|---:|---:|---:|---:|---:|
| 50 | 724 / 995 | 163 / 170 | 133 / 112 | 31.93 / 38.07 | 2.34 / 2.61 |
| 100 | 364 / 500 | 104 / 124 | 108 / 99 | 26.38 / 32.33 | 1.72 / 2.42 |
| 200 | 188 / 258 | 75 / 105 | 96 / 94 | 24.27 / 32.12 | 2.34 / 3.03 |
| 400 | 100 / 137 | 58 / 82 | 89 / 86 | 22.01 / 29.52 | 2.27 / 3.63 |
| 800 | 52 / 71 | 44 / 73 | 89 / 90 | 20.67 / 28.13 | 2.90 / 4.96 |

Going from 400 to 800 saved the SDK 5.80 ms on the rename and 0.55 ms per cycle. The cycle improved by 7.98 ms in the first batch and slowed by 6.88 ms in the second. The four smaller renames together averaged 49.6, 36.4 and 40.4 ms at 50, 400 and 800. Each single-root move averaged 2.85, 2.56 and 3.17 ms. All smaller changes already fit one page at 200, so higher limits save no more pages there. Total allocation fell as pages grew, but this experiment did not measure peak memory.

### Host load and interpretation

129 of 200 pairs met the [previous CPU headroom criteria](#load-controls-and-reproduction). The low-load subset favors 800 on mean elapsed time. The p95 ordering varies with load and each subset has only 24–28 observations per size.

| Roots per page | Pairs | Rename mean ms | Rename p95 ms | Cycle mean ms | Cycle p95 ms |
|---:|---:|---:|---:|---:|---:|
| 50 | 27 | 293 / 275 | 380 / 329 | 344 / 324 | 428 / 379 |
| 100 | 24 | 220 / 223 | 263 / 267 | 262 / 267 | 313 / 318 |
| 200 | 25 | 173 / 196 | 211 / 236 | 212 / 235 | 260 / 278 |
| 400 | 28 | 152 / 174 | 177 / 193 | 191 / 212 | 221 / 236 |
| 800 | 25 | 137 / 162 | 156 / 185 | 177 / 200 | 211 / 234 |

Restricting comparisons to rounds where **both sizes** met the criteria, 400 beat 50 on the SDK rename in 21/21 rounds by an average 101 ms. Going from 400 to 800 saved 8.4 ms in the matched subset, with 13/19 wins. For an application prioritizing large renames under light load, 800 merits testing. At 400 and 800, the clearest remaining gap against C# is client CPU. The [phase profile](#where-high-fanout-refreshes-spend-client-cpu) separates binding, projection and document serialization at both sizes.

### Reproduction and scope

Two fresh mirrored batches each started with five publications of 100,000 skewed loads at 50 roots per page per implementation. Each worker then reused its published store for 20 rounds of five cycles, rotating the size order one position per round and reversing it in the second batch. The two arms used the same size and source changes at each step, alternating the lead in ABBA blocks. All 20 publications and 2,800 individual changes passed document and write-set verification.

The [runner](fanout_pages.py) uses the same SDK 109ba501, default .NET thread pool and four concurrent SDK reads as the monitored repeat. It prebinds each size outside timing. The fixture has two rows per collection per root. Both arms keep provider overflow detection with a source cap of twice the root limit. The SDK dependency cap stays at 24 times the root limit. These ratios are fixture-specific. The trial changes the page and associated safety limits together and leaves the checked-in references and SDK defaults unchanged.

Use the same source build and full refresh output as the monitored repeat. The [summary](fanout_summary.py) reads the [complete archive](fanout-pages.json).

```sh
python3.13 twelve/fanout_pages.py /tmp/fanout-pages "$retirement_build" /tmp/full-first
python3.13 twelve/fanout_summary.py
```

## Skewed incremental latency under monitored load

**The earlier p95 disadvantage did not repeat.** With CPU headroom, Cohesive finished sooner in 76 of 98 paired cycles. The difference varied by run. Mean cycle time was nearly tied in the first run (289 ms C# vs 288 ms SDK) and favored the SDK in the second (299 vs 263 ms). Cohesive won 38 of 49 pairs in each starting position.

| Scope | Pairs | Mean ms, C# / SDK | p50 ms, C# / SDK | p95 ms, C# / SDK | Maximum ms, C# / SDK |
|---|---:|---:|---:|---:|---:|
| All cycles | 104 | 303.6 / 283.1 | 287.5 / 270.3 | 426.9 / 339.6 | 522.8 / 787.9 |
| Low-load cycles | 98 | 294.2 / 274.6 | 286.9 / 269.5 | 348.0 / 325.2 | 490.1 / 370.4 |
| Low load, 4,451-root rename | 98 | 251.3 / 233.2 | 243.9 / 227.4 | 297.5 / 283.4 | 436.2 / 316.1 |
| Low load, other six changes combined | 98 | 43.0 / 41.5 | 42.0 / 40.5 | 52.4 / 48.9 | 60.6 / 62.0 |

The large facility rename accounted for 58 of the 64 ms separating the ten slowest low-load SDK cycles from the other 88 on average. Client CPU rose from 147 to 177 ms and summed PostgreSQL statement execution from 106 to 122 ms. GC pauses rose from 2.45 to 2.82 ms and JIT time from 4.37 to 7.25 ms. These counters can overlap. The largest opportunity is the work across the 90 pages of that rename. Neither GC nor compilation time explains most of the difference.

Six pairs missed the during-run CPU threshold. The worst SDK cycle spent 740 of 788 ms on the rename, with host idle averaging 26.6% over the worker turn. Its matched C# cycle took 516 ms at 41.8% idle. VM CPU, I/O and memory pressure occupied approximately 0.14%, 0.27% and 0% of that pair's observation window. This is consistent with host contention, but the counters cannot establish causality. The [previous comparison](#full-comparison-with-individual-commits) had no host telemetry, fewer samples and a third worker. Its p95 of 686 vs 967 ms should not be attributed to host load alone.

### Load controls and reproduction

Two mirrored batches each used fresh conventional and 109ba501 workers with the original 100,000-load skew, five committed publications, four concurrent SDK reads and default .NET thread pool. Each worker then ran 52 seven-change cycles, alternating the lead in ABBA blocks. The 20 publications and 1,456 individual changes passed the original document and write-set checks. Latencies include first use and use nearest-rank percentiles. Each cycle sums seven independent commit times. The gate, source mutations, correctness checks and statistics collection are outside those times.

The macOS runner samples per-core ticks every half second before each pair, waiting up to six seconds for at least 70% idle. Low-load pairs also require at least 60% idle averaged over **each** worker turn, including validation. Both arms stay together. This filter includes CPU consumed by the benchmark itself and may select faster turns. The all-cycle row retains every pair. Linux pressure deltas are VM-wide and include both turns. The machine remained shared. An earlier attempt stopped when aggregate host counters returned identical snapshots. The archived run restarted from fresh stores using per-core snapshots.

Use the original retirement source build and [first full refresh](#full-comparison-with-individual-commits) output on macOS with Docker. The runner checks the runtime files against that archive and replaces only the timing executable to extend the schedule and capture client counters. The [summary](skew_summary.py) reads the [complete archive](skew-tail.json).

```sh
python3.13 twelve/skew_tail.py /tmp/skew-tail "$retirement_build" /tmp/full-first
python3.13 twelve/skew_summary.py
```

## Full comparison with individual commits

The [first schedule](full-refresh.json) and [reverse schedule](full-refresh-reverse.json) compare conventional C#, the [previous SDK](#fresh-generation-inserts-and-scalar-snapshot-reads) at da740d57 and [109ba501](https://github.com/cohesivesystems/cohesive/commit/109ba50181e350c9135420083d9e0d758213bf58) from the batch comparison. Archive labels are `conventional`, `cohesive` and `compiled` respectively. We kept the original single-change application, 50-root pages, four concurrent SDK reads, Linux images and default .NET thread pool. Only the Relations and PostgreSQL assemblies differ between SDKs.

Each schedule rotated the three workers on independent stores. Each worker published 100,000 loads five times, then ran 12 cycles of seven separately committed changes. Each cycle moves one stop to another facility and back and renames five facilities. Source mutations, verification and SQL statistics collection are outside the timer. All three arms passed the 11 checks and detected both seeded defects in each schedule. Across both distributions the workers verified 60 publications and 1,008 changes.

### Publication and update costs

Means include first use and all outliers. Each cell shows elapsed ms / client CPU ms / managed MiB. Wins count matched positions where 109ba501 finished sooner than conventional C#.

| Distribution | Operation | C# | da740d57 | 109ba501 | Wins |
|---|---|---:|---:|---:|---:|
| Flat | Initial | 7,854 / 6,057 / 761.5 | 6,553 / 5,455 / 878.4 | 7,656 / 6,091 / 881.8 | 1/2 |
| Flat | Replacement | 8,018 / 4,198 / 742.4 | 6,927 / 3,742 / 862.8 | 7,639 / 3,954 / 862.8 | 5/8 |
| Flat | Cycle | 92.91 / 47.41 / 7.48 | 86.07 / 55.57 / 8.92 | 85.09 / 54.39 / 8.90 | 22/24 |
| Skew | Initial | 10,392 / 6,957 / 754.0 | 6,770 / 5,564 / 872.8 | 5,781 / 5,103 / 875.8 | 2/2 |
| Skew | Replacement | 8,653 / 4,338 / 734.7 | 6,439 / 3,525 / 858.4 | 6,592 / 3,536 / 858.4 | 8/8 |
| Skew | Cycle | 422.23 / 202.76 / 35.24 | 423.02 / 219.56 / 42.15 | 423.70 / 228.91 / 42.08 | 17/24 |

Skewed replacements took 23.8% less time than C#. Flat replacements averaged 4.7% less, but the ordering flipped between runs (8.46 vs 7.78 s, then 6.82 vs 8.26 s). The previous SDK was faster on six of eight flat replacements. The changes target incremental work, and this experiment gives no evidence of a rebuild improvement over da740d57. Initial builds have only two samples per cell.

### Incremental latency

Nearest-rank p50 / p95 in ms across 24 cycles, 48 individual moves and 24 busy facility changes per arm and shape. The last two operations are already included in the cycle.

| Distribution | Operation | C# | da740d57 | 109ba501 |
|---|---|---:|---:|---:|
| Flat | Cycle | 86.87 / 110.01 | 82.22 / 114.93 | 80.52 / 108.76 |
| Flat | Move | 2.00 / 3.71 | 2.13 / 5.34 | 1.81 / 3.93 |
| Flat | Busy, 200 roots | 17.50 / 24.90 | 15.36 / 25.92 | 15.63 / 22.15 |
| Skew | Cycle | 324.88 / 686.01 | 290.52 / 795.21 | 336.54 / 966.86 |
| Skew | Move | 2.25 / 8.38 | 2.36 / 14.85 | 2.39 / 13.22 |
| Skew | Busy, 4,451 roots | 275.27 / 600.44 | 245.60 / 693.64 | 274.68 / 832.56 |

The SDK eliminated two reverse SQL calls per move. All other statement counts and row counts matched the corresponding baseline. Excluding each worker's first move, mean flat move time fell from 2.27 to 1.92 ms against da740d57 (C# 2.14 ms). First moves averaged 22.54 ms on the new SDK vs 13.48 ms on C#. Cycle allocation remained about 19% above C# in both shapes.

All three arms slowed in the reverse skewed schedule. Mean cycle times rose from 304 / 276 / 285 ms to 541 / 570 / 563 ms in table order. The busy rename alone averaged 358 ms on 109ba501 and accounts for most of the tail. With 24 cycles the p95 is the second slowest observation. The [monitored repeat](#skewed-incremental-latency-under-monitored-load) checks whether that tail persists with more CPU headroom.

To reproduce from materialized-view, retain the first [optimized build](#fresh-generation-inserts-and-scalar-snapshot-reads) and [batch build](#optimized-batches-against-conventional-c) directories. The runner checks binary hashes against both archives before qualification.

```sh
python3.13 twelve/full_refresh.py /tmp/full-first /tmp/optimized-first "$fast_build"
python3.13 twelve/full_refresh.py /tmp/full-reverse /tmp/optimized-first "$fast_build" --reverse
```

## Optimized batches against conventional C#

[Full percentile tables by shape and stream](fast-percentiles.md) · [SDK changes](https://github.com/cohesivesystems/cohesive/commit/109ba50181e350c9135420083d9e0d758213bf58)

The SDK now prepares one validated reader for each input route in a batch and accumulates keys directly. A source-backed inverse edge directly under the root reads matching IDs and rows in the same query, including partial matches and multiple pages. Both changes ran together here. The [earlier profiling experiment](#allocation-and-lookup-costs-around-size-32) separates the two costs.

Both complete runs passed all 11 qualification checks with both defects detected as expected. All 1,310,720 timed notifications passed verification on 16 fresh stores. Cohesive drained the backlog faster in 60 of 80 matched streams. It led on aggregate throughput in nine of ten size and owner combinations. The exception was size 16 with distinct owners, where C# processed 6,234 changes/s against 5,720.

### Throughput and latency

Each cell gives **conventional C# / Cohesive**. Rates are notifications per second. Times are milliseconds. Transaction p95 measures service under a ready backlog. Paced latency includes waiting for the group to fill at 2,000 arrivals per second.

| Owners | Size | Backlog changes/s | Tx p95 | Paced p50 | Paced p95 | Paced p99 |
|---|---:|---:|---:|---:|---:|---:|
| Distinct | 4 | 1,348 / 1,579 | 6.12 / 5.52 | 5.99 / 100.50 | 3653.16 / 1801.82 | 4554.15 / 2367.04 |
| Distinct | 8 | 3,674 / 3,809 | 3.94 / 3.94 | 5.24 / 4.77 | 16.88 / 11.42 | 35.57 / 29.30 |
| Distinct | 16 | 6,234 / 5,720 | 4.02 / 5.37 | 7.62 / 7.67 | 12.46 / 110.08 | 64.89 / 254.86 |
| Distinct | 32 | 8,579 / 10,042 | 6.62 / 7.30 | 12.22 / 11.83 | 19.51 / 19.09 | 21.25 / 20.53 |
| Distinct | 64 | 12,793 / 13,851 | 7.40 / 7.25 | 22.75 / 22.26 | 37.16 / 36.67 | 39.32 / 38.69 |
| Repeated | 4 | 1,867 / 2,492 | 3.59 / 2.93 | 80.68 / 22.38 | 895.43 / 380.58 | 983.33 / 515.95 |
| Repeated | 8 | 3,261 / 3,684 | 4.64 / 4.53 | 5.05 / 4.61 | 14.42 / 7.32 | 55.54 / 10.94 |
| Repeated | 16 | 7,503 / 7,955 | 3.50 / 3.66 | 7.37 / 7.03 | 11.79 / 11.09 | 22.07 / 12.46 |
| Repeated | 32 | 15,023 / 15,965 | 3.44 / 3.83 | 11.62 / 11.66 | 18.93 / 18.96 | 20.34 / 20.43 |
| Repeated | 64 | 20,495 / 23,337 | 4.74 / 4.16 | 21.16 / 21.15 | 35.64 / 35.73 | 38.41 / 38.88 |

**Catch-up.** Both implementations reached their highest pooled throughput at 64. Cohesive won all eight distinct-owner streams and seven of eight repeated-owner streams at that size. Size 32, which previously favored conventional C#, now favored Cohesive on six of eight matched streams for each pattern. Its backlog transaction p95 was still higher than C# in both cases. Absolute rates varied between runs, so the original and current throughput tables should not be treated as a controlled before/after speedup.

**Live traffic.** Size 8 gave the lowest paced median and p95 for Cohesive under both patterns. For distinct owners, size 32 gave the lowest pooled p99 and its individual stream p99 values ranged from 19.2 to 21.1 ms. At size 16 one flat stream reached 264.8 ms while the seven others stayed below 20 ms. Size 4 sometimes fell behind arrivals for both arms. At size 64, waiting for a full batch pushed the paced median over 20 ms. Use a ready backlog for large batches. This experiment does not identify a flush deadline for sparse traffic.

### Managed allocation

Ready backlog, process-wide bytes per notification. Savings compare the two SDK versions, using the earlier [size matrix](#batch-sizes-against-conventional-c) as the baseline. All ten SDK cells allocated less than before. Cohesive still allocated more than C# in each cell.

| Owners | Size | C# now | SDK c5726db3 | SDK 109ba501 | SDK reduction |
|---|---:|---:|---:|---:|---:|
| Distinct | 4 | 33,932 | 40,339 | 37,581 | 6.8% |
| Distinct | 8 | 19,722 | 24,584 | 22,151 | 9.9% |
| Distinct | 16 | 12,523 | 16,600 | 14,377 | 13.4% |
| Distinct | 32 | 8,959 | 12,701 | 10,563 | 16.8% |
| Distinct | 64 | 8,989 | 12,610 | 10,482 | 16.9% |
| Repeated | 4 | 31,249 | 36,707 | 33,994 | 7.4% |
| Repeated | 8 | 16,974 | 21,182 | 18,818 | 11.2% |
| Repeated | 16 | 9,870 | 13,311 | 11,100 | 16.6% |
| Repeated | 32 | 6,270 | 9,316 | 7,215 | 22.6% |
| Repeated | 64 | 4,487 | 7,367 | 5,307 | 28.0% |

### Method and reproduction

[The new runner](fast_batches.py) repeats the [original 4–64 comparison](#batch-sizes-against-conventional-c) twice, with the same client binaries and a clean archive of [SDK 109ba501](https://github.com/cohesivesystems/cohesive/commit/109ba50181e350c9135420083d9e0d758213bf58). Only Cohesive.Relations.dll and Cohesive.Adapters.Postgres.dll change. The qualification host also uses those two binaries. The conventional reference still groups owners and uses its existing paged replacement loop. Neither arm has competing writers or an active rebuild here.

Each run uses flat and skewed data, two mirrored orders per shape and a fresh 100,000-load store per arm and order. Each writer processes 20 streams on its store, alternating with the other arm. Each stream delivers 4,096 committed Stop changes. A repeated-owner stream places two changes for the same load side by side. The ready backlog and the fixed 2,000/s arrival schedule use the same group sizes. Paced batches wait until full. The first notification in a group of 64 waits at least 31.5 ms for the other arrivals. This workload measures bounded sustained streams with no ingestion cost.

Combined rows pool eight streams per arm. Throughput divides 32,768 notifications by summed drain seconds. Transaction time includes group assembly through commit. Paced latency starts at scheduled arrival and includes fill and queueing. Both distributions use nearest ranks. Smaller numbers of transactions at larger sizes make tail estimates sensitive to stalls. Timing comparisons use the current paired C# runs. The earlier SDK allocation figures are from separate executions.

Before timing each client rejects the last owner of a 64-root transaction, verifies full rollback across the 50-root page boundary and retries successfully. The verifier checks all written IDs, transaction boundaries and documents outside the timer. PostgreSQL fsync and synchronous_commit are enabled and the Linux .NET clients use default thread-pool settings.

Use the first [batch-size build](#batch-sizes-against-conventional-c), the [optimized clients](#fresh-generation-inserts-and-scalar-snapshot-reads) and a checkout containing 109ba501. Run from materialized-view. The [first archive](fast-batches.json) and [repeat](fast-batches-repeat.json) preserve each report.json with whitespace removed in numeric arrays.

```sh
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/fast_batches.py /tmp/fast-first /tmp/batch-sizes /tmp/optimized-first "$sdk"
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/fast_batches.py /tmp/fast-repeat /tmp/batch-sizes /tmp/optimized-first "$sdk"
python3.13 twelve/batch_percentiles.py twelve/fast-batches.json twelve/fast-batches-repeat.json
```

## Allocation and lookup costs around size 32

### Does size 32 consistently favor conventional C#?

In the [original backlog matrix](#batch-sizes-against-conventional-c), C# drained faster in seven of eight matched size-32 streams for each owner pattern. A new [untraced comparison](batch-lookup.json) split the distinct-owner pairs evenly. C# won six of eight with repeated owners. The advantage varied at nearby sizes. There is no evidence here of a threshold specific to 32. The existing 50-root page limit splits 64 distinct owners into two pages.

Each triple below gives conventional C# / SDK c5726db3 / disposable direct-read trial. The [runner](batch_lookup.py) uses byte-identical original clients for the first two arms. It rotates their positions with a third arm that changes only the PostgreSQL adapter. A trial with multiple direct inverse keys fitting one page fetches the roots first. A complete hit skips the reverse ID query and its final empty page. Partial hits fall back to normal paging. This is a fixture experiment for existing, unique source roots. It does not establish equivalence for concurrent source deletes, missing owners or alternative collations.

| Stops per owner | Size | Notifications/s | Median transaction ms | SDK wins vs C# / 8 | Trial wins vs SDK / 8 |
|---:|---:|---|---|---:|---:|
| 1 | 16 | 7,173 / 6,043 / 7,161 | 2.06 / 2.33 / 2.00 | 1 | 6 |
| 1 | 24 | 5,726 / 7,576 / 8,147 | 2.99 / 2.80 / 2.46 | 5 | 5 |
| 1 | 32 | 10,553 / 10,619 / 10,901 | 2.65 / 2.75 / 2.51 | 4 | 6 |
| 1 | 40 | 11,480 / 12,782 / 13,602 | 3.21 / 2.92 / 2.73 | 5 | 6 |
| 1 | 48 | 10,329 / 15,368 / 16,473 | 2.76 / 2.80 / 2.72 | 2 | 6 |
| 1 | 64 | 11,142 / 9,760 / 11,449 | 5.24 / 5.98 / 4.91 | 2 | 6 |
| 2 | 16 | 7,756 / 7,691 / 8,005 | 1.88 / 1.87 / 1.67 | 3 | 6 |
| 2 | 24 | 10,576 / 10,974 / 12,168 | 2.07 / 1.89 / 1.72 | 5 | 7 |
| 2 | 32 | 13,460 / 12,553 / 13,913 | 2.37 / 2.52 / 2.09 | 2 | 7 |
| 2 | 40 | 17,796 / 16,793 / 17,780 | 2.09 / 2.19 / 2.09 | 2 | 6 |
| 2 | 48 | 14,168 / 20,052 / 19,701 | 2.38 / 2.28 / 2.20 | 3 | 6 |
| 2 | 64 | 20,146 / 20,505 / 21,368 | 2.90 / 2.92 / 2.76 | 2 | 5 |

Each stream starts with 3,840 ready changes on a 100,000-load store. Each cell pools two directions, two orders and flat and skewed data. Throughput divides 30,720 notifications by summed stream seconds. Wins compare paired stream durations. Long pauses can dominate throughput even when paired wins point the other way. For 64 distinct owners both SDK arms run the same two-page path, yet the trial won six of eight streams. That variation makes the separate-process trial alone inconclusive.

### Where the extra managed bytes go

At batch size 32, extracting and validating change keys accounts for **53% of the gap with distinct owners and 65% with repeated owners**. The excess stays near 2 KB per change across sizes 16, 32, 48 and 64, even when two changes share an owner. Input images are processed before owners are deduplicated. The trial removes only 168 and 143 bytes per change respectively in the untraced size-32 streams.

Managed bytes per notification at size 32, pooled over flat and skewed stores and two measured streams per shape. Each pair gives conventional C# / Cohesive. Delta columns subtract the unrounded phase means. The process-wide counter surrounds each phase, including all parallel provider tasks until they join.

| Phase | Distinct | Extra bytes | Repeated | Extra bytes |
|---|---:|---:|---:|---:|
| Change keys | 74 / 2,067 | 1,994 | 40 / 2,038 | 1,998 |
| Reverse lookup | 0 / 180 | 180 | 0 / 152 | 152 |
| Root and provider reads, input binding | 7,016 / 7,761 | 745 | 5,185 / 5,583 | 398 |
| Projection and packing | 1,672 / 2,489 | 817 | 846 / 1,339 | 493 |
| Control, state, writes and commit | 198 / 208 | 10 | 197 / 208 | 11 |
| **Total** | **8,960 / 12,705** | **3,745** | **6,269 / 9,321** | **3,052** |

The [profile](batch-profile.json) groups conventional deferred DTO construction with JSON packing. The SDK has a separate binding phase. Read and binding costs are combined above because the C# reference constructs lookups during reads. Its specialized loop adds Load IDs to a set directly. Cohesive also enforces the authored input contract.

[BatchKeys](https://github.com/cohesivesystems/cohesive/blob/c5726db3/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs#L629) unions arrays returned per pair. [LookupKeys](https://github.com/cohesivesystems/cohesive/blob/c5726db3/src/Cohesive.Relations/Authoring/RootedPage.cs#L104) creates a two-image sequence and deduplicates each result. [ChangeKey](https://github.com/cohesivesystems/cohesive/blob/c5726db3/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs#L63) resolves the input and prepares a reader for each live image. Separate flat-store EventPipe traces sampled observation arrays, closures, input enumeration, lookup dictionaries and typed projection. Neither trace lost events. Across all windows, sampled totals were within 0.5% of process counts. Sampling and inlining make individual stack estimates approximate. Use the phase counters above for attribution.

### Where elapsed time goes

For 32 distinct owners the SDK issued 16 top-level SQL calls per transaction versus 10 in C#. Two were reverse queries, including a final empty page. Those two used 0.018 ms of server execution but occupied 0.34 ms of client wall time together. For repeated owners the equivalent measurements were 0.014 and 0.29 ms. These intervals include command setup, transport and scheduling. The conventional query also joins several forward inputs. Removing reverse queries alone cannot eliminate the SQL count difference.

Whole-transaction process CPU in the metered run averaged 68.5 / 65.3 µs per notification with distinct owners and 61.6 / 58.5 µs with repeated owners (C# / Cohesive). The key phase itself added about 1.9 / 1.7 µs per notification for distinct / repeated owners. CPU totals include process background work and meter overhead. This pass does not support attributing the earlier timing difference solely to extra allocation or a slower server plan.

### Same-store check

The [crossover](batch-crossover.json) switches between normal paging and direct reads inside the same SDK process and database. Each block of four transactions uses paged, direct, direct, paged or its mirror. The assignments flip across streams so every owner position sees both paths. The switch is set before each timer. Both shapes use one writer and identical durable commits. All trigger, rollback, transaction and document checks remain active.

| Size and owners | Paged median ms | Direct median ms | Median saving per transaction within blocks | Faster direct blocks |
|---|---:|---:|---:|---:|
| 32 distinct | 3.07 | 2.71 | 0.314 ms | 387/480 |
| 32 repeated | 2.18 | 1.88 | 0.286 ms | 414/480 |
| 64 distinct, unchanged control | 5.35 | 5.34 | −0.010 ms | 118/240 |

The paired saving is the median of each block's mean paged time minus mean direct time. For each size-32 workload the direct transactions took less total time in 15 of 16 streams. On the repeated workload, two direct transactions on the skewed fixture took 216 and 272 ms. Including all observations, the repeated-owner mean rose from 2.77 to 2.89 ms. The distinct-owner mean fell from 3.43 to 3.13 ms. The crossover supports a typical latency saving but does not establish better tail latency.

### Next SDK experiments

1. Bind a validated key reader once per input and owner path, and accumulate both images directly into the batch key set. Preserve validation of every image, missing-key errors, distinct candidate routes and moves. This targets the largest allocation excess.
2. Evaluate a bounded direct multi-owner read that returns only existing roots, preserving the behavior of a missing inverse owner. Cover partial hits, page boundaries, replay and root deletion races before adopting it. Repeat the tail measurement. This targets round trips.

### Reproduction

Use the first [size run](#batch-sizes-against-conventional-c), its inputs and a checkout containing c5726db3. The three runners use separate stores, default Linux worker settings and disposable SDK copies. Run them sequentially. Each archive is the run's report.json, with timing arrays compacted in batch-lookup.json.

```sh
python3.13 twelve/batch_lookup.py /tmp/batch-lookup /tmp/batch-sizes "$sdk"
python3.13 twelve/batch_profile.py /tmp/batch-profile /tmp/retirement-first /tmp/optimized-first /tmp/sdk-batches "$sdk"
python3.13 twelve/batch_crossover.py /tmp/batch-crossover /tmp/retirement-first /tmp/optimized-first /tmp/sdk-batches "$sdk"
```

The [phase and stack runner](batch_profile.py) excludes the first two warmup streams and measures sizes 16, 32, 48 and 64, twice per owner pattern. Divide summed phase bytes by 15,360 delivered changes per arm and condition. The separate allocation traces cover only flat data. The [crossover runner](batch_crossover.py) excludes two warmup streams, then measures eight per condition on each shape.

## Batch sizes against conventional C#

[All percentile tables](batch-percentiles.md) · [First run](batch-sizes.json) · [Repeat](batch-sizes-repeat.json) · [Runner and conventional batch method](batch_sizes.py) · [Shared workload](BatchSizes.cs)

### Results

Both full runs passed, covering 1,310,720 timed notifications on 16 fresh stores. Each cell gives **conventional C# / Cohesive**. Throughput and transaction p95 are for a ready backlog. The last three columns include filling and queueing at 2,000 changes/s. Times are milliseconds.

| Owners | Size | Backlog changes/s | Tx p95 | Paced p50 | Paced p95 | Paced p99 |
|---|---:|---:|---:|---:|---:|---:|
| Distinct | 4 | 2,126 / 2,050 | 3.10 / 3.77 | 15.52 / 3.81 | 807.16 / 986.41 | 1031.46 / 1266.01 |
| Distinct | 8 | 3,837 / 3,632 | 3.70 / 3.88 | 4.95 / 5.09 | 490.38 / 50.47 | 516.68 / 224.43 |
| Distinct | 16 | 6,437 / 5,970 | 4.44 / 4.88 | 7.22 / 7.92 | 11.15 / 262.91 | 12.99 / 418.15 |
| Distinct | 32 | 9,572 / 8,561 | 5.89 / 6.15 | 13.27 / 13.00 | 23.99 / 20.96 | 70.46 / 45.45 |
| Distinct | 64 | 9,993 / 11,190 | 16.40 / 9.37 | 22.81 / 23.24 | 37.24 / 37.69 | 39.52 / 40.46 |
| Repeated | 4 | 2,064 / 1,939 | 3.30 / 3.95 | 4.74 / 4.54 | 343.19 / 328.15 | 425.10 / 614.83 |
| Repeated | 8 | 3,947 / 4,084 | 3.35 / 3.42 | 4.62 / 4.52 | 7.36 / 7.14 | 15.61 / 16.80 |
| Repeated | 16 | 6,277 / 6,424 | 4.54 / 4.59 | 7.71 / 7.32 | 53.62 / 11.68 | 75.99 / 20.32 |
| Repeated | 32 | 11,782 / 10,677 | 5.63 / 5.95 | 12.04 / 12.45 | 19.77 / 20.41 | 27.80 / 26.51 |
| Repeated | 64 | 20,658 / 20,717 | 5.19 / 4.71 | 21.17 / 21.06 | 35.68 / 35.49 | 38.46 / 38.03 |

**Backlog.** Size 64 gave the highest combined throughput in both implementations for both workloads. On distinct owners Cohesive led by 12% in aggregate but won only four of eight matched streams. With repeated owners the difference was under 1%. At 16 distinct owners C# was faster in all eight pairs. At 32 changes C# won seven of eight pairs for each workload. The earlier comparison with four sequential SDK calls measured a different baseline. Conventional C# also groups work here.

**Paced changes.** Size 8 worked well for repeated owners, with p95 around 7 ms. At size 4, some streams could not keep up with arrivals, pushing pooled p99 above one second on distinct owners. At size 64 the pooled p99 stayed near 40 ms, but filling a group raised the median above 20 ms. Consider 64 for queued catch-up. For live traffic test a bounded wait or drain only what is ready. This fixed-size experiment does not establish a general flush deadline.

**Variability.** In the first reverse flat schedule, distinct-owner Cohesive p99 at size 16 reached 437.94 ms. The slowest transaction took 46.3 ms. In that stream 51 transactions took over 10 ms each, exceeding the 8 ms group arrival interval. Work queued behind them. That stream's p99 fell to 13.53 ms on repeat. At size 8, C# also had a distinct-owner stream with p99 above 500 ms on repeat. The timer records queueing and service, but cannot identify a specific cause for stalls. See [each paced stream](batch-percentiles.md#paced-p99-by-individual-stream) before treating a pooled tail as typical.

**Allocation.** At 64, Cohesive allocated 12,610 vs 8,982 bytes per distinct-owner notification and 7,367 vs 4,486 for repeated owners on the backlog. Comparable throughput still leaves an allocation gap.

### Method

Each arm uses one writer, a 100,000-load store and the same 50-root page limit. The conventional fixture extends its existing C# reference with a batch method that gathers distinct before/after owner IDs, looks up the published generation once and calls its existing Replace in pages inside one transaction. Cohesive uses ApplyBatchAsync on [c5726db3](https://github.com/cohesivesystems/cohesive/commit/c5726db3af78911f5550ca654f93f6b8542a177d). Both pay for building each batch. The conventional path is specialized to these child updates and assumes a single writer without a concurrent rebuild. The SDK retains its usual validation, gate and revision checks.

The clients reuse their stores for 20 consecutive streams, with the clients taking turns. Each pair runs in forward and reverse order on fresh stores for flat and skewed key distributions. Reversing the schedule also reverses which arm runs first for each matched condition. Linux uses the default .NET thread pool. PostgreSQL fsync and synchronous_commit stay on.

Each stream delivers 4,096 Stop updates. Distinct streams change one Stop per load. Repeated streams change two Stops per load, adjacent in the stream. Each update moves its facility key halfway around a 500-key domain. The two delivery profiles perform the same reversible operation in opposite directions. Source mutations commit before delivery and stay fixed through the timed interval. The whole matrix ran twice after an unusually slow paced interval in the first run. Both runs are included. These are bounded streams on reused stores, excluding source ingestion, setup and verification.

- **Backlog** makes all notifications available together. Throughput divides total changes by summed drain seconds. End-to-end latency includes time queued behind earlier groups.
- **Paced** schedules 2,000 changes/s independently of the writer. Batches wait for the last scheduled arrival, with no early flush. The first change in a group of 64 therefore waits at least 31.5 ms. If the writer falls behind, that delay carries into later groups. Achieved rate is capped by arrivals.
- **Transaction latency** runs from assembling a full group to successful commit. **End-to-end latency** runs from each scheduled arrival through that commit, including timer delay and queueing. The [report generator](batch_percentiles.py) pools individual observations using nearest ranks. Each combined cell covers 32,768 notifications, with 512 transactions at size 64. A few stalls can shift p99 substantially. Managed bytes include activity across the client process.

The 64-change distinct condition crosses the page limit (50 + 14). The repeated condition has only 32 owners and fits in one page. Before timing, a trigger rejects the last owner in a 64-root batch. Each client verifies zero committed writes and checks all 64 original documents before retry. After every stream, transaction IDs, exact written roots and complete documents are checked independently.

### Reproduction

Run from materialized-view with the [retirement build](#postgresql-generation-retirement), [optimized clients](#fresh-generation-inserts-and-scalar-snapshot-reads) and [SDK batch run](#sdk-batch-application). Only the measuring executable changes from each pinned client. Each archive contains the corresponding report.json with whitespace removed within timing arrays. The tables can also be regenerated from the checked-in archive without Docker.

```sh
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/batch_sizes.py /tmp/batch-sizes /tmp/retirement-first /tmp/optimized-first /tmp/sdk-batches
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/batch_sizes.py /tmp/batch-sizes-repeat /tmp/retirement-first /tmp/optimized-first /tmp/sdk-batches
python3.13 twelve/batch_percentiles.py twelve/batch-sizes.json twelve/batch-sizes-repeat.json
```

## SDK batch application

[SDK c5726db3](https://github.com/cohesivesystems/cohesive/blob/c5726db3/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs#L506) adds ApplyBatchAsync and ApplyBatchInTransactionAsync. A batch contains changes for one input type. Each pair passes through key extraction and validation. The SDK acquires the view gate once, derives a separate union of keys for a rebuilding revision if needed, and refreshes the affected roots using the existing page limits. The caller retains every notification until commit. Separate batches never share an in-flight set.

The [benchmark](sdk_batches.py) reuses the [competing-writer fixture](#competing-writers-and-repeated-owners). Both arms use the new adapter on Linux with default thread-pool settings and the same durable transaction boundaries. Each transaction invokes ApplyInTransactionAsync four times or ApplyBatchInTransactionAsync once with all four pairs. The timing includes constructing the batch. The application performs no deduplication. Each stream starts with all 256 notifications ready and ends after 64 commits. No batch-fill delay is modeled.

Distinct groups have four owners. Repeated groups have two owners with two Stop changes each. Each row covers eight matched streams across both directions, flat and skewed data, and reversed scheduling orders. Throughput divides 2,048 notifications by total stream seconds. Transaction p95 uses the nearest rank across 512 group durations including gate contention. Wins compare elapsed time to drain a matched stream. See the [raw group timings](sdk-batches.json).

| Owners | Writers | Sequential/s | Batch/s | Throughput ratio | Sequential transaction p95 ms | Batch transaction p95 ms | Batch wins |
|---|---:|---:|---:|---:|---:|---:|---:|
| Distinct | 1 | 1,001 | 2,195 | 2.19× | 6.59 | 3.17 | 8/8 |
| Distinct | 2 | 1,090 | 2,607 | 2.39× | 10.96 | 5.08 | 8/8 |
| Distinct | 4 | 1,096 | 2,673 | 2.44× | 21.83 | 8.58 | 8/8 |
| Repeated | 1 | 1,013 | 2,571 | 2.54× | 6.25 | 2.83 | 8/8 |
| Repeated | 2 | 986 | 2,886 | 2.93× | 13.69 | 4.35 | 8/8 |
| Repeated | 4 | 969 | 2,485 | 2.56× | 27.59 | 9.71 | 8/8 |

The median paired speedup was 2.44× across 48 comparisons. Batches were faster even with four distinct owners and the same 256 document writes per stream. Gate statements dropped from 256 to 64, and roots could share provider reads and persistence within a page. On repeated owners, writes also fell from 256 to 128. The experiment measures these changes together. Four writers still incurred more gate contention than one or two.

All 24,576 timed notifications passed write-group and document checks. Each store also exercised rollback on a failed batch write, retry, a late source commit and an owner move. The [SDK conformance tests](https://github.com/cohesivesystems/cohesive/blob/c5726db3/src/Cohesive.Tests/Storage/Conformance/PostgresRootedViewTests.cs) separately cover multi-page rollback and distinct candidate replay keys during a rebuild. The benchmark ran without a concurrent rebuild.

Use the batch API when same-input notifications are already queued and only the final state matters. Separate event effects require individual calls. The measured ratios apply to a backlog of four-change groups. For sparse arrivals see the [wait experiment](#durable-batches-of-single-root-changes).

### Reproduction

Use the same build and startup directories as the competing-writer test and a checkout containing c5726db3. Only the PostgreSQL adapter and measuring executable change from that test.

```sh
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/sdk_batches.py /tmp/sdk-batches /tmp/retirement-first /tmp/owner-start "$sdk"
```

## Competing writers and repeated owners

The [runner](writer_moves.py) uses the same SDK binaries and 100,000-load stores as the [durable batch test](#durable-batches-of-single-root-changes). Four fresh Linux processes cover flat and skewed fixtures in mirrored order. Each process opens four independent PostgreSQL connections to one view. One, two or four participate at a time. All 256 notifications are ready at the start. Writers receive every nth group of four, start at a shared barrier and commit independently. Each stream has 64 transactions. The source changes are committed before the barrier and no rebuild runs. PostgreSQL fsync and synchronous_commit stay on.

The [fixture](WriterMoves.cs) compares three workloads, moving facilities out and back in separate streams.

- **Distinct** changes one Stop per load across 256 loads.
- **Repeated** changes both Stops on each of 64 loads in two successive source commits. A group contains A's first Stop, B's first, A's second and B's second. The next group covers the same owners in the second wave. With multiple writers those groups run on different connections. Every notification requests a refresh.
- **Coalesced** delivers the same repeated stream. Within each transaction a set of Load IDs keeps the first request per owner. Each refresh reads both current Stops. The set is discarded at the transaction boundary. Each owner still refreshes in both waves.

The verifier checks the exact multiset of roots written per transaction using trigger records and PostgreSQL transaction IDs. It also checks every affected final document against the independent source model and counts gate calls. A trigger rejects the second owner in a coalesced group. Before retrying the whole group, the harness verifies zero committed writes and both original documents.

### Throughput and contention

All 18,432 timed notifications passed verification. Coalescing reduced writes from 256 to 128 per repeated stream. It drained faster in 23 of 24 matched comparisons, with a median 2.02× speedup. One four-writer run took 358 ms coalesced versus 220 ms uncoalesced. One writer gave the highest aggregate coalesced throughput, within 1% of two writers. Extra writers did not provide consistent scaling even on disjoint roots.

| Workload | Writers | Notifications/s | Backlog p95 ms | Transaction p95 ms | Gate ms/transaction |
|---|---:|---:|---:|---:|---:|
| Distinct | 1 | 846 | 339.75 | 8.02 | 0.004 |
| Distinct | 2 | 844 | 325.03 | 17.31 | 4.55 |
| Distinct | 4 | 894 | 281.52 | 34.74 | 12.77 |
| Repeated | 1 | 747 | 437.62 | 7.96 | 0.005 |
| Repeated | 2 | 880 | 321.88 | 14.28 | 4.38 |
| Repeated | 4 | 839 | 317.01 | 43.65 | 13.72 |
| Coalesced | 1 | 1,788 | 149.10 | 3.66 | 0.002 |
| Coalesced | 2 | 1,771 | 147.60 | 7.07 | 2.13 |
| Coalesced | 4 | 1,417 | 244.08 | 21.59 | 8.07 |

Each row pools eight [streams](writer-moves.json). Throughput divides 2,048 notifications by summed stream seconds, using the last completion on any connection. Backlog p95 measures from the shared release barrier to completion. Transaction p95 starts just before opening the transaction and includes gate contention. Both use nearest ranks over 512 four-notification groups. Gate time divides summed pg_stat_statements execution time for the advisory lock statement by 512. It includes repeated acquisitions inside the same transaction and overlaps across connections. It approximates contention and cannot be added to client times.

**Recommendation.** Start with one writer per view and investigate SDK-side deduplication within an already assembled batch. The high repetition rate was deliberate. The speedup applies to this backlog with two independent owners per four changes. No SDK behavior changed.

### When dropping a refresh is unsafe

Two controls deliberately leave a stale document and then check the repaired state on every store.

1. A second connection commits a new Stop value after a refresh has read that Stop but before its transaction commits. The first commit publishes the old value. The later notification must run again. An in-flight owner set that discards new work can lose a change.
2. A Stop moves A → B → C. Delivering only B → C leaves A's old visit in place. Delivering A → B as well repairs A. A general implementation would have to preserve the union of old and new owners, including intermediate owners.

**Scope.** This experiment checks final documents for valid, stable-owner Stop updates on a fixed direct inverse route. Coalescing changes write counts and trigger effects. It cannot stand in for processing every event when validation, audit, external effects or acknowledgement semantics require each event. The fixture has no durable input checkpoint. A real consumer must retain every delivery until commit, advance only a contiguous completed offset and retry the whole group on rollback.

The SDK [derives pending keys for the building revision](https://github.com/cohesivesystems/cohesive/blob/26dfd3a9428aa6527d4d5190eafac8324985948e/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs#L563). The new revision may use a different owner field. Skipping an Apply call solely because its live owner repeats could omit a replay key. An application-side check for a pending build before the transaction would race with registration. Any SDK optimization must preserve change validation and replay logging per input under the write gate before combining equivalent refreshes.

### Reproduction

Use the same fixture and runtime directories as the durable batch experiment. The build replaces only the measuring executable.

```sh
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/writer_moves.py /tmp/writer-moves /tmp/retirement-first /tmp/owner-start
```

## Durable batches of single-root changes

The [runner](batch_moves.py) uses the [direct-owner SDK](#direct-owner-startup-and-slow-commits) and its existing ApplyInTransactionAsync API. Each [transaction](BatchMoves.cs) applies changes serially in delivery order at read committed isolation. Each change still takes the normal view gate and reads its providers. All changes in a transaction complete together after CommitAsync returns. PostgreSQL fsync and synchronous_commit were both on.

Four fresh Linux processes each published 100,000 loads, using flat and skewed data with mirrored policy orders and default thread-pool settings. Each policy received the same 256 distinct Stop owners, moved out and back in separate streams. Each stream started with its source changes already committed. This models notification delivery after a source commit. It excludes ingestion cost, repeated updates to one root within a stream, competing writers and process startup.

- **Backlog** delivers all 256 notifications at once.
- **Bursts** deliver eight every 32 ms.
- **Steady** delivers one every 4 ms. This has the same average rate as bursts.
- **Ready** takes up to the cap immediately. **Wait** targets four changes or 5 ms from the oldest arrival, whichever comes first. Actual wake-up delays count against completion time. Neither policy holds a transaction open while waiting to fill.

Arrival times follow a fixed schedule even when the writer falls behind. Per-change latency equals the group's finish time minus the scheduled arrival. Queue time ends at group start and includes timer delay. The [raw records](batch-moves.json) give groups as exclusive end offsets and start and finish milliseconds from stream start. Percentiles use nearest ranks over 2,048 changes per row, pooled across eight streams. Backlog throughput divides 2,048 by summed stream seconds. A single slow transaction can delay many changes together.

Each store rejected the eighth write with a trigger, rolled back, verified zero committed writes and the eight original documents, then retried the same eight changes successfully. After each measured stream the verifier checked transaction IDs against the intended groups, the exact written roots and their complete documents. Verification ran outside timing.

### Completion latency by delivery pattern

All 24,576 timed changes passed. Times are milliseconds per change, including queueing.

| Delivery | Policy | Transactions | Queue median | Completion median | p95 | p99 |
|---|---|---:|---:|---:|---:|---:|
| Backlog | Single | 2,048 | 125.76 | 126.87 | 256.07 | 274.80 |
| Backlog | Ready 4 | 512 | 108.92 | 112.50 | 222.88 | 241.68 |
| Backlog | Ready 8 | 256 | 100.77 | 106.74 | 202.76 | 222.91 |
| Backlog | Wait 4 | 512 | 113.09 | 117.13 | 255.04 | 312.22 |
| Bursts | Single | 2,048 | 4.43 | 5.41 | 10.10 | 38.62 |
| Bursts | Ready 4 | 512 | 2.32 | 6.19 | 8.75 | 10.40 |
| Bursts | Ready 8 | 256 | 0.63 | 7.17 | 10.06 | 12.54 |
| Bursts | Wait 4 | 512 | 2.23 | 6.18 | 8.93 | 10.84 |
| Steady | Single | 2,048 | 0.65 | 1.78 | 2.67 | 5.13 |
| Steady | Ready 4 | 2,043 | 0.66 | 1.82 | 2.90 | 5.44 |
| Steady | Ready 8 | 2,048 | 0.66 | 1.76 | 2.49 | 3.01 |
| Steady | Wait 4 | 1,024 | 3.97 | 6.64 | 8.94 | 9.84 |

**Backlog.** Throughput rose from 981 changes/s individually to 1,136 with four (+16%) and 1,264 with eight (+29%). Both ready policies drained faster and reduced p95 against individual commits in all eight matched streams. Fewer commits amortize transaction work. This run did not isolate WAL from other commit overhead.

**Bursts.** Four ready changes reduced p95 in seven of eight streams, but increased the pooled median by 0.78 ms. The earliest changes waited for their batch mates to finish. Two slow individual streams heavily influenced p99. Ready 4 and Wait 4 formed identical groups on both bursts and backlog, so the differences between those rows illustrate run variability. No fill delay was needed.

**Steady.** Ready 8 always committed individually. Ready 4 formed only five pairs. The 5 ms wait usually collected two changes and cut the transaction count in half, but increased p95 in every stream. The variation between single and Ready 8 reflects noise at this delivery rate.

**Recommendation.** Drain up to four already queued changes for mixed traffic when the caller can retry the entire group. Consider eight for backlog catch-up. Dispatch a lone change immediately. Larger groups hold the write gate longer and make failures affect more changes. Measure competing writers and repeated owners before choosing an SDK default.

### Reproduction

From materialized-view, reuse the [retirement build](#postgresql-generation-retirement) for the fixture and the [startup run](#direct-owner-startup-and-slow-commits) for the checked runtime. Only LoadSearch.dll changes. The SDK and PostgreSQL settings are unchanged.

```sh
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/batch_moves.py /tmp/batch-moves /tmp/retirement-first /tmp/owner-start
```

## Direct owner, startup and slow commits

[SDK 26dfd3a9](https://github.com/cohesivesystems/cohesive/commit/26dfd3a9428aa6527d4d5190eafac8324985948e) fetches the root directly when one inverse owner key identifies the only possible source root. The [earlier paired trial](#single-root-latency-and-first-use) estimates the savings against the parent. Here we test the published code and ask whether to prepare the first update ahead of time.

### First change after publication

The [startup experiment](owner-start.json) passed all 11 checks. Both seeded defects failed at their expected checks. Every measured move executed 14 SQL statements, including zero reverse queries, down from 16 statements in the parent experiment. All 12 publications and 3,072 moves passed document and write verification. Each fresh process built 100,000 loads and made 128 pairs of single-root Stop updates using default Linux thread-pool settings. The live gate and durable commit were unchanged.

Medians in milliseconds, four fresh processes per strategy (flat and skewed, two orders each). The combined column sums costs within a process before taking the median. Warm excludes the first 32 moves per process, leaving 896 observations per strategy.

| Strategy | Preparation | First change | JIT during first | Combined | Warm median | Warm over 10 ms |
|---|---:|---:|---:|---:|---:|---:|
| No preparation | 0 | 12.62 | 7.34 | 12.62 | 2.00 | 14 |
| Prepare four methods | 5.27 | 13.30 | 4.86 | 18.57 | 1.90 | 11 |
| Rehearse and roll back | 12.91 | 2.40 | 0.80 | 15.25 | 1.89 | 10 |

[Method preparation](Startup.cs) covers ApplyAsync, ApplyInTransactionAsync, Refresh, ReadOwners and their async state machines. It reduced process-wide JIT time during the first change but lost three of four latency pairs. JIT activity can overlap I/O. The preparation arm always occupied the middle build position. These few starts give directional evidence only.

[Rehearsal](owner_start.py) submitted the existing Stop as both images in a caller transaction, checked one affected owner, rolled back and verified zero committed writes. All four first changes finished in 2.28–3.77 ms, but rehearsal itself took 10.18–60.26 ms. This moves work before the first request and adds real provider calls and database work. Rollback cannot undo external callbacks or avoid all WAL. Keep both techniques experimental. The default SDK does neither.

### What happens during a slow update

The [separate diagnostic](owner-waits.json) repeats the unprepared path twice per shape. The [observer](MoveObserver.cs) samples the live writer's PostgreSQL wait event from another database, sleeping 1 ms between queries. It assigns samples only when the entire round trip lies within a single client phase. Other samples are marked ambiguous. The source phase covers all related providers together. A ClientRead there means PostgreSQL was waiting for its client. It cannot distinguish MongoDB latency from local processing or scheduling.

The server COMMIT time comes from pg_stat_statements per operation. A separate thread sleeps for 1 ms and records the longest sleep interval overlapping the operation, clipped to the timer. It can indicate broad pauses but cannot detect a delayed continuation on an individual worker. Sampling adds load, may miss short waits and can observe several events in one update. Other containers were active on this host. Compare phases within this run only.

Of 896 warm moves, the slowest nine all had WalSync samples during commit. Among the slowest 45, 31 had this signal, compared with 38 of the other 851. Median client commit time was 5.90 vs 0.17 ms in those groups, while related reads were 0.68 vs 0.62 ms. The longest observed heartbeat overlap was 1.54 ms. Longer commits inherently give the sampler more chances to catch a wait.

Only one warm update exceeded 10 ms. It took 40.72 ms, including 39.32 ms in commit, with 28 WalSync samples, a 1.46 ms maximum heartbeat overlap, zero measured JIT and zero GC pause. The statement counter recorded just 0.00025 ms for COMMIT, so it cannot account for the flush interval. Use the client interval and sampled wait together. WAL synchronization explains this spike well. The frequency varied across runs and this cannot explain every earlier spike.

Keep durable commits. If tail latency warrants further work, test small batches of changes in one caller-owned transaction against the same stream, including queueing time, rollback behavior and individual completion latency. Batching can only amortize a flush when multiple changes are ready together.

### Reproduction

Use the [single-root prerequisites](#single-root-latency-and-first-use) with a checkout containing 26dfd3a9. The first diagnostic build of the wait probe lost MSBuild workers. A later attempt failed reading the statistics result before any verified move. The archived run uses the corrected reader loop and fresh build workers.

```sh
python3.13 twelve/owner_start.py /tmp/owner-start /tmp/retirement-first /tmp/optimized-first "$sdk"
MSBUILDDISABLENODEREUSE=1 python3.13 twelve/owner_waits.py /tmp/owner-waits /tmp/retirement-first /tmp/optimized-first "$sdk"
```

## Single-root latency and first use

### Rechecking the original spikes

The [first](optimized-pages.json) and [reverse](optimized-pages-reverse.json) schedules each ran 12 seven-change cycles per distribution after five publications. Each cycle changes one stop's facility and later changes it back. The load ID stays the same. The source mutation happens before timing. The timer covers `ApplyAsync` through commit, excluding verification and statistics collection.

| Shape | Implementation | First move in each process, ms | All 48 mean, ms | Next 46 mean / median / p95, ms |
|---|---|---:|---:|---:|
| Flat | Conventional C# | 13.19, 25.20 | 4.23 | 3.58 / 3.20 / 5.47 |
| Flat | SDK b4aba26c | 19.75, 46.15 | 4.94 | 3.72 / 3.26 / 5.98 |
| Flat | SDK da740d57 | 22.34, 63.80 | 5.34 | 3.70 / 3.33 / 5.12 |
| Skew | Conventional C# | 5.73, 9.70 | 2.91 | 2.71 / 2.31 / 4.56 |
| Skew | SDK b4aba26c | 11.62, 28.99 | 3.45 | 2.72 / 2.38 / 4.32 |
| Skew | SDK da740d57 | 24.96, 34.10 | 4.15 | 3.05 / 2.39 / 6.02 |

The first moves explain **90% of the flat elapsed gap and 73% of the skewed gap** between da740d57 and C#. These fractions divide the difference in first-move totals by the difference in all-move totals. Two later SDK moves also exceeded 10 ms (14.66 flat and 13.75 skewed). Each row contains only two first uses, so their magnitude is poorly estimated.

In the [longer mixed flat replay](optimized-costs.json), first moves took 14.53 and 15.32 ms for Cohesive, with 8.21 and 8.77 ms of process-wide JIT activity. Conventional first moves took 7.61 and 11.00 ms with 2.58 and 2.23 ms of compilation. None recorded a GC pause. The other 206 moves per arm averaged 2.253 vs 2.236 ms (SDK vs C#), with no observations above 5 ms. JIT is a plausible contributor. It can overlap other work, and the original 63.80 ms sample had no JIT or GC counters.

### Isolated stop changes

The [runner](single_moves.py) uses the same application and SDK da740d57 on Linux, default thread-pool settings, 100K loads, four SDK readers and 50-root pages. Each worker publishes once into fresh stores and runs 128 out-and-back pairs. It cycles through loads at the smallest origin. It skips the intervening facility renames to keep each operation at one affected root. This also changes cache reuse and inter-arrival times. Each sample still has a separate commit and full verification of the written root and document. The harness resets PostgreSQL statistics and truncates the write monitor between samples, outside the timer. These are serial service times without writer contention.

The [comparison](single-moves.json) rotates conventional C#, the SDK and a disposable trial through execution positions, then mirrors the order on fresh stores for each shape. The [phase run](single-move-phases.json) repeats both orders with separate instrumented C# and SDK clients. Each arm has four first uses. For warm results, omit the first 16 pairs per process and keep all subsequent samples, including spikes. That leaves 448 moves per shape per arm. Percentiles use inclusive interpolation.

| Warm sample | Mean ms | Median ms | p95 ms | p99 ms | Mean client CPU ms | Over 10 ms |
|---|---:|---:|---:|---:|---:|---:|
| Flat C# | 2.223 | 1.894 | 3.755 | 5.372 | 1.806 | 1/448 |
| Flat SDK | 2.373 | 1.992 | 3.762 | 5.184 | 1.813 | 3/448 |
| Flat trial | 2.212 | 1.757 | 3.290 | 6.266 | 1.598 | 2/448 |
| Skew C# | 2.532 | 2.000 | 5.157 | 10.534 | 1.862 | 7/448 |
| Skew SDK | 2.470 | 2.023 | 4.371 | 9.352 | 1.865 | 2/448 |
| Skew trial | 2.286 | 1.819 | 3.488 | 14.747 | 1.636 | 7/448 |

Across four first moves per implementation, C# averaged 6.04 ms elapsed and 2.93 ms of JIT activity. The SDK averaged 12.95 and 8.11 ms. The trial averaged 11.95 and 7.94 ms. The second moves averaged 2.38, 2.80 and 2.19 ms elapsed respectively. First use is expensive even after a 100K backfill has exercised the page readers. This experiment cannot separate the effects of executing new generic methods, database plan preparation and other first-use work.

### Two reverse queries for an already known load

On this direct inverse edge, the stop change supplies the load ID. The [current refresh loop](https://github.com/cohesivesystems/cohesive/blob/da740d575fa16681632933c41e4a13a15d5c9fe5/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs) queries the load table for that ID, fetches the row by ID and eventually issues another lookup for the same ID strictly greater than itself. The last lookup always returns an empty page. The SDK executes 16 top-level PostgreSQL statements per move versus 10 in C#. Statements can share a driver call.

The disposable adapter marks only source-backed inverse edges directly below the root. For one distinct key it loads the root once, returns zero if absent and otherwise runs the normal validated page replacement. It keeps the transaction, write gate, revision check and upsert. A change with two different owners, a stored traversal or a longer path still uses the original logic. The verifier saw 14 statements per trial move and zero reverse queries. The trial passed eleven qualification checks and both negative controls.

The trial beat the SDK on **753/896 warm moves**. Its median paired saving was 0.211 ms. Median latency fell in all four stores. Mean client CPU fell from 1.839 to 1.617 ms and allocation from 132,397 to 128,807 bytes. PostgreSQL execution fell by only 0.008 ms, so the saving is consistent with avoiding client and round-trip work. The trial also changes asynchronous control flow, so the time saved cannot be attributed entirely to transport.

The mean saving was 0.172 ms. A paired block interval for trial minus SDK spans −0.341 to +0.044 ms. For each of 10,000 draws use Python's `Random(166)` seeded once, select 28 blocks with replacement per store via `choices` in archive order, and average the four stores. Blocks are consecutive groups of four out-and-back pairs, matched by sample index. Use sorted indices 250 and 9749. This describes within-run variability on one machine.

**The trial did not solve the spikes.** The warm SDK had five moves above 10 ms. The trial had nine including a 65.16 ms move with 6.1 ms of client CPU, 0.53 ms of PostgreSQL execution and no recorded JIT or GC pause. Its p99 was worse in both distributions. Seven of the nine spikes were in the last skewed store, where C# also had seven. Five warm SDK spikes showed 0.32–0.59 ms of server execution, no GC pauses and at most 0.53 ms of JIT. The unexplained time can include scheduling, network and database waits. The counters do not directly measure each of those.

### Where time accumulates

The instrumented run averaged 3.58 ms warm for C# and 3.75 ms for Cohesive, higher than the uninstrumented 2.38 and 2.42 ms. Use these [phase clocks](LinuxPhases.cs) to locate delays within this run. Each interval includes waits and scheduling delays. Concurrent related reads share one interval. Conventional C# joins lookup rows into the root read and materializes some collections during acquisition. The probe materializes the remaining deferred documents before serialization. SDK state includes the batched write gate and generation check. No other writer contends for this view.

| Mean elapsed ms per move | C# warm | SDK warm | SDK first use | SDK warm over 10 ms |
|---|---:|---:|---:|---:|
| Transaction setup and change routing | 0.014 | 0.040 | 10.367 | 0.051 |
| Published state and gate where applicable | 0.288 | 0.411 | 2.261 | 1.307 |
| Reverse lookup including end check | — | 0.567 | 3.734 | 3.714 |
| Root read | 0.726 | 0.263 | 0.646 | 1.961 |
| Related providers | 1.283 | 1.222 | 2.849 | 4.708 |
| Separate binding | — | 0.129 | 0.143 | 0.191 |
| Projection and packing | 0.027 | 0.063 | 0.074 | 0.077 |
| Document writes | 0.690 | 0.485 | 1.273 | 2.026 |
| Commit and disposal | 0.555 | 0.579 | 0.794 | 4.580 |

The first-use control interval starts before entering the generic apply method. It includes runtime work, transaction startup, change key extraction and route selection through construction of the state batch. The four first SDK moves (one per store) averaged 22.13 ms with 12.49 ms of process-wide compilation. Do not infer that the key extraction algorithm itself costs 10 ms. Warm control averages 40 µs.

Among 896 warm moves each, 29 SDK and 32 C# moves exceeded 10 ms. In those 29 SDK moves, the largest interval was commit in 11, related providers in eight, reverse lookup in five, root read in three and write in two. None exceeded 1 ms of JIT activity or GC pause. The 50.22 ms maximum included 11.81 ms in related reads and 11.05 ms in commit. Spikes clustered by run, with 28/29 SDK and 27/32 C# cases in the first order across the two shapes. The uninstrumented run had more spikes in the opposite order. This does not establish a consistent ordering effect or a specific storage, driver or scheduler fault.

**Recommendation.** Treat first change after startup as a separate latency metric. The single-owner shortcut is worth a focused SDK change for typical latency and CPU, with regression tests for absent roots, two different owners, replay and stable revision identity. Keep it separate from tail work. For the remaining spikes, correlate client intervals with PostgreSQL commit and WAL waits, provider spans and host scheduling on the same clock. Keep durability and the write gate intact.

### Reproduction

Run from `materialized-view` with the [retirement build](#postgresql-generation-retirement), [optimized first schedule](#fresh-generation-inserts-and-scalar-snapshot-reads) and a checkout containing da740d57. The adapter experiment and phase probes operate on disposable SDK copies. No SDK revision or reference application changed in this investigation.

```sh
python3.13 twelve/single_moves.py /tmp/moves /tmp/retirement-first /tmp/optimized-first "$sdk"
python3.13 twelve/single_moves.py /tmp/move-phases /tmp/retirement-first /tmp/optimized-first "$sdk" --phases
```

The two runs verified 20 initial publications and 5,120 moves. Archive labels `conventional`, `compiled` and `trial` identify C#, da740d57 and the direct-owner experiment. Within each run, index 0 is first use, odd indices are returns, and indices 32–255 are the warm window. The SQL counters retain total calls and rows, reverse lookup calls, execution time and document write time. The first-use reanalysis above takes indices 0 and 3 within each original seven-change cycle, separating the first move of cycle one in each process.
## Fresh generation inserts and scalar snapshot reads

[SDK da740d57](https://github.com/cohesivesystems/cohesive/commit/da740d575fa16681632933c41e4a13a15d5c9fe5) implements the three changes from the [persistence and CPU investigation](#document-persistence-and-synchronous-update-cpu).

* [PostgreSQL](https://github.com/cohesivesystems/cohesive/blob/da740d575fa16681632933c41e4a13a15d5c9fe5/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs) inserts documents directly only when registering a new source-only generation returns the UUID proposed by that worker. Resumes, replay and incremental updates keep upserts. A [recovery test](https://github.com/cohesivesystems/cohesive/blob/da740d575fa16681632933c41e4a13a15d5c9fe5/src/Cohesive.Tests/Storage/Conformance/PostgresSourceLookupTests.cs) places a row beyond the saved cursor and verifies that resuming replaces it.
* The [compiled reader](https://github.com/cohesivesystems/cohesive/blob/da740d575fa16681632933c41e4a13a15d5c9fe5/src/Cohesive.Relations/Authoring/CompiledPageReader.cs) selects the shared scalar validator once per eligible slot. Missing, null, constrained and non-scalar values still pass through the full contract.
* [Snapshot keys](https://github.com/cohesivesystems/cohesive/blob/da740d575fa16681632933c41e4a13a15d5c9fe5/src/Cohesive.Relations/Execution/SnapshotKey.cs) resolve direct identity and relationship field positions outside the row loops. Each read checks layout identity. Nested paths and other layouts retain ordinary lookup. The reader keeps immutable snapshots, owner validation and duplicate checks.

### Full comparison

The [first](optimized-pages.json) and [reverse](optimized-pages-reverse.json) schedules rotate conventional C#, b4aba26c and da740d57 on separate stores. Archive labels are `conventional`, `cohesive` and `compiled` respectively. Only the core, Relations and PostgreSQL assemblies change between SDK hosts. The application, dependencies, 50-root page size, four concurrent SDK readers, Linux images and default .NET thread-pool settings are fixed. SDK timing requires direct projection. Qualification permits fallback.

Each cell gives mean elapsed milliseconds / managed MiB. Each arm per distribution has two initial builds, eight committed replacements and 24 seven-change cycles. Moves and busy updates are included in cycle totals. Each cycle moves a stop out and back and renames five facilities.

| Distribution | Operation | Conventional C# | Prior SDK | New SDK |
|---|---|---:|---:|---:|
| Flat | Initial | 8,135 / 763.1 | 9,135 / 876.9 | 7,157 / 881.1 |
| Flat | Replacement | 7,368 / 742.4 | 7,248 / 862.3 | 6,570 / 862.8 |
| Flat | Cycle | 158.84 / 7.48 | 150.88 / 8.92 | 147.16 / 8.92 |
| Flat | Move | 4.23 / 0.116 | 4.94 / 0.127 | 5.34 / 0.127 |
| Flat | Busy, 200 roots | 30.68 / 1.43 | 29.24 / 1.71 | 31.10 / 1.71 |
| Skew | Initial | 7,828 / 756.2 | 7,661 / 872.6 | 7,587 / 873.9 |
| Skew | Replacement | 6,738 / 735.0 | 6,740 / 858.0 | 5,902 / 858.4 |
| Skew | Cycle | 367.36 / 35.25 | 336.92 / 42.11 | 342.83 / 42.15 |
| Skew | Move | 2.91 / 0.117 | 3.45 / 0.127 | 4.15 / 0.127 |
| Skew | Busy, 4,451 roots | 310.21 / 31.54 | 277.89 / 37.70 | 281.88 / 37.73 |

**Replacements improved in both orders.** The new SDK took 10.8% less time than conventional C# on flat data and 12.4% less on skewed data. Against the prior SDK the savings were 9.3% and 12.4%. PostgreSQL spent less time writing documents in all 16 matched replacements, falling from 1,655 to 1,107 ms flat and 1,599 to 1,050 ms skewed. This agrees with the separate [insert trial](#first-build-trial-with-conflict-handling-restricted-to-revisits). Mean replacement allocation rose about 0.5 MiB against the prior SDK, remaining 16–17% above conventional C#.

| Workload | Mean client CPU ms, C# / prior / new | New faster by elapsed time vs C# | vs prior |
|---|---:|---:|---:|
| Flat replacement | 3,869 / 3,631 / 3,567 | 6/8 | 7/8 |
| Skew replacement | 3,595 / 3,429 / 3,240 | 7/8 | 8/8 |
| Flat cycle | 63.74 / 74.39 / 74.29 | 16/24 | 11/24 |
| Skew cycle | 177.51 / 188.94 / 193.62 | 17/24 | 12/24 |

**Incremental results are mixed.** The new SDK averaged 7.4% and 6.7% less elapsed time per cycle than C#, but used 16.6% and 9.1% more client CPU and 19–20% more memory allocation. Against the prior SDK, flat cycles took 2.5% less time and skewed cycles took 1.8% more. Both favored the new SDK in the first order and the prior SDK in reverse. The incremental path keeps upserts. These comparisons measure the three changes together and show no reliable incremental CPU win from the reader changes.

Single-root moves were slower on average. The largest new SDK move took 63.8 ms flat and 34.1 ms skewed. Medians were much closer (3.27 / 3.29 / 3.33 ms flat and 2.32 / 2.41 / 2.53 ms skewed in C# / prior / new order). Inclusive p95 rose from 11.05 to 12.62 ms flat and 5.90 to 11.22 ms skewed against the prior SDK. Each distribution has only 48 moves per arm. All samples are included.

All three implementations passed eleven checks and detected both negative controls in each order. The verifier checked 60 builds and 1,008 incremental operations. Timing varied across runs, especially on flat data. Compare matched arms within each experiment.

### Longer comparison against conventional C#

The [follow-up](optimized-costs.json) repeats the [client cost comparison](#skewed-first-builds-and-flat-update-cpu) with da740d57 replacing b4aba26c. Six fresh skewed first-build pairs alternated starting order. The SDK won all six, averaging **6.240 s vs 6.905 s** (9.6% less elapsed time). It used 5.344 vs 5.603 s of client CPU. Document writes took 967 vs 962 ms on the server. Total top-level statement execution took 1.522 vs 2.000 s. These are separate observations from the two three-way first builds above.

Each of two mirrored flat batches ran five publications and 52 seven-change cycles per arm. The windows below overlap. The first two rows distinguish the standard schedule from later work. The third uses the previous four-cycle warmup rule.

| Cycles | Pairs | Mean elapsed ms, C# / SDK | Mean client CPU ms, C# / SDK | SDK CPU overhead | Mean JIT ms, C# / SDK |
|---|---:|---:|---:|---:|---:|
| 1–12 | 24 | 95.37 / 88.70 | 48.83 / 58.06 | 18.9% | 6.50 / 14.47 |
| 13–52 | 80 | 85.82 / 81.94 | 40.14 / 41.69 | 3.9% | 0.84 / 0.67 |
| 5–52 | 96 | 86.07 / 82.17 | 41.19 / 44.00 | 6.8% | 1.75 / 2.70 |

The new SDK finished 77/96 cycles sooner after four warmups. The two moves combined took 4.41 ms for C# and 4.48 ms for the SDK. The [paired block interval](#does-the-flat-slowdown-repeat) for this difference spans −0.13 to +0.27 ms. The five facility changes accounted for almost all the elapsed saving and CPU overhead. They averaged 81.66 vs 77.70 ms elapsed and 37.50 vs 40.25 ms CPU. Across complete cycles the intervals for SDK minus C# were −6.89 to −0.25 ms elapsed and +1.50 to +4.32 ms CPU. This replay checked 32 additional builds and 1,456 updates. It did not include the prior SDK.

The most reproducible improvement is the reduction in rebuild write cost. Before attributing a CPU improvement to either reader change, compare them separately under the longer schedule. In particular, the short-run single-root tail and warm facility CPU remain worth tracking.

### Reproduction

Use the original [collection build directory](#compact-child-grouping-and-page-identity-reuse), the [retirement build directory](#postgresql-generation-retirement) and a checkout containing both SDK commits. Run the [comparison](page_setup.py) from `materialized-view`. The [longer runner](client_costs.py) checks the first schedule's host hashes against the checked-in archive.

```sh
python3.13 twelve/page_setup.py /tmp/optimized-first /tmp/collections-first "$sdk" --optimized
python3.13 twelve/page_setup.py /tmp/optimized-reverse /tmp/collections-first "$sdk" --optimized --reverse
python3.13 twelve/client_costs.py /tmp/optimized-costs /tmp/retirement-first /tmp/optimized-first --optimized
```

The full comparison uses the [original statement list](current-overlap.json) followed by `freshInsert` at index 39. The table name follows the existing normalized form. The archive test requires the new SDK to insert all 100K documents across 2,000 pages on each fresh build, including replacements. It requires unchanged upsert traffic for every incremental operation. The longer runner aggregates both forms as document writes.
## Document persistence and synchronous update CPU

### What makes the first write expensive?

The [previous comparison](#skewed-first-builds-and-flat-update-cpu) found that the SDK spent 571 ms more on document writes per skewed first build. The [isolated replay](document-writes.json) found a consistent cost for conflict handling. With the current payload, removing `ON CONFLICT DO UPDATE` saved **521 ms of PostgreSQL execution per 100K documents** on average. All 18 within-round comparisons across three payload paths favored plain insertion. Every target started empty.

The [runner](document_writes.py) first published and independently verified 100K skewed documents. The [SQL replay](document_writes.sql) copied the source-only table's key and collation, generation foreign key and write trigger. Each of six rounds ran all six combinations, rotating order so each occupied every position once. Each combination wrote 2,000 ordered pages of 50 into a truncated logged table. A full join checked every scope, root and JSON body against the original. The trigger had to report 100K writes.

| Input and extraction | Parse ms, insert / upsert | Execute ms, insert / upsert | Mean upsert penalty ms | Range of paired penalties ms |
|---|---:|---:|---:|---:|
| Explicit root and body, `jsonb_to_recordset` (SDK) | 616 / 602 | 900 / 1,420 | 521 | 283–699 |
| Same payload, `jsonb_array_elements` | 609 / 640 | 909 / 1,518 | 609 | 167–1,138 |
| Document array, root from `Id` (conventional) | 568 / 578 | 796 / 1,398 | 602 | 476–808 |

On the SDK payload the plan reported about 4.8 MB more WAL with conflict handling. The paired median execution penalty was also 521 ms. Absolute times drifted considerably across rounds. Keeping the upsert and switching to a flat document array saved only 22 ms of mean execution and 25 ms of parsing, losing on combined time twice in six rounds. Inferring keys from the body would also require a contract for missing bodies and arbitrary identity mappings.

The SQL probe times a cast of reconstructed PostgreSQL JSON text to JSONB separately, then passes the decoded page to `EXPLAIN (ANALYZE, WAL, TIMING OFF)`. It measures extraction and persistence together. Text formatting differs from the original .NET wire payload. Each replay uses one transaction, with no network, per-page commits or checkpoint work inside the measured statements. Compare differences within the replay. Adding parse and execution times does not reproduce the driver's server counter.

### First-build trial with conflict handling restricted to revisits

The [disposable adapter](fresh_scan.py) supplies a proposed generation UUID and compares it with the ID returned by registration. Only a matching ID in the source-only store enables plain inserts during the ordered initial scan. A resumed generation returns the existing ID. Resumes, replay scans, incremental changes and other stores retain upserts. This keeps the identity mapping, nullable body, primary key, foreign key, transaction and checkpoint behavior intact. A duplicate on the fresh path fails the page. The trial does not infer freshness from the cursor.

The [six fresh pairs](fresh-scan.json) kept the SDK host, relation binary, payload, page size and databases fixed in configuration, swapping only the PostgreSQL adapter. Each arm ran in its own process and fresh store. Order alternated. The verifier checked all 100K writes and documents per arm. PostgreSQL recorded the expected statement on all 2,000 pages.

| Mean per skewed first publication | SDK b4aba26c | Trial | Trial lower in |
|---|---:|---:|---:|
| Elapsed | 8.288 s | 7.786 s | 5/6 |
| Document execution | 1,608 ms | 1,073 ms | 6/6 |
| All PostgreSQL execution | 2,259 ms | 1,711 ms | 6/6 |
| Statement WAL | 91.14 MiB | 86.56 MiB | 6/6 |
| Client CPU | 6.363 s | 6.400 s | 3/6 |

**Document execution fell 33.2%. Mean elapsed time fell 6.1%.** The median paired elapsed saving was 719 ms. In pair four, the trial took 1.78 s longer despite saving 397 ms in document execution. The first pair favored the trial by 1.84 s. Keep both observations. The server saving is more consistent than the elapsed gain. This experiment covers a fresh skewed first build only.

The [trial qualification](fresh-scan-checks.json) passed all eleven checks, including rollback, resume, moves and incremental retry. Both negative controls failed at their expected checks. To repeat it, copy the checked `compiledchecks` host from the collection comparison, replace only `Cohesive.Adapters.Postgres.dll` from the trial and run the [existing qualification modes](compiled_pages.py) (`reference`, `drop-type`, `drop-move`) on fresh databases. The archive test matches the adapter hash and all three verdicts. Production adoption should add focused tests for a pending replay that has written beyond the scan cursor and for retry after an uncertain commit.

### CPU inside 200-root updates

The [Linux profile](update-cpu.json) uses the unchanged application binding with two disposable instrumented builds of b4aba26c. The [runner](update_cpu.py) mirrors their order on four fresh flat stores. Each process runs one initial publication and 52 verified seven-change cycles. Exclude the first 12 cycles for warmup. The three facility renames affecting exactly 200 roots (restored, middle and busy) yield 240 measured updates per probe. Each update reads four 50-root pages, admits 44 related inputs across those pages and projects 200 documents with 1,600 child records.

The coarse probe reads the Linux thread CPU clock only around synchronous work on one thread. The table excludes database awaits, provider work, serialization and writes. It measures SDK costs, not excess CPU over C#. The earlier process clocks also included background and concurrent work.

| Region | Mean µs per update | Share |
|---|---:|---:|
| Read fields, check output, sort and construct results | 463 | 32.3% |
| Admit related inputs, including snapshots and identities | 388 | 27.1% |
| Prepare provider requests and lookup keys | 267 | 18.6% |
| Check returned keys and attach owners | 115 | 8.0% |
| Page setup and root admission | 100 | 7.0% |
| Group child positions and set up slots | 47 | 3.3% |
| Build forward indexes | 37 | 2.6% |
| Prepare evaluation and check limits | 14 | 1.0% |

These regions total **1.43 ms per update**. The two process means were 1.62 and 1.24 ms. The same three regions led in both. The separate fine probe raised total measured CPU to 2.12 ms, mostly inside admission. Its nested Stopwatch intervals are clues about relative costs. They include timer overhead and possible preemption and cannot be added to the coarse figures.

* **Projection.** Compiled reads, identity checks and guards took 213 µs for children and 115 µs for roots including the root field copy. DTO creation took 50 µs for children including rank and list insertion and 12 µs for roots. Sorting and assembling 800 arrays took 66 µs. The [compiled reader](https://github.com/cohesivesystems/cohesive/blob/b4aba26c7f911924c310561df607cc8e5bfe1f23/src/Cohesive.Relations/Authoring/CompiledPageReader.cs) follows references, reads snapshot slots and checks each value contract. These intervals cannot isolate contract checks from field access.
* **Admission.** Related identity extraction, inverse owner checks, uniqueness checks and snapshot registration took 152 µs together. Across roots and related rows, conversion took 97 µs, compact storage 82 µs and input validation 56 µs. Empty intervals over the same 2,974–2,996 rows already took 46 µs. Removing validation has little measured upside and would break the contract.
* **Requests.** Filling the 28 forward request maps and tracking owners took 94 µs. Ordering and copying their keys took 82 µs. The request path also includes inverse keys, grouping and scheduling. Index creation for later projection is a smaller CPU target than request preparation.

For the next CPU experiment, specialize compiled slot reads for known scalar contracts while preserving null, missing, type and constraint checks and the general fallback. On the input side, test reading identity and inverse owner fields by precomputed snapshot ordinals. Keep immutable storage, duplicate detection and unexpected-key rejection. Benchmark with the per-row probes removed before drawing a speed conclusion.

### Reproduction

Run from `materialized-view` with the [client cost](#skewed-first-builds-and-flat-update-cpu), [retirement](#postgresql-generation-retirement) and [collection](#compact-child-grouping-and-page-identity-reuse) outputs and a checkout containing b4aba26c. The runners require fresh output paths. The document experiments reuse the checked first-build client. The CPU probe retains the same runtime switches, including required direct projection. All runs use the default Linux thread pool.

```sh
python3.13 twelve/document_writes.py /tmp/write-replay /tmp/client-costs
python3.13 twelve/fresh_scan.py /tmp/first-inserts /tmp/client-costs "$sdk"
python3.13 twelve/update_cpu.py /tmp/update-cpu /tmp/retirement-first /tmp/collections-first "$sdk"
```

For CPU means, discard the first 36 retained observations in each process and average each named interval's total milliseconds across the two runs of the same probe. Use `threadMs` from `coarse` for the table and `elapsedMs` from `fine` for nested timings. The latter include a paired empty interval for each admitted scalar row.
## Skewed first builds and flat update CPU

**The skewed first build was a tie on average. The flat CPU gap was largest in the first twelve cycles.** The [original comparison](#compact-child-grouping-and-page-identity-reuse) reported 28.7% higher first-build latency and 21.7% higher flat cycle CPU for Cohesive. The [longer comparison](client-costs.json) uses conventional C# and [SDK b4aba26c](https://github.com/cohesivesystems/cohesive/commit/b4aba26c7f911924c310561df607cc8e5bfe1f23) with the same application bindings, default Linux thread pool, four SDK readers, 100K loads and 50-root pages.

### First publication on skewed data

A first build times `BackfillAsync` in a fresh client after seeding and initialization. It includes first use of the page pipeline. It excludes process startup, seeding, initialization and verification. Each pair uses separate fresh stores on shared PostgreSQL and MongoDB servers. First position alternates by pair.

| Pair | First | Conventional s | Cohesive s | Difference s |
|---|---|---:|---:|---:|
| 1 | C# | 8.337 | 7.989 | −0.348 |
| 2 | SDK | 7.888 | 8.410 | +0.522 |
| 3 | C# | 7.751 | 7.911 | +0.161 |
| 4 | SDK | 10.512 | 10.321 | −0.191 |
| 5 | C# | 8.040 | 7.735 | −0.305 |
| 6 | SDK | 7.099 | 7.208 | +0.109 |
| **Mean** | | **8.271** | **8.263** | **−0.009** |

Each won three pairs. The earlier estimates came from two observations per arm. The [reverse run](page-collections-reverse.json) contributed most of that gap (8.73 vs 12.75 s). In that pair, Cohesive used 0.86 s more client CPU and 0.63 s more PostgreSQL execution time. These clocks overlap and omit waits. The archive cannot identify the cause of the remaining elapsed difference. In the new run the slowest pair was slow for both clients.

There is a repeatable cost inside that result. Across all six pairs, the Cohesive document upsert took longer on the server than the conventional insert. It averaged 1.641 vs 1.070 s, with 91.1 vs 86.5 MiB of total statement WAL per build. All other top-level PostgreSQL execution combined took 0.656 vs 1.150 s. The conventional implementation joins lookup tables in its root query. Cohesive reads them separately and uses a resumable upsert with an explicit root key. These data do not isolate conflict handling from JSON decoding or schema differences. Client CPU averaged 6.318 vs 6.436 s despite higher reported JIT compilation time (1.346 vs 1.222 s). Six local pairs support dropping the 29% penalty as a prediction. They do not establish equivalent performance across environments.

### Flat incremental CPU

Two mirrored batches each ran five publications followed by 52 seven-change cycles per arm. The first position follows an ABBA sequence, reversed in batch two. Each cycle moves one stop out and back and renames five facilities, touching 1,002 roots across all operations, counting repeats. The prior comparison ended after cycle 12. The table separates that same window from the next 40 cycles and also shows the warmup rule used in the [flat replay](#flat-incremental-latency-and-forward-lookups). Windows overlap where indicated.

| Cycles per batch | Pairs | Mean client CPU ms, C# / SDK | CPU overhead | Mean JIT ms, C# / SDK | Mean elapsed ms, C# / SDK |
|---|---:|---:|---:|---:|---:|
| 1–12 | 24 | 42.15 / 51.09 | +21.2% | 6.32 / 11.49 | 82.36 / 79.73 |
| 13–52 | 80 | 37.56 / 38.78 | +3.2% | 0.98 / 0.43 | 81.05 / 73.96 |
| 5–52 | 96 | 38.28 / 40.55 | +5.9% | 1.93 / 2.11 | 80.96 / 74.54 |

The early gap coincided with 5.17 ms more measured compilation per cycle. `JitInfo.GetCompilationTime` covers runtime activity across threads. It cannot be subtracted directly from CPU. The same applies to GC pauses. In cycles 5–52 those pauses averaged 0.43 vs 0.59 ms. Even among the 75 pairs with less than 1 ms of compilation per arm, Cohesive used 1.62 ms more CPU on average.

For cycles 5–52 the SDK used **2.27 ms more client CPU** while finishing **6.43 ms sooner** on average. The corresponding paired block intervals were +0.83 to +3.63 ms and −8.67 to −4.79 ms using the [same resampling method](#does-the-flat-slowdown-repeat). Cohesive was faster in 88/96 pairs and used less CPU in only 12/96. The CPU penalty appeared in both batches (+2.60 and +1.95 ms).

| Per cycle, 5–52 | C# CPU ms | SDK CPU ms | C# elapsed ms | SDK elapsed ms | SQL statements, C# / SDK |
|---|---:|---:|---:|---:|---:|
| Two single-root moves | 3.44 | 3.36 | 3.90 | 3.93 | 20 / 32 |
| Five facility changes | 34.84 | 37.19 | 77.06 | 70.61 | 188 / 256 |

The difference came from fan-out. Across the full cycle, user CPU rose 3.11 ms and kernel CPU fell 0.83 ms. PostgreSQL execution fell from 35.50 to 28.72 ms even though Cohesive executed more statements. Several statements can share a driver round trip. The write counter covers the document insert or upsert only, so the conventional delete is in the rest of the total.

### Where the CPU goes

The [separate phase run](client-phases.json) repeated both orders with process-wide [Linux CPU clocks](LinuxPhases.cs) between sequential phases. Overall CPU rose by 2.29 ms per warm cycle (+2.28 and +2.30 by batch), close to the main run's 2.27 ms. Each phase includes concurrent work and runtime activity on other threads. The conventional probe materializes deferred documents before serialization to time projection separately.

| Mean CPU ms per cycle, 5–52 | C# | SDK | SDK minus C# |
|---|---:|---:|---:|
| Source reads and input binding | 26.04 | 28.07 | +2.04 |
| Projection | 0.83 | 2.71 | +1.88 |
| Transaction control and reverse routing | 5.49 | 6.31 | +0.81 |
| Packing and serialization | 1.81 | 1.18 | −0.63 |
| Document writes | 4.49 | 2.67 | −1.82 |

Cohesive used 21.93 ms for source reads and 6.14 ms for page preparation and binding. Conventional C# constructs several lookup tables as it reads, so compare the combined cost. The SDK checks identities, admits immutable rows and propagates owners. Its projection interval starts at evaluation preparation. The conventional projection interval starts with grouping visits. These are approximate boundaries. The additional work through projection was 3.92 ms per cycle overall and 4.24 ms for facility changes alone. Lower packing and write CPU offset 2.45 ms of the overall difference. Phase sums omit a small amount of work at the measurement boundaries.

The two instrumented skewed pairs also averaged close to a tie (6.646 vs 6.629 s). Reading, binding and projecting took 3.67 vs 3.33 s elapsed. Packing, writes and control together took 2.97 vs 3.30 s. The latter combines checkpoint and commit work because the two implementations charge it to different phases.

**Next experiment.** For changes, profile the synchronous work inside binding and projection on the 200-root facility path after warmup. Preserve snapshot and validation checks. For initial builds, isolate conflict handling and the JSON payload format on identical empty generations before changing the resumable write path. The observed server cost alone cannot predict the end-to-end gain.

### Reproduction

From `materialized-view`, reuse the first [retirement build](#postgresql-generation-retirement) and [collection comparison](#compact-child-grouping-and-page-identity-reuse) directories. The [main runner](client_costs.py) verifies the original timing source, application bindings and runtime manifests before swapping the measurement executable. The [phase runner](client_phases.py) additionally needs an SDK checkout containing b4aba26c. It instruments a temporary archive. One setup attempt stopped before measurement because the allocation tracer and timing host had different source hashes. The runner pins the original timing source and takes only the reference hashes from the tracer.

```sh
python3.13 twelve/client_costs.py /tmp/client-costs /tmp/retirement-first /tmp/collections-first
python3.13 twelve/client_phases.py /tmp/client-phases /tmp/retirement-first /tmp/collections-first "$sdk"
```

The verifier checked every document and write set for 32 builds and 1,456 changes in the main run and 24 builds and 1,456 changes in the phase run. Archive labels `conventional` and `compiled` mean C# and Cohesive respectively. Match by shape, batch and step. Skew step zero is the initial build. Flat steps 0–4 are the five publications. Sum `userMs + kernelMs` for the seven samples per step starting at step 5. For phase CPU, sum each phase's `cpuMs` instead. The extended schedule keeps appending a character on each rename, so payloads grow slightly over time in both arms.

## Flat incremental latency and forward lookups

### Does the flat slowdown repeat?

The [original comparison](#compact-child-grouping-and-page-identity-reuse) saw the 200-root busy update rise from 17.72 to 19.44 ms. The [longer replay](flat-updates.json) found no sustained mean increase. Tail latency remains uncertain.

The [runner](flat_updates.py) kept the same Linux clients, four readers, default thread pool and 100K flat data. It compared just the two SDKs, 025d90ee (`cohesive`) and b4aba26c (`compiled`), with the same application binding. The host added GC counts and extended the workload. Each of two batches used fresh stores per arm, five builds, four warmup cycles and 48 measured seven-change cycles. The first SDK alternated in an ABBA pattern, reversed in batch two. The verifier checked 20 builds and 1,456 updates including warmup. Every matched operation had identical affected root counts and SQL call and row counts.

| Workload | Mean ms, prior → current | Median ms | p95 ms | Current faster |
|---|---:|---:|---:|---:|
| Busy facility | 15.824 → 15.743 | 15.460 → 15.222 | 19.744 → 21.154 | 48/96 |
| Full cycle | 82.199 → 82.563 | 79.698 → 79.634 | 101.691 → 101.810 | 55/96 |

* Busy mean differences were +0.026 and −0.188 ms by batch. The other 200-root changes rose from 14.779 to 15.162 ms (restored) and 14.707 to 14.892 ms (middle).
* Going first won 64/96 busy pairs. The current SDK averaged 0.926 ms faster going first and 0.764 ms slower going second. In the original three-arm comparison it won only 4/12 in **each** relative order, so position alone cannot explain the original result.
* Busy client CPU fell from 8.513 to 8.488 ms and PostgreSQL execution from 6.446 to 6.404 ms. Reverse reads rose from 0.327 to 0.475 ms, mostly in batch one. Document writes fell from 2.287 to 2.272 ms. Client CPU and server execution can overlap and omit waits. Neither accounts for the original gap.
* Busy allocation fell 10.5% to 1.80 MB. Generation 0 collections fell from 25 to 22 with no generation 2 collections. Even among 55 pairs without a collection on either side, p95 rose from 19.29 to 20.91 ms. Overall, 5 prior and 9 current busy updates exceeded 20 ms.

The paired 95% bootstrap intervals for current minus prior were −0.64 to +0.48 ms for busy mean, −3.23 to +4.00 ms for busy p95 and −1.45 to +2.50 ms for cycle mean. These describe two local batches. They cannot establish equivalent tails. Keep balancing run order and measure more independent batches before treating the tail as a regression.

To reproduce the intervals, pair by batch and step from step 9 onward. Sum the seven times for each cycle. Split each batch into twelve consecutive four-pair blocks. For each metric start Python's `random.Random(166)`, draw 12 blocks per batch with `choices` in batch order and recompute the difference across the pooled pairs. Use inclusive p95 and sorted indices 250 and 9749 from 10,000 draws.

### What would reusing forward dictionaries save?

For each 50-root page, `RootedPage.Prepare` creates seven dictionaries from requested key to owners. After validation, `CompiledPageReader.ForwardIndex` builds seven more from returned ID to row position. That adds 14,000 projection dictionaries per 100K replacement.

The [disposable trial](page_structures.py) keeps the first dictionaries through projection. As each admitted row attaches, it copies any owners needed downstream and records the snapshot position in the request entry. Unreturned keys keep −1 so they cannot resolve to row zero. The tradeoff is wider entries and longer retention of missing keys. The SDK branch is unchanged.

[Measured allocations](forward-maps.json) use bytes per affected root for the two phases and process-wide managed MiB for the whole operation. The latter includes work outside both phases.

| Workload | Request creation, SDK → trial | Projection index, SDK → trial | Total MiB, SDK → trial | Saved |
|---|---:|---:|---:|---:|
| Flat replacement | 341 → 413 | 238 → 3 | 862.23 → 846.99 | 1.8% |
| Skew replacement | 336 → 407 | 227 → 3 | 857.87 → 843.32 | 1.7% |
| Flat cycle | 347 → 419 | 216 → 3 | 8.916 → 8.784 | 1.5% |
| Skew cycle | 337 → 408 | 200 → 3 | 42.113 → 41.519 | 1.4% |

Wider entries consumed about a third of the gross index savings on replacements. Filling requests still cost 122–155 bytes per root and sorting keys cost 173–179. A single-root move saved only about 1 KiB overall. Before adopting reuse, test a compact position representation with sparse responses and measure uninstrumented latency. Keeping a large request map alive to project a handful of returned rows could erase the benefit.

Both arms passed all eleven checks and caught both negative controls. The trial passed 1,335 Relations tests. The allocation run verified 12 builds and 336 changes, with one initial build and one warmup cycle excluded per arm and shape. Means cover two replacements and eleven cycles per arm and shape. The synchronous counters measure allocation volume, not peak live memory or speed.

### Reproduction

Run from `materialized-view` with the [retirement](#postgresql-generation-retirement) and [collection](#compact-child-grouping-and-page-identity-reuse) build directories and an SDK checkout containing b4aba26c.

```sh
python3.13 twelve/flat_updates.py /tmp/flat-repeat /tmp/retirement-first /tmp/collections-first
python3.13 twelve/page_structures.py /tmp/forward /tmp/retirement-first "$sdk" --forward
```

## Compact child grouping and page identity reuse

[SDK b4aba26c](https://github.com/cohesivesystems/cohesive/commit/b4aba26c7f911924c310561df607cc8e5bfe1f23) implements the four changes from the [allocation investigation](#page-collections-and-owner-tracking). For example, a load with stops, shipments, tracking events and dispatch notes previously needed four dictionaries mapping each load ID to itself. The [page reader](https://github.com/cohesivesystems/cohesive/blob/b4aba26c7f911924c310561df607cc8e5bfe1f23/src/Cohesive.Relations/Authoring/RootedPage.cs) now uses the admitted root ID set for direct inverse requests when the adapter needs no stored dependencies. It still counts every owner against the dependency limit, including roots without children, and checks returned keys. Terminal forward reads skip the parallel owner array. Intermediate inputs keep it to propagate ownership.

[Child grouping](https://github.com/cohesivesystems/cohesive/blob/b4aba26c7f911924c310561df607cc8e5bfe1f23/src/Cohesive.Relations/Authoring/IndependentCollections.cs) links positions in reverse insertion order so each chain preserves provider order. The projector still sorts the output by the declared child keys. The [input binder](https://github.com/cohesivesystems/cohesive/blob/b4aba26c7f911924c310561df607cc8e5bfe1f23/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs) clears a page-local scratch set between compact snapshot admissions. The root set reserves up to 128 initial entries. [Regression tests](https://github.com/cohesivesystems/cohesive/blob/b4aba26c7f911924c310561df607cc8e5bfe1f23/src/Cohesive.Relations.Tests/IndependentCollectionPageTests.cs) cover interleaved children, shared IDs across inputs, duplicate IDs within an input, invalid owners and unexpected terminal keys with typed projection enabled and disabled.

The [first](page-collections.json) and [reverse](page-collections-reverse.json) schedules use fresh stores and the original Linux hosts with default .NET thread-pool settings. The [runner](page_setup.py) checks host hashes and swaps only `Cohesive.Relations.dll` between SDK arms. The archive labels `conventional`, `cohesive` and `compiled` refer to concurrent conventional C#, [025d90ee](https://github.com/cohesivesystems/cohesive/commit/025d90ee38bc36dec33cdf015d2188b6efc52867) and b4aba26c respectively. Both SDKs use four concurrent readers, immutable snapshots, compiled projection and separate documents. Qualification allows fallback. Timing requires direct projection. Neither SDK contains diagnostic counters.

### Full comparison

All three arms passed the eleven behavioral checks and detected both dropped changes in each order. The verifier checked 60 builds and 1,008 incremental operations. The archive test matches operation order, affected roots, SQL calls and row counts against the previous workload.

Each cell gives mean elapsed milliseconds / managed MiB. Each arm and distribution has two initial builds, eight committed replacements and 24 seven-operation cycles. Move and busy rows are per operation and already included in cycle totals.

| Distribution | Operation | Conventional C# | Prior SDK | New SDK |
|---|---|---:|---:|---:|
| Flat | Initial build | 7,336 / 760.5 | 6,802 / 978.9 | 7,163 / 878.6 |
| Flat | Replacement | 7,665 / 742.4 | 8,341 / 965.1 | 7,363 / 862.3 |
| Flat | Cycle | 104.3 / 7.48 | 101.5 / 9.92 | 98.8 / 8.92 |
| Flat | Move | 3.26 / 0.116 | 3.19 / 0.130 | 3.50 / 0.127 |
| Flat | Busy, 200 roots | 18.1 / 1.43 | 17.7 / 1.91 | 19.4 / 1.71 |
| Skew | Initial build | 7,939 / 755.5 | 9,059 / 973.5 | 10,216 / 872.6 |
| Skew | Replacement | 8,894 / 734.7 | 8,353 / 959.5 | 7,819 / 857.9 |
| Skew | Cycle | 507.6 / 35.23 | 452.5 / 46.97 | 427.8 / 42.11 |
| Skew | Move | 5.59 / 0.117 | 5.44 / 0.130 | 4.27 / 0.127 |
| Skew | Busy, 4,451 roots | 417.8 / 31.52 | 376.1 / 42.08 | 357.4 / 37.69 |

Managed allocation fell in all 356 matched SDK operations. Replacements saved 102.8 MiB flat and 101.6 MiB skewed, both about 10.6%. Cycles saved 10.1% and 10.4%. Single-root moves saved only 2.5–2.7%. The new SDK still allocated 16–17% more than conventional C# on replacements and 19–20% more on cycles.

Timing was more variable. The prior SDK took 17.62 s for one flat replacement. All observations are included. The second order was slower on skewed replacements for every arm. The conventional mean went from 6.56 to 11.23 s, the previous SDK from 6.64 to 10.06 s and the new SDK from 6.40 to 9.23 s. Initial builds were slower on average for the new SDK than the previous one, with only two samples per distribution.

| Workload | Median ms, C# / prior / new | New faster than prior | New faster than C# | Mean client CPU ms, C# / prior / new |
|---|---:|---:|---:|---:|
| Flat replacement | 7,310 / 7,118 / 6,944 | 4/8 | 4/8 | 4,086 / 3,842 / 3,725 |
| Skew replacement | 7,676 / 7,542 / 7,805 | 5/8 | 5/8 | 4,316 / 4,112 / 3,846 |
| Flat cycle | 89.7 / 88.5 / 88.6 | 9/24 | 13/24 | 49.2 / 59.7 / 59.9 |
| Skew cycle | 438.3 / 413.4 / 372.5 | 13/24 | 20/24 | 218.1 / 238.3 / 221.6 |

The busiest flat facility update deserves a follow-up. Mean time rose from 17.1 to 17.7 ms in the first order and 18.4 to 21.2 ms in reverse. Client CPU rose 11% overall, and the new SDK won only 8/24 pairs. On the skewed busy facility it won 15/24. These runs measure the four changes together and cannot isolate the cause of the slowdown.

### Reproduction

Use the first [bounded lookup comparison](#bounded-lookup-capacity-and-deferred-placement) build directory and a checkout with both SDK commits. The host hashes must match the original archive.

```sh
python3.13 twelve/page_setup.py /tmp/collections-first /tmp/setup-first "$sdk" --collections
python3.13 twelve/page_setup.py /tmp/collections-reverse /tmp/setup-first "$sdk" --collections --reverse
```

## Page collections and owner tracking

The [diagnostic](page_structures.py) compares [025d90ee](https://github.com/cohesivesystems/cohesive/commit/025d90ee38bc36dec33cdf015d2188b6efc52867) with a disposable copy containing all five changes below. It uses the same application binding, immutable snapshots, validation, four SDK readers, default Linux thread pool and 50-root pages. The [archive](page-structures.json) records total process allocations and disjoint current-thread counters around synchronous operations. These counters exclude database waits. The comparison measures allocation only.

| Mean managed allocation | Current SDK | Trial | Reduction |
|---|---:|---:|---:|
| Flat 100K replacement | 965.0 MiB | 862.2 MiB | 10.7% |
| Skew 100K replacement | 959.5 MiB | 857.8 MiB | 10.6% |
| Flat incremental cycle | 9.92 MiB | 8.91 MiB | 10.1% |
| Skew incremental cycle | 46.98 MiB | 42.11 MiB | 10.4% |
| Flat one-root move | 132.6 KiB | 129.1 KiB | 2.7% |
| Skew one-root move | 132.8 KiB | 129.3 KiB | 2.6% |

### Requests and owners

Each page builds seven forward dictionaries and four inverse dictionaries. On flat replacements forward dictionary creation costs 341 bytes per root, filling them costs 122 and sorting the keys costs 179. On skew the same intervals cost 336, 155 and 173. Filling includes allocating additional owner sets for shared keys. The trial leaves all three forward intervals intact. It also keeps validation of every returned key.

All four inverse requests go directly from the root to child rows. When the adapter needs no stored dependencies for an edge, the admitted root IDs already define the lookup keys and each root owns itself. The trial uses the root set for membership, still charges each edge against the dependency budget and produces a fresh sorted key array per reader. It also skips parallel owner arrays for terminal forward inputs. Inverse inputs keep their owners for child grouping.

### Child grouping and identity checks

[ChildPositions](ChildPositions.cs) builds a dictionary from owner ID to the first row position and one integer array linking each position to the next. Building backwards preserves provider order. The DTO projector still applies the requested child sort. On both distributions, grouping drops from 583 to 186 bytes per root. Materialization drops another 128 bytes per root when the projector walks positions directly.

The trial pre-sizes the root ID set and clears a single scratch set between sequential traversal admissions. Each input still checks for duplicates independently. Provider reads can overlap, but admission happens after the batch completes. The scratch set belongs to one page. If admission becomes parallel, each concurrent admission needs independent storage. Forward indexes remain separate, avoiding the coupling in the [earlier index experiment](#shared-forward-identity-indexes).

| Bytes saved per root on replacements | Flat | Skew |
|---|---:|---:|
| Inverse maps, fill and sorted keys | 182 | 182 |
| Forward owner arrays | 65 | 62 |
| Child grouping and materialization | 525 | 525 |
| Traversal identity sets | 263 | 254 |
| Root identity set | 42 | 42 |

These are measured interval differences in a combined prototype. They reconcile to within one byte per root of the process-wide savings before rounding. Child grouping accounts for about half. For a single-root move, the largest measured saving is 1,760 bytes from reusing traversal identity sets. Prioritize grouping and identity sets for the next SDK change, then measure the lookup changes separately. Run uninstrumented comparisons in both orders before drawing latency conclusions.

### Verification and reproduction

Each arm passed eleven checks and detected both dropped changes. The verifier checked all 12 builds and 336 incremental operations in the scale runs. Flat ran baseline first and skew ran trial first. Per arm and distribution, exclude the initial build and first seven-operation cycle, leaving two committed replacements and eleven cycles. Divide summed interval bytes by summed affected roots. Move figures cover both moves per measured cycle.

The first qualification attempt left a measurement open when projection exited early. The final runner enables linear counters only for direct projection workloads. Qualification permits canonical fallback with counters disabled. The disposable trial also passed all 1,333 Relations tests. The published SDK is unchanged.

Run from the materialized-view directory using the original [retirement](#postgresql-generation-retirement) build directory and an SDK checkout containing 025d90ee.

```sh
python3.13 twelve/page_structures.py /tmp/structures /tmp/retirement-first "$sdk"
dotnet test /tmp/structures/trial/025d90ee38bc36dec33cdf015d2188b6efc52867/src/Cohesive.Relations.Tests/Cohesive.Relations.Tests.csproj -c Release
```

## Bounded lookup capacity and deferred placement

[SDK 025d90ee](https://github.com/cohesivesystems/cohesive/commit/025d90ee38bc36dec33cdf015d2188b6efc52867) reserves up to 128 entries per [request dictionary](https://github.com/cohesivesystems/cohesive/blob/025d90ee38bc36dec33cdf015d2188b6efc52867/src/Cohesive.Relations/Authoring/RootedPage.cs#L211-L216), based on the number of parent rows. Dictionaries still grow for larger pages. This bounds the initial allocation when many parents share a key or have no reference. A [257-root test](https://github.com/cohesivesystems/cohesive/blob/025d90ee38bc36dec33cdf015d2188b6efc52867/src/Cohesive.Relations.Tests/RootedPageTests.cs) exercises growth, shared owners, missing targets and the dependency limit.

The [input binder](https://github.com/cohesivesystems/cohesive/blob/025d90ee38bc36dec33cdf015d2188b6efc52867/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs#L349-L371) builds default placement declarations on a plan cache miss. An explicit binding still creates a builder and includes any previously admitted defaults. Snapshot capture, row and identity checks, validation of source coverage and cache checks for changed limits and owner-scoped identities remain active.

The [runner](page_setup.py) uses the existing [retirement schedule](#postgresql-generation-retirement) with the default Linux .NET thread pool, four concurrent SDK readers and 50 roots per page. The [first](page-setup.json) and [reversed](page-setup-reverse.json) orders use independent stores. In each archive, `conventional` is concurrent conventional C#, `cohesive` is [c666e955](https://github.com/cohesivesystems/cohesive/commit/c666e9551dac4692c626f94e2c7cf4e21910b723) with separate documents and `compiled` is the new SDK. Only `Cohesive.Relations.dll` differs between SDK hosts. Both require direct compiled projection during timing. The earlier [capacity experiment](#dictionary-capacity-experiment) was a separate diagnostic. These comparisons measure the combined changes.

Each implementation passed the 11 checks and detected both dropped changes in both orders. The independent verifier checked document contents and write sets for 60 builds and 1,008 incremental operations. Archive tests check runtime and assembly hashes, operation order, affected roots, SQL calls and row counts. A first launch failed on a runner argument mismatch after qualification and before timing. Both reported orders started from fresh databases.

### Full comparison at default thread-pool settings

Each cell shows mean elapsed milliseconds / managed MiB. Per implementation and distribution there were two initial builds, eight committed replacements and 24 cycles. Each cycle includes two single-root moves and five facility updates, including the busy facility. Move and busy rows are per operation and already included in the cycle.

| Distribution | Operation | Conventional C# | Prior SDK | Optimized SDK |
|---|---|---:|---:|---:|
| Flat | Initial build | 7,690 / 761.5 | 7,523 / 1,107.5 | 7,309 / 981.0 |
| Flat | Replacement | 6,989 / 742.4 | 7,469 / 1,090.6 | 7,481 / 965.1 |
| Flat | Cycle | 106.6 / 7.48 | 98.3 / 11.11 | 100.9 / 9.92 |
| Flat | Move | 2.96 / 0.116 | 3.63 / 0.154 | 3.45 / 0.130 |
| Flat | Busy, 200 roots | 19.8 / 1.43 | 18.2 / 2.13 | 19.9 / 1.91 |
| Skew | Initial build | 8,573 / 754.4 | 7,144 / 1,095.8 | 6,807 / 976.6 |
| Skew | Replacement | 7,068 / 734.7 | 6,486 / 1,079.2 | 6,411 / 959.5 |
| Skew | Cycle | 345.8 / 35.23 | 327.9 / 52.53 | 332.1 / 46.97 |
| Skew | Move | 2.62 / 0.117 | 2.85 / 0.154 | 2.90 / 0.130 |
| Skew | Busy, 4,451 roots | 295.6 / 31.52 | 276.3 / 47.04 | 279.7 / 42.07 |

Managed allocation fell in all 356 matched SDK operations, including initial builds. Each 100K replacement saved 125.5 MiB flat and 119.7 MiB skewed (11.5% and 11.1%). Cycles saved 10.7% and 10.6%. Each move saved about 24.5 KiB (15.5–15.6%). The remaining gap to conventional C# is 30–31% on replacements, 33% on cycles and 11–12% on moves.

Elapsed time varied by order. In the first batch flat replacements fell from 7.50 to 6.92 s and skewed replacements from 7.29 to 6.85 s. In reverse, flat rose from 7.43 to 8.05 s and skewed from 5.68 to 5.97 s. Across both batches the new SDK won 5/8 flat and 3/8 skewed replacements against its parent. It won 12/24 flat and 11/24 skew cycles, with mean cycle time up 2.7% and 1.3%. It beat conventional C# on 16/24 cycles in each distribution. These runs support an allocation improvement. They do not establish a consistent latency improvement.

Mean client CPU milliseconds, summed across threads and excluding database servers.

| Workload | Conventional C# | Prior SDK | Optimized SDK |
|---|---:|---:|---:|
| Flat replacement | 3,698 | 3,816 | 3,760 |
| Skew replacement | 3,649 | 3,353 | 3,230 |
| Flat cycle | 52.2 | 62.4 | 61.6 |
| Skew cycle | 173.1 | 193.8 | 191.2 |

Reproduce from the materialized-view directory with the first [retirement build directory](#postgresql-generation-retirement) and both commits in the SDK checkout. The runner checks the original portable host hashes before swapping the candidate library.

```sh
python3.13 twelve/page_setup.py /tmp/setup-first /tmp/retirement-first "$sdk"
python3.13 twelve/page_setup.py /tmp/setup-reverse /tmp/retirement-first "$sdk" --reverse
```

## Remaining managed allocations

The two [retirement](retirement.json) [orders](retirement-reverse.json) give these untraced process allocation totals, in bytes per affected root. The metric divides total managed bytes by total writes within each operation group. It includes the client drivers and excludes the verification step, PostgreSQL and MongoDB server memory.

| Workload | Conventional | SDK c666e955 | Extra bytes |
|---|---:|---:|---:|
| Flat replacement | 7,785 | 11,436 | 3,651 |
| Skew replacement | 7,703 | 11,317 | 3,614 |
| Flat facility changes excluding busiest | 7,631 | 11,364 | 3,733 |
| Skew facility changes excluding busiest | 7,528 | 11,223 | 3,695 |
| Flat busy facility, 200 roots | 7,486 | 11,180 | 3,694 |
| Skew busy facility, 4,451 roots | 7,427 | 11,082 | 3,655 |
| Flat stop move, one root | 121,456 | 161,170 | 39,714 |
| Skew stop move, one root | 122,971 | 161,521 | 38,550 |

### Where the bytes go

[EventPipe stacks](retirement-allocations.json) identify allocation sites. The [phase counters](page-bytes.json) measure disjoint intervals with `GC.GetTotalAllocatedBytes(true)` across awaits. They surround the whole concurrent read batch. Both diagnostics use Linux, default thread-pool settings, the same immutable snapshots and validation, 50 roots per page and four SDK readers. Each worker performs three builds and twelve seven-operation cycles. The initial build and first cycle warm the paths. The following results pool the remaining two replacements and eleven cycles per shape and arm, weighting by affected roots.

Selected SDK intervals in bytes per affected root. The busy facility has 4,451 roots on skew. Each move has one root.

| Interval | Flat replacement | Skew replacement | Skew busy | Skew move |
|---|---:|---:|---:|---:|
| Request preparation | 1,802 | 1,763 | 1,711 | 7,416 |
| Attaching owners | 269 | 264 | 250 | 1,856 |
| Placement declarations | 461 | 461 | 466 | 23,032 |
| Traversal snapshots and row checks | 476 | 471 | 458 | 5,136 |
| Identity set creation | 352 | 344 | 324 | 1,936 |
| Grouping children | 588 | 588 | 589 | 2,112 |
| Projection and evaluator preparation | 1,029 | 1,018 | 991 | 5,720 |
| Packing and document checks | 1,380 | 1,376 | 1,369 | 4,007 |

These are gross costs. On skewed replacements, the SDK source interval used 4,625 bytes per root against 5,942 for conventional C#. Packing used 1,376 against 1,151. The snapshot interval covers traversal inputs. Root admission is part of initial binding.

The [page reader](https://github.com/cohesivesystems/cohesive/blob/c666e9551dac4692c626f94e2c7cf4e21910b723/src/Cohesive.Relations/Authoring/RootedPage.cs#L205-L246) creates one request dictionary per traversal. Each maps a lookup key to its owning roots. Preparation includes scheduling the batch, tracking owners and sorting the requested keys. The [input binder](https://github.com/cohesivesystems/cohesive/blob/c666e9551dac4692c626f94e2c7cf4e21910b723/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs#L265-L279) also builds placement declarations for all eleven acquired inputs before checking the prepared-plan cache. The root declaration is counted separately within projection.

### Dictionary capacity experiment

The temporary `sized` build changes one constructor in `Prepare`. It uses the number of parent rows as the initial dictionary capacity. It still tracks every owner, counts dependency pairs, validates inputs and performs the same projection. Both distributions passed the independent checks on every operation.

| Total metered bytes per root | Conventional | SDK | Sized SDK |
|---|---:|---:|---:|
| Flat replacement | 7,793 | 11,435 | 10,619 |
| Skew replacement | 7,711 | 11,316 | 10,561 |
| Flat busy facility | 7,504 | 11,178 | 10,506 |
| Skew busy facility | 7,436 | 11,083 | 10,418 |
| Flat move | 121,307 | 160,722 | 160,739 |
| Skew move | 123,065 | 161,001 | 160,872 |

Pre-sizing saved about 78 MiB per flat replacement and 72 MiB per skewed replacement, closing 21–22% of the measured gap. Request preparation alone fell from 1,802 to 987 bytes per flat root and from 1,763 to 1,009 on skew. The busy-facility savings were about 6%. Move preparation stayed at 7,416 bytes. This diagnostic ran last and makes no latency claim.

For a production change, bound the initial capacity and test highly shared and mostly absent keys. A parent count can substantially overestimate distinct requests. For small updates, investigate delaying placement declarations until a cache miss while preserving source coverage, identity checks, limits, explicit placement and fallback behavior. The 23,032 bytes per page is the measured cost of that interval, not a guaranteed saving. Neither experiment changes the published SDK.

Treat the phase totals as diagnostics. The conventional meter materializes the deferred document sequence before serialization. Its source interval includes three child lookups and Mongo dictionaries. Cohesive groups children later. The process counters include incidental background work. EventPipe sampled about 100 KB at a time, with just 24–37 ticks per arm and shape across 22 measured moves. A sample can attribute the entire interval to the allocation that crossed the threshold. For example, sampled JSON bytes exceeded the entire directly measured packing interval. No events were lost. Use the untraced runs for latency and the phase counters for attribution.

### Reproduction

Keep the build directory from the first [retirement run](#postgresql-generation-retirement). The [trace runner](retirement_allocations.py) checks dependency and runtime configuration hashes before tracing. The [phase runner](page_bytes.py) instruments an archived SDK checkout. Both use the existing write-set and document verifier on fresh stores. The archives omit raw traces and intermediate build outputs.

```sh
python3.13 twelve/retirement_allocations.py /tmp/retirement-traces /tmp/retirement-first
python3.13 twelve/page_bytes.py /tmp/retirement-phases /tmp/retirement-first "$sdk"
```

## PostgreSQL generation retirement

[SDK c666e955](https://github.com/cohesivesystems/cohesive/commit/c666e9551dac4692c626f94e2c7cf4e21910b723) adds one opt-in binding change to the [compiled baseline](#compiled-snapshot-projection).

```csharp
.GroupDependenciesByRoot().UseSourceLookups(separateDocuments: true)
```

When every traversal resolves owners from indexed sources, the view has no stored dependencies. PostgreSQL previously checked the dependency foreign key once per deleted document anyway. These views can now store documents in `cohesive_root_source_documents`, with a cascading foreign key to the generation. The existing dependency foreign key still references the standard document table. Mixed plans stay there. Initialization adds the new table. Switching requires a rebuild and rebinding on publication. The first switch still pays to retire the old layout.

The [runner](retirement.py) compares conventional C# with overlapping reads, [5a63c720](https://github.com/cohesivesystems/cohesive/commit/5a63c720f5207b26485b68ec32b0f98237f7819a) and the new option. Both SDKs use four concurrent readers, immutable snapshots, validation and compiled projection. Timing requires direct projection. Linux uses the default .NET thread pool throughout. The [first batch](retirement.json) rotates workers and reverses the order on skewed data. The [second batch](retirement-reverse.json) reverses every measured position. In these files `cohesive` denotes the previous SDK and `compiled` the new option. The verifier follows the selected table. Statement IDs refer to [current-overlap.json](current-overlap.json) after normalizing the new table name.

Every arm passed all 11 checks and caught both negative controls in both batches. Each batch ran one initial build and four committed replacements per arm and distribution, followed by 12 seven-operation cycles. Each operation checked the exact write set and document contents. The archive test independently matches affected roots and SQL calls and rows to the frozen workload.

Mean elapsed times in milliseconds, per distribution and arm. Each initial build has two observations, each replacement eight and each cycle 24. Retirement is the server time of the generation delete, including cascades, already included in replacement time.

| Distribution | Operation | Conventional | Prior SDK | Separate documents |
|---|---|---:|---:|---:|
| Flat | Initial build | 10,031 | 10,854 | 9,910 |
| Flat | Replacement | 7,400 | 8,506 | 7,766 |
| Flat | Retirement within replacement | 78 | 695 | 81 |
| Flat | Incremental cycle | 91.8 | 92.6 | 88.6 |
| Skew | Initial build | 7,382 | 7,638 | 7,376 |
| Skew | Replacement | 6,450 | 6,758 | 6,373 |
| Skew | Retirement within replacement | 66 | 622 | 68 |
| Skew | Incremental cycle | 328.0 | 294.2 | 301.7 |

The generation delete was faster in all 16 SDK pairs. Mean replacement time fell 8.7% on flat data and 5.7% on skew. End-to-end wins were less consistent (4/8 and 6/8). Flat median replacement moved only from 7.89 to 7.83 s. Against conventional C#, the new option averaged 4.9% slower on flat replacements and 1.2% faster on skew. There is no retirement on an initial build.

Each cycle moves a stop, updates the vacated and joined facilities, moves it back, then updates the restored, middle and busiest facilities. This rewrites 1,002 or 4,937 roots counting repeats. The busiest skewed facility alone affects 4,451 roots and averaged 281, 249 and 254 ms respectively. A one-root move averaged 5.0, 5.0 and 5.6 ms on skew. The new option beat conventional C# in 16/24 flat and 22/24 skew cycles. Against the prior SDK it won 14/24 and 11/24. The skew cycle mean rose 2.6% overall, with a 5.2% increase in the first batch and a 0.5% decrease in reverse order. These updates never retire generations.

Mean client CPU and managed allocation per replacement or seven-operation cycle, in milliseconds and MiB.

| Distribution | Operation | Conventional | Prior SDK | Separate documents |
|---|---|---:|---:|---:|
| Flat | Replacement | 3,972 / 742 | 3,999 / 1,091 | 4,028 / 1,091 |
| Skew | Replacement | 3,587 / 735 | 3,231 / 1,079 | 3,307 / 1,079 |
| Flat | Cycle | 48 / 7.48 | 59 / 11.11 | 56 / 11.11 |
| Skew | Cycle | 164 / 35.23 | 174 / 52.53 | 179 / 52.53 |

The change removes a database cost at cutover. Managed allocations remained about 47% higher than conventional C# on replacements and 49% higher on cycles.

Reproduce from the materialized-view directory with both SDK commits in the checkout.

```sh
python3.13 twelve/retirement.py /tmp/retirement-first "$sdk"
python3.13 twelve/retirement.py /tmp/retirement-reverse "$sdk" --reverse
```

## Compiled snapshot projection

[SDK 5a63c720](https://github.com/cohesivesystems/cohesive/commit/5a63c720f5207b26485b68ec32b0f98237f7819a) compiles the code that supplies arguments to the typed DTO constructors. The [reader compiler](https://github.com/cohesivesystems/cohesive/blob/5a63c720f5207b26485b68ec32b0f98237f7819a/src/Cohesive.Relations/Authoring/CompiledPageReader.cs) turns each forward binding into a local variable, resolves lookup positions and field ordinals once, and uses the existing value contracts on every read. The page still builds indexes for its own rows. A cached ordinal applies only when the admitted snapshot has the exact layout. Other representations use name lookup. Missing targets still allow evaluation against the captured values. The experiment stays opt-in.

The [runner](compiled_pages.py) repeats the [skewed Linux profile](#skewed-linux-rebuild-phases) with the prior SDK, compiled SDK and conventional C# in every round. All run with zero spin. Both SDKs require direct projection during timing and allow fallback during qualification. All three passed eleven checks and detected both dropped changes in each batch. The [first](compiled-pages.json) and [reversed](compiled-pages-reverse.json) orders each use six workers on independent stores. Each worker builds 100K documents and replaces them four times. Every build passed write-set and document verification. SQL statement counts and rows matched the earlier workload for each reference.

Means below exclude the 12 initial builds, including first-use compilation. Client CPU, elapsed time and managed allocations come from the original timing hosts. Projection CPU comes from separate instrumented copies. Each column has eight warmed replacements per implementation. The conventional projection interval excludes grouping done during acquisition and uses eager document construction to separate serialization.

| Implementation | Projection CPU ms | Total client CPU s | Elapsed s | Managed MiB |
|---|---:|---:|---:|---:|
| Conventional C# | 46 | 2.40 | 7.32 | 735 |
| Cohesive a842a19e | 632 | 3.05 | 8.06 | 1,084 |
| Cohesive 5a63c720 | 266 | 2.54 | 7.29 | 1,079 |

Compilation reduced projection CPU in all eight measured pairs. The reduction was 57.3% in the first batch and 58.6% with the order reversed. The instrumented copies saved 366 ms in projection and 353 ms of total client CPU on average. The other phases collectively changed little.

In the original timing hosts, total client CPU fell 16.8% across both batches, improving in all eight pairs. Managed allocations fell by 4.2 MiB per replacement. Elapsed time fell 9.6% overall and improved in seven pairs. The first pair (11.61 s prior, 7.29 s compiled) contributed much of the difference. The median paired reduction was 4.4%, and the aggregate reduction changed from 15.6% in the first batch to 2.2% in the second.

Compared with conventional C#, the compiled SDK used 6.0% more client CPU and allocated 46.9% more. Its mean elapsed time was 0.5% lower, but it finished faster in only three pairs and the median paired time was 5.2% higher. This is insufficient evidence of a throughput advantage. These runs do not establish cold-start cost, incremental performance or behavior under default thread-pool settings.

Use the same portable build directory as the [Linux profile](#skewed-linux-rebuild-phases), both SDK commits and fresh output paths.

```sh
python3.13 twelve/compiled_pages.py /tmp/compiled-first /tmp/spin-comparison "$sdk"
python3.13 twelve/compiled_pages.py /tmp/compiled-reverse /tmp/spin-comparison "$sdk" --reverse
```

## Skewed Linux rebuild phases

**Projection accounts for most of the extra client CPU. PostgreSQL also spends time checking for dependencies that this view never stores.** Both costs appeared in each batch. The [original order](linux-phases.json) and [reversed order](linux-phases-reverse.json) use [SDK a842a19e](https://github.com/cohesivesystems/cohesive/commit/a842a19ec2367579bfa581303bb7251c61a6e043), skewed 100K data and zero spin inside the [Linux VM](#linux-thread-pool-comparison). Each round interleaves the two unmodified clients and two instrumented copies. All 40 builds passed the write-set and document verifier. SQL calls and row counts matched the previous zero-spin workload. The means exclude eight initial builds.

### Original clients

Across eight paired replacements, Cohesive averaged 3.16 CPU seconds versus 2.54 for conventional C# (+24.3%) and 8.65 elapsed seconds versus 7.86 (+10.1%). Cohesive used more CPU and took longer in seven pairs each. The summed elapsed difference varied from +32.4% in the first batch to −5.7% in the second. The earlier +26.2% elapsed difference did not repeat at the same magnitude.

### Instrumented clients

The [runner](linux_phases.py) adds a [continuous process CPU clock](LinuxPhases.cs) and elapsed clock to disposable builds. Each phase includes work on all client threads during the interval, including runtime activity. Concurrent reads share one window. The conventional copy materializes documents before JSON serialization to separate the two steps. Across eight replacements per client, the instrumented copies averaged 2.58 and 3.27 CPU seconds and 8.03 and 8.76 elapsed seconds respectively. Use these measurements to locate costs. Use the original clients for the comparison.

| Mean ms per replacement | Conventional CPU | Cohesive CPU | Conventional elapsed | Cohesive elapsed |
|---|---:|---:|---:|---:|
| Source reads and input preparation | 1,938 | 2,044 | 4,198 | 3,359 |
| Projection | 51 | 666 | 43 | 665 |
| JSON and write preparation | 116 | 134 | 104 | 132 |
| Page writes, checkpoints and commits | 465 | 416 | 3,602 | 3,877 |
| Generation control and retirement | 8 | 14 | 84 | 723 |

Cohesive source reads used 1,569 ms of CPU and binding used 475 ms. Conventional source work includes building lookup tables during reads. Projection starts at visit grouping in conventional C# and at evaluation preparation in Cohesive, including indexing, field validation and typed assembly. Cohesive spent more CPU on projection in all eight measured pairs. It saved 839 ms of elapsed time acquiring and binding inputs, then spent an extra 622 ms projecting and 942 ms preparing writes, persisting and managing generations. These boundaries compare full workflows with different divisions of work.

### PostgreSQL evidence

In the instrumented builds, PostgreSQL reported 1,619 ms for Cohesive document upserts versus 982 ms for conventional inserts. Retirement averaged 712 versus 79 ms. The same directions held in the unmodified clients (1,653 versus 935 ms for document writes and 710 versus 168 ms for retirement). Statement execution is already inside elapsed time. The insert comparison includes different SQL, document envelopes and constraints, so it does not isolate a single cause.

After timed workers exited in the second batch, the runner used `EXPLAIN ANALYZE` on the generation delete in both disposable Cohesive databases. Each held 100,000 documents and zero dependency rows because reverse lookups use indexed sources. The [schema](https://github.com/cohesivesystems/cohesive/blob/a842a19ec2367579bfa581303bb7251c61a6e043/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs#L206-L214) still cascades deletes from documents to dependencies. The probe alternated the original schema with a transaction-local removal of that foreign key, reversing order on the second database. It rolled back every trial and rechecked counts. After one warmup per setting per database, the four measured deletes per setting gave these averages.

| Dependency foreign key | Trigger calls per delete | Trigger time | Retirement |
|---|---:|---:|---:|
| Present | 100,000 | 568 ms | 614 ms |
| Removed for the probe | 0 | — | 33 ms |

The 582 ms difference applies to this isolated delete. A production optimization must preserve referential integrity for views with stored dependencies, including views sharing the same tables. No SDK or database defaults changed.

Reproduce with the matching portable build directory from the [Linux comparison](#linux-thread-pool-comparison) and an SDK checkout containing the pinned revision. The runner checks binary manifests against `linux-spin.json`. For new builds, first regenerate that baseline in a disposable eval checkout. The [first runner](https://github.com/cohesivesystems/cohesive-evals/blob/3c0bf2f0a8e19760ff66714d132f70e49fe25e8a/relations/sequence/materialized-view/twelve/linux_phases.py) predates the post-run rollback experiment. The current runner includes it in either order.

```sh
python3.13 twelve/linux_phases.py /tmp/phases-first /tmp/spin-comparison "$sdk"
python3.13 twelve/linux_phases.py /tmp/phases-reverse /tmp/spin-comparison "$sdk" --reverse
```

## Linux thread-pool comparison

The [Linux runner](linux_spin.py) reused the portable assemblies from the [macOS comparison](#thread-pool-comparison-without-tracing), including the concurrent conventional binding and [SDK a842a19e](https://github.com/cohesivesystems/cohesive/commit/a842a19ec2367579bfa581303bb7251c61a6e043) with four concurrent readers and direct typed projection required. Each client pair differs only in `System.Threading.ThreadPool.UnfairSemaphoreSpinLimit`, omitted at default and set to 0 in the other worker. Neither run used a stack sampler.

The clients ran on .NET 10.0.13, Ubuntu 24.04 ARM64, inside Docker Desktop's 18-CPU Linux VM. PostgreSQL and MongoDB used the same images as before. All three shared Linux loopback. The macOS clients reached the databases through Docker port forwarding. Compare settings within each platform. Absolute differences between platforms also reflect network topology and shared VM resources.

The [first batch](linux-spin.json) followed the macOS order. The [second](linux-spin-reverse.json) reversed worker startup and every four-condition round using fresh processes and stores. Both references passed all eleven checks and caught both dropped changes in each batch. The verifier checked writes and documents for 80 builds. SQL calls and row counts matched each reference's frozen schedule. Excluding 16 initial builds leaves eight replacements per row below. CPU is process user plus kernel time, excluding database servers.

| 100K replacements | Mean CPU s, default → 0 | CPU change | Lower CPU at 0 | Mean elapsed s, default → 0 | Faster at 0 |
|---|---:|---:|---:|---:|---:|
| Flat conventional | 3.95 → 2.55 | −35.4% | 7/8 | 8.14 → 8.43 | 4/8 |
| Flat Cohesive | 4.15 → 2.67 | −35.6% | 8/8 | 8.67 → 7.71 | 5/8 |
| Skewed conventional | 3.84 → 2.03 | −47.1% | 8/8 | 7.32 → 6.38 | 6/8 |
| Skewed Cohesive | 3.86 → 2.87 | −25.6% | 8/8 | 7.81 → 8.05 | 3/8 |

Across both distributions, zero spin reduced conventional client CPU by 41.2% (3.89 to 2.29 seconds) and Cohesive client CPU by 30.8% (4.01 to 2.77 seconds). The first and reversed batches both showed reductions for each client. The effect also appeared on macOS, where reductions were larger at 61.0% and 44.4% respectively.

At default, Cohesive used 3.0% more CPU than conventional C# in aggregate. The difference switched direction between batches (+12.0% then −3.3%). At zero spin, Cohesive used 21.2% more CPU (+12.9% then +27.7%). On skewed inputs at zero spin, Cohesive used 41.7% more CPU and took 26.2% longer, finishing later in every pair. This comparison includes drivers, scheduling and persistence. It cannot isolate SDK overhead.

Keep runtime defaults for the primary comparison. Zero spin reduced summed elapsed time by 4.2% for conventional C# and 4.3% for Cohesive, with lower times in 10/16 and 8/16 pairs respectively. Individual rounds varied substantially. The first batch included a 13.18-second flat conventional replacement at zero spin and the reversed batch included a 14.87-second one at default. Both remain in the results. These runs cover rebuilds only on one Linux VM.

To reproduce, use the successful [untraced comparison](#thread-pool-comparison-without-tracing) output directory with its builds intact. Use fresh Linux output paths and the same database images. The reports include runtime information and hashes for the staged DLLs and configuration files.

```sh
python3.13 twelve/linux_spin.py /tmp/linux-first /tmp/spin-comparison
python3.13 twelve/linux_spin.py /tmp/linux-reverse /tmp/spin-comparison --reverse
```

## Thread-pool comparison without tracing

**The client CPU ranking reversed.** At the runtime default, Cohesive used less CPU in all eight paired replacements. With the spin limit set to zero, conventional C# used less CPU in seven of eight. The earlier [whole-client profile](#whole-client-cpu-sampling) measured Cohesive alone.

The [runner](spin_comparison.py) uses the [overlapped conventional binding](current-overlap.json) and [SDK a842a19e](https://github.com/cohesivesystems/cohesive/commit/a842a19ec2367579bfa581303bb7251c61a6e043) with four concurrent readers and direct typed projection required. It copies each Release build and sets `System.Threading.ThreadPool.UnfairSemaphoreSpinLimit` to `0` in the copy's runtime configuration. The default hosts omit the key. No stack sampler or SDK phase timers ran. CPU is process user plus kernel time across client threads, excluding database servers. Elapsed time includes waiting for providers and persistence.

Both references passed all eleven checks and detected both dropped changes. Each of the eight workers used fresh stores, built 100K documents and replaced them four times. The verifier checked writes and documents after every operation. Only one worker ran a rebuild at a time. Each condition occupied each position once and followed every other condition once within the four measured rounds per distribution. SQL statement calls and row counts matched each reference's frozen workload under both settings.

[Recorded results](spin-comparison.json) below are means per replacement, excluding the eight initial builds.

| Distribution | Client | Spin limit | Elapsed s | User CPU s | Kernel CPU s | Total CPU s | Managed MiB |
|---|---|---|---:|---:|---:|---:|---:|
| Flat | Conventional | Default | 13.31 | 3.62 | 3.59 | 7.22 | 743 |
| Flat | Cohesive | Default | 11.88 | 3.62 | 2.25 | 5.87 | 1,095 |
| Flat | Conventional | 0 | 12.66 | 1.70 | 1.21 | 2.91 | 743 |
| Flat | Cohesive | 0 | 11.48 | 2.35 | 0.89 | 3.24 | 1,095 |
| Skewed | Conventional | Default | 11.53 | 3.51 | 3.66 | 7.17 | 735 |
| Skewed | Cohesive | Default | 10.55 | 3.57 | 2.29 | 5.86 | 1,084 |
| Skewed | Conventional | 0 | 10.82 | 1.49 | 1.22 | 2.71 | 735 |
| Skewed | Cohesive | 0 | 10.68 | 2.38 | 0.90 | 3.28 | 1,084 |

Across both distributions, zero spin reduced conventional client CPU by 61.0% and Cohesive client CPU by 44.4%. At default, Cohesive used 1.33 fewer CPU seconds (−18.5%), explained by 1.36 fewer kernel seconds with similar user time. At zero, Cohesive used 0.45 more CPU seconds (+16.0%). Its extra 0.77 user seconds outweighed a 0.32-second kernel saving. That difference includes drivers, scheduling and application work. This experiment cannot assign it exclusively to SDK execution.

Elapsed time fell 5.4% for conventional C# (seven of eight pairs) and 1.2% for Cohesive (four of eight). Cohesive finished faster than conventional C# in seven of eight default pairs and three of eight zero-spin pairs. At zero, Cohesive's summed time was 5.7% lower despite a 1.6% slower median paired result. The zero-spin timing comparison is inconclusive.

This is a process-wide diagnostic on one macOS machine with one worker per condition per distribution. Keep runtime defaults for the primary comparison. Test independent processes and the deployment platform before recommending a setting. This run did not measure incremental updates.

Run from the materialized-view directory with Docker, Python 3.13, .NET 10, the pinned SDK commit available and a fresh output path.

```sh
python3.13 twelve/spin_comparison.py /tmp/spin-comparison "$sdk"
```

## Whole-client CPU sampling

[SDK a842a19e](https://github.com/cohesivesystems/cohesive/commit/a842a19ec2367579bfa581303bb7251c61a6e043) ran the same twelve-input reference with four concurrent readers and direct projection required. Both the [managed](client-stacks.json) and [native](native-stacks.json) runs passed all eleven checks and caught both dropped changes. Fresh workers built the initial 100K documents and replaced them twice. The verifier checked the write set and every document after each build. Only replacements enter the summaries.

The [managed trace](client_stacks.py) bracketed each rebuild with EventPipe markers. [TraceEvent](ClientStacks.cs) reported no lost events. Of 34,195 managed samples across four replacements, 30,530 (89.3%) hit wait, event-loop or GC poll frames. External samples are separate. Sampling threads at runtime suspension points overrepresents some frames. These counts cannot establish component CPU shares or GC time.

A separate default-only Xcode pilot identified frequent thread yielding and spinning. The [native comparison](native_stacks.py) repeated the default and changed only `System.Threading.ThreadPool.UnfairSemaphoreSpinLimit` to 0 in a disposable client runtime configuration. Flat ran default first and skew ran zero first. EventPipe was off. Xcode Time Profiler targeted the worker PID for six seconds starting at the replacement barrier. The [aggregator](summarize_stacks.py) counts a running stack containing `ThreadNative_YieldThread` or `ThreadNative_SpinWait` once, giving yield priority. These fractions describe the sampled portion. Client user and kernel CPU counters and elapsed time cover each full replacement, excluding verification and database server CPU. [Aggregated stacks](stack-samples.json) retain leading native symbols and leave unknown addresses unresolved.

| Mean per 100K replacement | Elapsed s | User CPU s | Kernel CPU s | Client CPU s | Yield or spin samples |
|---|---:|---:|---:|---:|---:|
| Flat default | 10.87 | 3.42 | 2.93 | 6.35 | 3,678 / 6,879 |
| Flat zero | 9.92 | 2.25 | 0.96 | 3.21 | 78 / 4,098 |
| Skewed default | 12.67 | 3.61 | 2.94 | 6.55 | 2,718 / 5,322 |
| Skewed zero | 12.49 | 2.49 | 1.02 | 3.50 | 49 / 3,223 |

Across distributions, yield or spin frames fell from 52.4% to 1.7% of running samples. Whole-client CPU fell 47.9% (6.45 to 3.36 CPU seconds), including 66.3% less kernel time. All four zero-limit replacements used less CPU than any default replacement. This points to thread-pool scheduling as a major cost on this macOS host. The earlier [page measurements](#cpu-profile-of-validated-pages) came from different runs and cannot be subtracted from these samples.

Elapsed time fell 8.7% flat and 1.5% skewed in aggregate. With just two replacements per condition, a single worker per condition and skewed timings ranging from 10.89 to 14.36 seconds, the throughput effect is uncertain. The setting affects the entire client. Keep it out of the SDK and standard benchmark. Test conventional C# and Cohesive under both settings without tracing before attributing any of this cost to Cohesive.

Reproduce from the materialized-view directory on macOS with Docker, Python 3.13, .NET 10 and Xcode Time Profiler access. Use fresh paths and an SDK checkout containing the pinned revision. The last step compares the captured reports with local copies before aggregation. Raw traces stay local.

```sh
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
python3.13 twelve/client_stacks.py /tmp/client-managed "$sdk"
# Stage new reports in a disposable eval checkout for aggregation.
cp /tmp/client-managed/report.json twelve/client-stacks.json
python3.13 twelve/native_stacks.py /tmp/client-native "$sdk"
cp /tmp/client-native/report.json twelve/native-stacks.json
python3.13 twelve/summarize_stacks.py /tmp/client-managed /tmp/client-native /tmp/stack-samples.json
```

## CPU profile of validated pages

The [profile](page-cpu.json) uses [SDK a842a19e](https://github.com/cohesivesystems/cohesive/commit/a842a19ec2367579bfa581303bb7251c61a6e043) and the same concurrent readers, 50-root pages and 100K fixtures as the [page position comparison](#page-positions-for-admitted-rows). The pinned SDK passed all eleven checks and caught both omitted changes before instrumentation. The [runner](page_cpu.py) modifies a disposable copy, requires direct projection and verifies the write set and every document after each rebuild. Timing excludes verification. Each distribution has one initial build excluded from the means and four replacements alternating coarse and detailed measurement, with the order reversed on skewed data.

The [meter](PageCpu.cs) uses the Darwin thread CPU clock around disjoint synchronous regions. Process CPU includes all client threads, including database drivers, serialization and GC. Database server CPU is outside this process. Elapsed rebuild time also includes waiting for I/O. These quantities cannot be added together.

| Coarse runs, mean ms per replacement | Flat | Skewed |
|---|---:|---:|
| Rebuild elapsed | 11,554 | 13,155 |
| Client process CPU | 6,803 | 6,872 |
| Setup and root admission CPU | 35 | 48 |
| Request preparation CPU | 129 | 147 |
| Related input binding CPU | 175 | 199 |
| Owner attachment CPU | 41 | 47 |
| Projection preparation CPU | 59 | 69 |
| Typed projection CPU | 544 | 593 |

Together these regions account for 1,043 ms of 6,838 ms of client CPU on average (15.3%). Typed projection accounts for 8.3%. The remainder includes work outside the measured regions. Its distribution is unknown.

Detailed runs use nested Stopwatch intervals for synchronous operations. These are raw elapsed measurements and may include preemption. The thread CPU totals for binding and projection rose from 187 and 569 ms to 309 and 657 ms respectively with detailed timers enabled. Use the following breakdown for ranking only. The empty interval is a separate check on the cost of reading the timer once per input. No overhead was subtracted.

| Detailed runs, mean elapsed ms per replacement | Flat | Skewed |
|---|---:|---:|
| Empty input interval | 12.8 | 13.7 |
| Convert CLR fields | 24.1 | 26.3 |
| Validate input | 16.6 | 15.1 |
| Check representation and store snapshot | 31.8 | 29.6 |
| Bind branch and resolve forward lookups | 241.2 | 254.2 |
| Read fields and check slot contracts | 241.9 | 242.4 |
| Validate projected fields | 39.8 | 43.3 |
| Construct 800K child DTOs | 17.0 | 17.3 |
| Construct 100K root DTOs | 4.4 | 6.3 |

Each detailed replacement admitted 1,583,003 flat or 1,551,010 skewed rows and projected 900,000 records. Input validation was close to the empty interval. DTO timers exclude collection sorting and array assembly. The [branch reader](https://github.com/cohesivesystems/cohesive/blob/a842a19ec2367579bfa581303bb7251c61a6e043/src/Cohesive.Relations/Authoring/IndependentCollections.cs) resolves bindings through dictionaries and looks up fields by path on every row. Precomputing binding and field ordinals while preserving contract checks is the strongest local lead. For overall rebuild speed, first sample the remaining client CPU across the whole process.

Reproduce on macOS with Docker from the materialized-view directory, using a fresh output path and an SDK checkout containing the pinned commit.

```sh
python3.13 twelve/page_cpu.py /tmp/page-cpu "$sdk"
```

## Page positions for admitted rows

The [admission probe](https://github.com/cohesivesystems/cohesive/blob/a842a19ec2367579bfa581303bb7251c61a6e043/src/Cohesive.Relations.Benchmarks/PageAdmissionProfile.cs) isolates managed allocation on synthetic 100-row pages. After 100 warmups, it averages 1,000 iterations using the current thread's allocation counter. Conversion and validation with reusable scratch storage allocated zero bytes for both shapes. This measurement says nothing about CPU time.

| Bytes per 100 rows | Scalar storage alone | With row tuples | With page positions |
|---|---:|---:|---:|
| Item, three strings | 2,872 | 6,928 | 2,872 |
| Stop, three strings and an integer | 6,928 | 10,984 | 6,928 |

On this runtime an `ObservationValue` occupies 32 bytes inline. Pairing it with an identity reference costs 40 bytes per array entry. Removing the array and builder saves 4,056 bytes per full page in both examples.

[AdmittedRows at a842a19e](https://github.com/cohesivesystems/cohesive/blob/a842a19ec2367579bfa581303bb7251c61a6e043/src/Cohesive.Relations/Execution/AdmittedRows.cs) keeps the validated scalar page, identity ordinal and count for eligible related inputs. It reconstructs each identity and value by position. Sorted roots, explicit keys, mixed storage and multiple chunks retain tuples. A transition to tuples copies already captured values without reading the provider again. The interpreter can still materialize rows for evidence.

The [first](page-positions.json) and [reversed](page-positions-reverse.json) batches compare against the [validated snapshot revision](#validated-typed-snapshots) at `5b5033c0`. Both arms require direct projection for every timed page. Qualification allows fallback. Each revision passed all eleven checks and detected both dropped changes in both orders.

The verifier checked 40 publications and 672 updates. SQL statement counts and rows matched. Percentages compare summed elapsed time for page positions against tuples, excluding eight initial publications. Positive means slower. Wins count faster pairs. Allocations are medians per operation.

| 100K loads | First | Reversed | Combined | Wins | Managed MiB, tuples / positions |
|---|---:|---:|---:|---:|---:|
| Flat replacement | +5.82% | −6.39% | −0.11% | 6/8 | 1,151.37 / 1,094.93 |
| Skewed replacement | −23.23% | +0.74% | −12.88% | 6/8 | 1,138.73 / 1,083.58 |
| Flat seven-change cycle | −0.92% | +5.06% | +2.26% | 12/24 | 11.69 / 11.15 |
| Skewed seven-change cycle | −6.29% | −1.65% | −4.23% | 13/24 | 55.31 / 52.75 |

Managed allocation fell in all 16 replacement pairs and all 48 cycle pairs. Both replacement distributions changed timing direction across batches. In the first batch, one skewed replacement took 19.34 seconds with tuples and 10.64 with positions. That pair accounts for 8.70 seconds of the combined 11.35-second difference. The median paired skewed replacement improved by just 0.95%. Keep the experiment opt-in. The repeatable benefit is 55–56 MiB less allocation per replacement.

To reproduce, set `sdk` to an SDK checkout at `a842a19e` with both revisions available. Run from the materialized-view directory with fresh output paths.

```sh
dotnet run --project "$sdk/src/Cohesive.Relations.Benchmarks" -c Release -- --page-admission-allocations
before=5b5033c00766788f54f8c92de912647528fd3ab6
after=a842a19ec2367579bfa581303bb7251c61a6e043
python3.13 twelve/current_pair.py /tmp/page-first "$sdk" "$before" "$after" --typed-arm both --require-direct
python3.13 twelve/current_pair.py /tmp/page-reverse "$sdk" "$after" "$before" --typed-arm both --require-direct
```

## Validated typed snapshots

[SDK #837 at 5b5033c0](https://github.com/cohesivesystems/cohesive/commit/5b5033c00766788f54f8c92de912647528fd3ab6) replaces the earlier raw references with page-owned scalar snapshots. Both experiments compare against [dbac5913](https://github.com/cohesivesystems/cohesive/commit/dbac5913a3d799f7f3c6e7d19c5df90917c71012) using the same [twelve-input application](references/current/Cohesive.cs). The switch remains off by default.

[Admission](https://github.com/cohesivesystems/cohesive/blob/5b5033c00766788f54f8c92de912647528fd3ab6/src/Cohesive.Relations/Execution/RootedInputAdmission.cs) reads each supported CLR row into reusable scalar slots and runs the existing shape validator. It copies strings, integers and nulls into an append-only page. Each admitted observation refers to its own range. Decimal and unsupported inputs retain ordinary storage. The evaluator can reconstruct the field view from those captured values without rereading a provider or its objects.

[Projection](https://github.com/cohesivesystems/cohesive/blob/5b5033c00766788f54f8c92de912647528fd3ab6/src/Cohesive.Relations/Authoring/TypedPageProbe.cs) uses the existing placement checks, slot contracts and forward lookups. It verifies complete field coverage and validates each mapped scalar before calling the DTO constructors. Direct output is limited to eligible sealed DTOs with string and integer fields and independent lists. More complex constraints, unsupported output shapes, telemetry and unresolved lookups retain the existing evaluation paths. This still uses scalar observation values and input row handles. It avoids materializing the nested output observation tree on eligible pages.

The [regression test](https://github.com/cohesivesystems/cohesive/blob/5b5033c00766788f54f8c92de912647528fd3ab6/src/Cohesive.Relations.Tests/IndependentCollectionPageTests.cs) changes a visit's position from 1 to 99 inside a subsequent reader. Both direct projection and missing-target fallback now return 1. The later reader runs once. Additional tests check invalid field diagnostics, snapshot isolation across storage chunks and parity with the general evaluator.

### Matched 100K results

The [first](immutable-pages.json) and [reversed](immutable-pages-reverse.json) batches alternate SDK order within each distribution. The runner enables `Cohesive.Experiment.TypedPages` on the snapshot arm and additionally requires direct projection on every timed page. Qualification retains fallback for deliberate gaps. Both arms passed all eleven checks and caught both dropped changes in both batches. The verifier checked 40 publications and 672 changes. SQL statement counts and rows matched across arms.

Percentages compare summed snapshot time with summed baseline time. Positive means slower. Wins count faster paired observations. Allocations are medians per operation. The eight initial publications are excluded.

| Workload | First | Reversed | Combined | Wins | Managed MiB, main / snapshots |
|---|---:|---:|---:|---:|---:|
| Flat replacement | −10.73% | −0.56% | −6.10% | 7/8 | 1,447.55 / 1,151.38 |
| Skewed replacement | −2.05% | +4.47% | +0.84% | 2/8 | 1,433.51 / 1,138.79 |
| Flat seven-change cycle | +9.47% | −3.54% | +2.63% | 14/24 | 14.61 / 11.69 |
| Skewed seven-change cycle | +3.43% | −3.35% | +0.30% | 10/24 | 69.64 / 55.30 |

Managed allocations fell in all 16 replacement pairs and 48 cycle pairs. The median replacement saved 295–296 MiB across distributions. The [raw-row experiment](#direct-typed-page-projection) saved 466–471 MiB against the same revision in separate batches, but did not preserve snapshots or validation. The gap includes differences in acquisition and projection, so it cannot be attributed to validation alone.

Total replacement time across both distributions fell from 201.99 to 195.95 seconds. Flat replacements improved in seven of eight pairs. Skewed replacements were slower in six of eight pairs, with a 4.84% median paired increase despite a much smaller change in the sum. Both update distributions changed direction when the execution order reversed. This supports a consistent allocation reduction and leaves skewed throughput open for further testing.

Run sequentially from the materialized-view directory with fresh output paths and both SDK commits available.

```sh
main=dbac5913a3d799f7f3c6e7d19c5df90917c71012
snapshot=5b5033c00766788f54f8c92de912647528fd3ab6
python3.13 twelve/current_pair.py /tmp/immutable-first "$sdk" "$main" "$snapshot" --typed-arm candidate --require-direct
python3.13 twelve/current_pair.py /tmp/immutable-reverse "$sdk" "$snapshot" "$main" --typed-arm parent --require-direct
```

## Direct typed page projection

[SDK #837](https://github.com/cohesivesystems/cohesive/pull/837) asks whether a rooted view can project provider records straight into the result DTO. The [prototype](https://github.com/cohesivesystems/cohesive/blob/79e17f542067e98a0bb12383618e813cef78cb3f/src/Cohesive.Relations/Authoring/TypedPageProbe.cs) branches from [merged main](https://github.com/cohesivesystems/cohesive/commit/dbac5913a3d799f7f3c6e7d19c5df90917c71012), with neither #828 nor #833. The twelve-input [application](references/current/Cohesive.cs) is byte-identical in both arms.

The SDK uses the compiled relation's independent collection branches, direct field mappings and lookup edges to generate key readers and constructor delegates once. For each page it retains the provider records, builds ordinal ID indexes and binds referenced rows to slots. It constructs the ordered child arrays and then the document. An absent forward target clears its slot, including on multi-hop paths. The existing page scheduler still enforces source bounds, tracks requested keys and owners, and invokes the same PostgreSQL and MongoDB providers. The experiment skips observation construction for page inputs and results. Change routing outside page projection can still use observations.

The [first batch](typed-pages.json) enables the experiment on the second SDK, and the [reversed batch](typed-pages-reverse.json) enables it on the first. The [runner](current_pair.py) sets the default-off `Cohesive.Experiment.TypedPages` switch only in that SDK's disposable qualification and timing hosts. The probe throws on an unsupported plan instead of silently timing a fallback. Both SDKs passed all eleven checks and caught both dropped changes in each batch. The independent verifier checked 40 publications and 672 changes. SQL statement calls and row counts matched across each pair.

Each percentage compares summed typed time with summed main time. Positive means slower. Wins count faster paired observations. Managed allocations are medians per operation. The eight initial publications are excluded.

| Workload | First | Reversed | Combined | Wins | Managed MiB, main / typed |
|---|---:|---:|---:|---:|---:|
| Flat replacement | −0.1% | +14.4% | +6.4% | 3/8 | 1,448.22 / 977.49 |
| Skewed replacement | −13.5% | +1.8% | −6.9% | 6/8 | 1,433.51 / 967.11 |
| Flat seven-change cycle | +4.1% | −5.0% | +0.05% | 14/24 | 14.61 / 9.89 |
| Skewed seven-change cycle | −10.6% | −7.3% | −9.0% | 20/24 | 69.64 / 47.01 |

Allocation fell in all 16 paired replacements and all 48 paired cycles. Each 100K replacement saved about 466–471 MiB. Summing both distributions gives 178.24 s on main and 178.18 s with typed projection. The two batches disagree on the direction of rebuild timing within each distribution. Only skewed updates consistently improved in total time across batches.

### Scope of the result

The prototype assumes trusted immutable records, ordinary CLR field names, string IDs, direct scalar mappings, positional constructors and independent lists. It bypasses normal shape admission, placement and output validation. It has no general fallback for unsupported shapes, low execution budgets or evaluation telemetry. This measures the whole experimental path, including the work skipped. It cannot isolate the cost of observation construction alone.

The [mutable-row counterexample](https://github.com/cohesivesystems/cohesive/blob/85e3c3c8d043f82e0406cb3bb04642181395c19c/src/Cohesive.Relations.Tests/IndependentCollectionPageTests.cs) shows why retaining raw references cannot be the default. A place reader changes an already acquired visit's position from 1 to 99. Main preserves 1 and the prototype emits 99. The test was added after measurement and changes no SDK implementation.

Keep the switch off. The [follow-up experiment](#validated-typed-snapshots) captures admitted scalars in page-owned storage and validates direct DTO projection. Prove eligibility before reading providers. Unsupported plans should use the existing path. If a page needs fallback after acquisition, it must use the captured values without invoking getters or providers again.

Run the two batches sequentially with both commits in the SDK clone. Use fresh output paths.

```sh
main=dbac5913a3d799f7f3c6e7d19c5df90917c71012
probe=79e17f542067e98a0bb12383618e813cef78cb3f
python3.13 twelve/current_pair.py /tmp/typed-first "$sdk" "$main" "$probe" --typed-arm candidate
python3.13 twelve/current_pair.py /tmp/typed-reverse "$sdk" "$probe" "$main" --typed-arm parent
```

## Shared forward identity indexes

[SDK #833](https://github.com/cohesivesystems/cohesive/pull/833) branches directly from [merged main](https://github.com/cohesivesystems/cohesive/commit/960b5ac836d799e52afcad9d15b675078ae42cac) and excludes #828. On eligible pages the [candidate](https://github.com/cohesivesystems/cohesive/commit/7fd2cb7a56995b56e4c6e49abe735d29c9d2ae35) checks forward identities by recording each row's position in a dictionary. Projection reuses that dictionary. Inverse inputs retain their prior identity checks. The admitted row sequence remains available for fallback.

The [first batch](shared-index.json) and [reversed batch](shared-index-reverse.json) used the same four-provider reference, alternating execution order within each distribution. The second batch swaps the two SDK arguments, so its `parent` label denotes 7fd2cb7a. Results below follow commit IDs. Each batch used fresh databases, passed all eleven checks and detected both dropped changes on each arm. Both arms issued matching SQL calls and returned matching row counts. Across the two batches the verifier checked 40 publications and 672 changes.

Each percentage compares total candidate time to total baseline time for the same work. Positive means slower. Wins count faster paired observations. Allocations are medians per operation before / after. The eight initial publications are excluded.

| Workload | First | Reversed | Combined | Wins | Managed MiB |
|---|---:|---:|---:|---:|---:|
| Flat replacement | −3.4% | −7.6% | −5.8% | 6/8 | 1,447.74 / 1,430.54 |
| Skewed replacement | +4.6% | +8.0% | +6.3% | 1/8 | 1,433.45 / 1,416.65 |
| Flat seven-change cycle | +2.7% | −3.5% | −0.7% | 10/24 | 14.61 / 14.45 |
| Skewed seven-change cycle | +1.8% | +4.8% | +3.4% | 9/24 | 69.65 / 68.90 |

Managed allocation fell in all 16 paired replacements and 48 paired cycles. The skewed replacement slowdown appeared in both batches. Its median paired increase was 1.9%, smaller than the aggregate 6.3% because a few large gaps carried more weight. PostgreSQL statement execution time also moved with the wall time, down 3.4% flat and up 3.5% skewed. These runs cannot establish why the timings diverged. Keep merged main as the baseline given the small allocation benefit and the skewed results.

The [separate profile](shared-index-profile.json) requalified both revisions and measured one warmed replacement and three busiest renames per arm and distribution. No trace events were lost. The [synchronous counters](#direct-allocation-counters) show how the cost moved. On flat data, indexing and advancing roots fell from 89.92 to 66.24 MiB while binding rose from 272.96 to 279.50 MiB. On skewed data, indexing fell from 88.84 to 66.24 MiB while binding rose from 269.02 to 276.59 MiB. Recording positions costs more during admission than a set of IDs alone. Child projection and collection completion were unchanged. Instrumented timings are excluded.

Run sequentially from the materialized-view directory with both commits in the SDK clone and fresh output paths.

```sh
main=960b5ac836d799e52afcad9d15b675078ae42cac
reuse=7fd2cb7a56995b56e4c6e49abe735d29c9d2ae35
python3.13 twelve/current_pair.py /tmp/index-first "$sdk" "$main" "$reuse"
python3.13 twelve/current_pair.py /tmp/index-reverse "$sdk" "$reuse" "$main"
python3.13 twelve/allocations.py /tmp/index-profile "$sdk" --scale shared-index.json
```

## Child collection allocations

The [allocation profile](current-profile.json) uses the [overlapping C# control and SDK revision](current-overlap.json) from the 100K comparison. Four separate processes verified eight builds and 112 changes. Tracing covered one warmed replacement and three warmed busiest-facility changes per arm and distribution. No events were lost. The sampled replacement totals were within 0.5% of allocation counters. Trace timings are excluded.

The SDK allocated 1,447 MiB against 742 MiB for conventional C# on a flat replacement, and 1,433 against 735 MiB on a skewed replacement. The 4,451-load rename allocated 62.4 against 31.5 MiB. Independent collection processing accounted for about 230 MiB of sampled allocations per replacement. Grouping child positions by owner created a LINQ group and backing storage for each populated owner in each branch. These samples attribute allocation intervals to stacks. They do not measure how much can be saved.

The [separate paired run](child-positions.json) compares [the integrated SDK](https://github.com/cohesivesystems/cohesive/commit/9ddf7b9186425ab3d9f62b87fc2efb734adcfe3f) with [the child position change](https://github.com/cohesivesystems/cohesive/commit/4ad5419f59a39910a77c4712d323e3ee30180e28). Both use the same four-provider reference. One root index serves all four branches on each page. Each branch links its rows in provider order using two arrays of positions. Ordered output goes directly into its final array.

Both SDKs passed all 11 checks and detected the dropped type and move at the chain and move checks. The run verified 20 publications and 336 changes outside the timers. SQL statement IDs refer to the dictionary in [current-overlap.json](current-overlap.json). Each cell gives **parent / candidate** medians over four replacement builds or twelve seven-change cycles per distribution. Initial publications are excluded.

| Demand | Replacement (s) | Replacement (MiB) | Cycle (ms) | Cycle (MiB) |
|---|---:|---:|---:|---:|
| Flat | 11.64 / 13.41 | 1,448 / 1,380 | 140.9 / 133.6 | 14.62 / 13.93 |
| Skewed | 10.52 / 9.81 | 1,434 / 1,366 | 470.8 / 481.6 | 69.67 / 66.30 |

Managed allocation fell in all eight paired replacements and all 24 paired cycles. Replacements saved about 68 MiB each (4.7–4.8%). The busiest skewed rename fell from 62.50 to 59.47 MiB. SQL statement counts and rows matched across arms.

### Repeat timing

The [reversed batch](child-positions-reverse.json) swapped the two commit arguments, then the [third batch](child-positions-repeat.json) restored their original order. The runner labels positions by argument order. In the reversed file, `parent` is 4ad5419f and `candidate` is 9ddf7b91. The table follows the commits throughout. Each percentage compares summed wall time of 4ad5419f to 9ddf7b91, excluding initial builds. Positive values mean slower. A win means the change took less time within a pair.

| Workload | Original | Reversed | Third | All batches | Wins | Allocated MiB, median before / after |
|---|---:|---:|---:|---:|---:|---:|
| Flat replacement | +7.1% | +3.8% | +11.1% | +7.6% | 4/12 | 1,447 / 1,380 |
| Skewed replacement | −7.1% | −6.5% | +1.7% | −4.4% | 8/12 | 1,434 / 1,366 |
| Flat update cycle | −1.5% | −2.9% | +9.0% | +1.9% | 15/36 | 14.61 / 13.93 |
| Skewed update cycle | +3.0% | +0.5% | +5.3% | +2.8% | 17/36 | 69.66 / 66.32 |

All three batches passed qualification and matched SQL calls and row counts across arms. Allocation fell in all 24 replacement pairs and 72 cycle pairs. The flat slowdown persisted in each batch, with a median paired increase of 5.4%. Flat replacements took 137.65 s before and 148.16 s after in total. Summed PostgreSQL statement execution rose from 37.20 to 38.51 s. Server execution can overlap application work, so subtracting these sums cannot isolate SDK time. The distributions differ in key reuse, and timing varies between batches. Keep the integrated baseline pending a way to retain the allocation savings without losing flat throughput.

### Direct allocation counters

The [paired profile](child-profile.json) requalified both SDK revisions, then added the existing [thread allocation meter](RebuildMeter.cs) to disposable copies. Four fresh processes verified eight builds and 112 changes. Counters cover one warmed replacement and three warmed busiest renames per arm and distribution. Each interval stays on one thread, with no nesting or provider waits. All traces reported zero lost events. Instrumented timings are excluded.

| Synchronous work per replacement | Flat MiB before / after | Skewed MiB before / after |
|---|---:|---:|
| Prepare lookup requests and batches | 171.82 / 171.82 | 168.11 / 168.11 |
| Bind returned source rows | 272.96 / 272.96 | 270.36 / 270.36 |
| Attach owners | 25.28 / 25.28 | 24.80 / 24.80 |
| Build indexes, sort and advance roots | 89.92 / 47.27 | 88.84 / 46.19 |
| Read and project parent fields | 43.20 / 43.20 | 43.20 / 43.20 |
| Visit and project child rows | 108.84 / 96.63 | 108.84 / 96.63 |
| Finish ordered collections | 46.45 / 34.24 | 46.45 / 34.24 |
| Convert results to DTOs | 64.13 / 64.13 | 64.13 / 64.13 |

These selected phases explain 67.07 MiB of savings on either distribution. Index construction and traversal saved 42.65 MiB. Visiting children and finishing collections each saved 12.21 MiB across 400,000 collections. The 4,451-load rename shows the same pattern, saving 1.90, 0.55 and 0.55 MiB respectively.

Source binding was the largest measured phase. EventPipe attributed 149 and 197 MiB to input binding on the flat runs, even though direct counters measured the same 273 MiB on both. The sampler assigns each interval to one stack, and its categories have different boundaries from the meter. Use the sampled types to identify candidates and the counters to compare costs.

[Source binding](https://github.com/cohesivesystems/cohesive/blob/9ddf7b9186425ab3d9f62b87fc2efb734adcfe3f/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs) allocates scalar field storage, a snapshot of identity/value pairs and a set for checking unique identities. [Projection](https://github.com/cohesivesystems/cohesive/blob/9ddf7b9186425ab3d9f62b87fc2efb734adcfe3f/src/Cohesive.Relations/Authoring/IndependentCollections.cs) builds another identity index for forward lookups. The [follow-up](#shared-forward-identity-indexes) tests reuse of that binding index on the integrated baseline while retaining the snapshot for general evaluation. The 270–273 MiB includes all eleven acquired inputs, so only a fraction is addressable by sharing that index.

Run from the materialized-view directory with a local SDK clone containing all three commits and fresh output paths. Run the timing batches sequentially, away from the allocation traces.

```sh
parent=9ddf7b9186425ab3d9f62b87fc2efb734adcfe3f
child=4ad5419f59a39910a77c4712d323e3ee30180e28
python3.13 twelve/current_pair.py /tmp/child-positions "$sdk" "$parent" "$child"
python3.13 twelve/current_pair.py /tmp/child-positions-reverse "$sdk" "$child" "$parent"
python3.13 twelve/current_pair.py /tmp/child-positions-repeat "$sdk" "$parent" "$child"
python3.13 twelve/allocations.py /tmp/current-profile "$sdk" --scale current-overlap.json
python3.13 twelve/allocations.py /tmp/child-profile "$sdk" --scale child-positions.json
```

## Current 100K reference comparison

The [current Cohesive reference](references/current/Cohesive.cs) uses `ConcurrentReads: 4` with the [SDK from PR #764](https://github.com/cohesivesystems/cohesive/commit/0e36a285babc18c475095422125cfccd0816e829). It is the exact binding from the [four-provider trial](#batching-and-independent-provider-reads). Ready PostgreSQL table reads share one batch, which can run alongside the independent facility, preference and profile queries. Indexed source lookups cover all traversal paths here. The [sequential reference](references/Cohesive.cs) stays frozen for the original qualification, earlier SDKs and authoring studies.

### Unchanged conventional C#

In the [first comparison](current-scale.json), Cohesive finished all eight replacement rebuilds and all 24 mixed update cycles faster than the [conventional reference](references/Conventional.cs). Summed replacement time fell 24.7% flat and 29.5% skewed. Summed cycle time fell 22.1% and 31.4% respectively. Cohesive allocated about 1.95× as many managed bytes per replacement.

Each cell lists **conventional C# / Cohesive**. Initial publications are single observations. Replacement figures are medians of four builds. Each update cycle includes two single-load moves and five facility renames. The per-operation medians pool 24 moves, 48 smaller renames and 12 busiest renames per distribution. Each cycle median uses 12 sums of seven operation times.

| Demand | Initial (s) | Replacement (s) | Replacement allocation (MiB) | Replacement WAL (MiB) |
|---|---:|---:|---:|---:|
| Flat | 14.18 / 10.64 | 13.76 / 9.80 | 742 / 1,447 | 142 / 158 |
| Skewed | 15.16 / 9.39 | 13.62 / 9.61 | 735 / 1,434 | 157 / 133 |

| Demand | Move (ms) | Smaller rename (ms) | Busiest rename (ms) | Cycle (ms) | All cycles (s) | Cycle allocation (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| Flat | 4.99 / 3.65 | 30.47 / 23.24 | 31.49 / 22.21 | 169 / 127 | 2.07 / 1.61 | 7.48 / 14.60 |
| Skewed | 5.22 / 4.58 | 20.76 / 15.15 | 608.78 / 407.64 | 706 / 474 | 8.82 / 6.05 | 35.25 / 69.68 |

The busiest facility affects 200 loads on flat data and 4,451 on skewed data. The latter accounted for 2.47 of the 2.77 seconds saved across twelve skewed cycles.

### Overlapping reads on both sides

The [second comparison](current-overlap.json) gave conventional C# the same opportunity to overlap I/O. After reading the roots and stops, the staged control starts the three MongoDB reads alongside the remaining child queries. Those SQL queries still run sequentially on their single connection. The checked-in conventional source is unchanged. Cohesive uses the same reference as in the first run.

| Demand | Initial (s) | Replacement (s) | Replacement allocation (MiB) | Replacement WAL (MiB) |
|---|---:|---:|---:|---:|
| Flat | 11.80 / 11.66 | 14.93 / 13.30 | 742 / 1,447 | 140 / 158 |
| Skewed | 21.49 / 16.91 | 16.00 / 14.13 | 735 / 1,434 | 162 / 137 |

| Demand | Move (ms) | Smaller rename (ms) | Busiest rename (ms) | Cycle (ms) | All cycles (s) | Cycle allocation (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| Flat | 7.35 / 6.85 | 47.42 / 37.12 | 41.70 / 39.66 | 252 / 212 | 3.49 / 2.66 | 7.49 / 14.60 |
| Skewed | 3.64 / 3.39 | 16.10 / 14.15 | 418.13 / 385.71 | 483 / 452 | 6.01 / 5.82 | 35.23 / 69.68 |

Cohesive finished three of four replacement pairs faster on each distribution. Summed replacement time fell 9.1% flat and 11.4% skewed. PostgreSQL spent 34–35% more aggregate execution time on Cohesive replacements despite the lower elapsed time. Managed allocations remained about 1.95× conventional C#.

Cohesive finished 11 of 12 flat update cycles faster, saving 23.7% in total. It finished eight of 12 skewed cycles faster, saving 3.2%. The busiest facility consumed about 87% of Cohesive's skewed update time and the difference on that rename was only 2.0% in total. With twelve cycles in one process pair, the evidence for a skewed update advantage is limited.

### Scope and reproduction

Each comparison used separate fresh processes and databases for each arm and distribution. The [runner](current_scale.py) alternates first position across steps and reverses the starting arm for skew. Both arms use 50-root pages and the same write-set and document verifier. Each comparison verified 20 publications and 336 changes. Both arms passed all 11 checks and detected both dropped deliveries at the expected chain and move checks in each comparison. The MongoDB probe synchronizes concurrent evidence writes. Verification and SQL diagnostics run outside the measured operations.

This is a single-writer test on local PostgreSQL and MongoDB. The conventional implementation uses SQL joins and indexed reverse lookups. It omits the SDK's concurrent rebuild and replay protocol. Cohesive's source lookups require reliable delivery of changes, including the old and new owners of a move. The two runs used separate databases and occurred at different times. Compare arms within each run. These data cannot isolate the effect of concurrency from differences in SQL batching, mapping and publication.

From the materialized-view directory, point `$sdk` at a trusted clone containing the pinned SDK commit. The [original runner](https://github.com/cohesivesystems/cohesive-evals/blob/ad826a8afb6fb27e5a998a55fcdc62370c51493e/relations/sequence/materialized-view/twelve/current_scale.py) produced the first report before the optional control was added.

```sh
python3.13 twelve/current_scale.py /tmp/current-refs "$sdk"
python3.13 twelve/current_scale.py /tmp/overlap-refs "$sdk" --overlap
```

## Batching and independent provider reads

**Use `ConcurrentReads: 4` for this Load Search binding.** On 100,000 loads with flat demand, the median seven-change cycle fell from 157.2 to 130.2 ms. The combined changes reduced total warm time by 17.6% and finished faster in 64 of 72 matched cycles. This is a local incremental benchmark with one writer. It does not establish the same gain for skewed demand, concurrent writers or remote databases.

| Warm cycle | Parent | Batched metadata | Batched metadata and overlap |
|---|---:|---:|---:|
| Median elapsed | 157.2 ms | 152.7 ms | 130.2 ms |
| p95 elapsed | 308.2 ms | 207.8 ms | 197.8 ms |
| Mean elapsed | 172.6 ms | 160.7 ms | 142.1 ms |
| Median control and transaction work | 10.4 ms | 7.7 ms | 8.2 ms |
| Median provider reads | 72.2 ms | 72.5 ms | 49.3 ms |
| Median persistence | 31.8 ms | 31.7 ms | 32.2 ms |
| Median allocated | 14.81 MiB | 14.81 MiB | 14.75 MiB |

The [parent](https://github.com/cohesivesystems/cohesive/commit/09d43c18f17364e08186902814db19961992dc80) sends the advisory lock and generation lookup separately. The [new SDK](https://github.com/cohesivesystems/cohesive/commit/0e36a285babc18c475095422125cfccd0816e829) sends both in one Npgsql batch. They remain distinct READ COMMITTED statements so a queued writer sees the generation published while it waited. With default sequential reads, summed elapsed time fell 6.9% and the candidate won 44 of 72 cycles. The control interval fell in 65 pairs. The total saving ranged from 0.1% to 11.5% across trials, so attributing the entire difference to batching would overstate the evidence.

On that same SDK, the third arm changed only the staged reference's `RootedPageLimits` to allow four provider groups. PostgreSQL table lookups share one batch per dependency level. Once the first batch supplies the keys, the equipment type batch and three independent MongoDB lookups can overlap. Compared with batching alone, this saved 11.5% in total and won 63 of 72 cycles. Provider time fell in 70 pairs. Combined savings versus the parent were 17.0%, 18.1% and 17.8% across the three trials. Including warmup, the combined saving was 17.5%.

The SDK still defaults to one provider group. Only opt in when callbacks can run together and do not use the view connection. The [runner](provider_batches.py) stages the setting without changing the [frozen reference](references/Cohesive.cs). It also synchronizes the scorer's concurrent MongoDB observations.

### Driver evidence

The [recorded runs](provider-batches.json) include a separate diagnostic cycle per process after timing. Each cycle touched 23 pages across two moves and five renames. All three trials gave identical counts.

| Per diagnostic cycle | Parent | Batched metadata | Batched metadata and overlap |
|---|---:|---:|---:|
| Npgsql single commands | 67 | 53 | 53 |
| Npgsql batch calls | 69 | 76 | 76 |
| Total Npgsql command and batch calls | 136 | 129 | 129 |
| SQL statements in those calls | 274 | 274 | 274 |
| PostgreSQL top-level calls including transaction control | 288 | 288 | 288 |
| MongoDB finds | 69 | 69 | 69 |
| MongoDB getMore | 0 | 0 | 0 |

Each change combines two commands into one batch. The Npgsql counters observe driver operations before verification and exclude separate transaction control. They do not count network packets. Overlap saves waiting time without changing the number of calls. Page writes were already batched. Persistence still took about 32 ms at the median.

### Reproduction

Run from the materialized-view directory with both SDK revisions in a trusted clone.

```sh
python3.13 twelve/provider_batches.py /tmp/provider-batches "$sdk"
```

All three arms passed the 11 checks and failed the dropped type and move controls at the expected checks. Each of three trials used fresh processes and databases, one verified initial publication per arm, six warmup cycles, 24 measured cycles and one diagnostic cycle. Every six-cycle block covers all six arm orders. The verifier checked the exact write set and document contents outside each timer. In total, nine builds and 1,953 incremental changes passed. The phase boundaries follow the [flat latency investigation](#flat-update-latency-after-direct-row-access). For each arm and trial, sum the seven operation times per cycle, then use cycles 6–29 inclusive for the table. Percentiles use nearest rank. Warm cycles share process state, and only three trials contribute to the tail estimate.

## Flat update latency after direct row access

**Keep direct reads for the allocation savings.** The longer [phase timing run](ordinal-latency.json) found no consistent steady-state slowdown. Across 180 warmed cycle pairs, total elapsed time fell 0.4%. The candidate finished faster in 89 pairs and allocated 3.7% less overall, with savings in every pair. The 95th percentile was slightly higher. This evidence leaves room for small regressions and intermittent stalls.

The [original run](ordinal-comparison.json) had a 1,233 ms gap over twelve flat cycles. A single rename affecting 199 loads in the first cycle took 688 ms versus 128 ms, accounting for 45% of the gap. PostgreSQL recorded 590 versus 86 ms of statement execution during that operation. The four tracking event queries alone took 196 versus 14 ms for the same 398 rows. The [original repeat](ordinal-flat.json) narrowed the twelve-cycle gap to 59 ms.

### What changed during a cycle

The [runner](ordinal_latency.py) used the same verified binding and pinned SDK revisions as the [direct row comparison](#direct-access-to-admitted-page-rows). Each of six fresh process pairs used separate databases on the same PostgreSQL and MongoDB instances. Four pairs started after one publication and two after five, in the order 1, 1, 5, 5, 1, 1. The starting revision switched between pairs and execution order alternated each step. Each arm ran 36 seven-change cycles per pair. The independent verifier checked the exact writes and documents after each operation, outside the timer. All 28 publications and 3,024 changes passed.

| Flat cycles | Pairs | Parent median | Direct median | Change in total time |
|---|---:|---:|---:|---:|
| All cycles | 216 | 143.5 ms | 142.9 ms | +1.1% |
| First 12 after five publications, matching the original schedule | 24 | 143.1 ms | 142.4 ms | +0.2% |
| Warm after one publication | 120 | 146.0 ms | 143.8 ms | −1.3% |
| Warm after five publications | 60 | 138.9 ms | 140.8 ms | +1.6% |
| All warm cycles | 180 | 142.8 ms | 142.5 ms | −0.4% |

Warm summaries use zero-based cycles 6 through 35. The table includes overlapping subsets. Sum the seven operation times for each cycle, then compare totals across the same pairs. Warm p95 by nearest rank rose from 207.4 to 215.7 ms. Warm total time fell 2.7% for the two single-load moves and 0.2% for the five facility renames. The candidate took 2.8% less time when it ran first and 2.1% more when it ran second. Each process pair contributes repeated observations, so the six pairs give limited precision.

| Warm phase | Parent mean per cycle | Direct mean per cycle |
|---|---:|---:|
| Provider reads | 69.84 ms | 69.88 ms |
| Persistence | 32.07 ms | 31.90 ms |
| Reverse lookup | 16.21 ms | 15.93 ms |
| Control and transaction work | 10.38 ms | 10.51 ms |
| Root reads | 9.86 ms | 9.81 ms |
| Projection | 8.39 ms | 8.29 ms |
| Binding | 5.14 ms | 4.95 ms |
| Packing and DTO conversion | 2.09 ms | 2.09 ms |

Binding time fell in all six pairs. Provider reads and persistence accounted for 66% of candidate warm time. After five publications, provider reads accounted for 119 ms of the 134 ms total warm gap. The largest first-cycle spike in the new run was 868 versus 205 ms in pair 1. Provider reads took 458 versus 96 ms and persistence took 133 versus 38 ms. PostgreSQL execution rose by only 17 ms in that cycle. The timers include driver, network and scheduling waits. They cannot identify which caused the spike. PostgreSQL planning, execution, JIT and GC counters overlap the timed phases and should not be added to them. Both revisions recorded 288 top-level PostgreSQL calls per cycle. Calls can share a driver round trip.

Reproduce from the materialized-view directory using a trusted SDK clone with both revisions. The phase timers modify only disposable copies. The archived report retains every cycle, including warmup.

```sh
python3.13 twelve/ordinal_latency.py /tmp/ordinal-latency "$sdk"
```

## Direct access to admitted page rows

**Managed allocations fell another 3.9–4.0% per replacement.** The [paired run](ordinal-comparison.json) compares [186fd716](https://github.com/cohesivesystems/cohesive/commit/186fd716f64f0d31e0d92abdde74b7bbdf38de50) with [09d43c18](https://github.com/cohesivesystems/cohesive/commit/09d43c18f17364e08186902814db19961992dc80) on the same source lookup binding. Complete scalar inputs now use an ObservationValue containing a page reference and a slot offset. Direct property reads resolve the name through the shared layout and index the validated slots. Asking for Fields still creates a dictionary view. Rows skip the identity-based structural validation cache because multiple rows share one page. Full observations and unsupported CLR projections keep their existing paths.

Both SDKs passed all 11 reference checks. Dropping a type change and dropping a move failed at chain and move respectively. The [matched workload](#comparing-the-two-references-at-100k) verified 20 builds and 336 changes. The [flat repeat](ordinal-flat.json) verified another 10 builds and 168 changes in fresh processes and databases using the same binaries and alternating order. Its statement IDs use the first report's SQL dictionary. Each row below shows medians over four replacements or twelve seven-change cycles per revision, excluding initial builds.

| Operation | Before MiB | After MiB | Before time | After time |
|---|---:|---:|---:|---:|
| Flat replacement | 1,513.1 | 1,452.1 | 14.49 s | 19.19 s |
| Flat replacement, repeat | 1,513.3 | 1,453.7 | 14.64 s | 14.87 s |
| Skewed replacement | 1,497.9 | 1,439.4 | 15.10 s | 14.63 s |
| Flat cycle | 15.25 | 14.67 | 219 ms | 275 ms |
| Flat cycle, repeat | 15.25 | 14.69 | 199 ms | 213 ms |
| Skewed cycle | 72.67 | 69.96 | 822 ms | 766 ms |
| Busiest skewed facility rename | 65.20 | 62.75 | 728 ms | 652 ms |

All 12 replacement pairs and 36 cycle pairs allocated less. Summed cycle allocations fell 3.8% flat, 3.7% in the repeat and 3.7% skewed.

**Flat update latency remains a concern.** Summed cycle time rose 42.1% flat and 2.5% on repeat. Only nine of 24 flat cycle pairs finished faster. Summed flat replacement time rose 31.1% in the first run and fell 6.4% in the repeat. The candidate won zero and three replacement pairs respectively. PostgreSQL execution time for flat replacements also varied, rising 14.0% then falling 3.9%. On skewed data, summed replacement time rose 1.1% and cycle time fell 4.9%. The allocation reduction is consistent. These measurements do not establish a latency improvement.

The [separate allocation profile](ordinal-profile.json) verified eight builds and 112 changes. Process counters measured 1,453 versus 742 MiB flat and 1,439 versus 734 MiB skewed. Cohesive allocated 1.96× conventional C# on each distribution, down from 2.04× in the [prior profile](field-profile.json). The 4,451-load facility rename averaged 62.70 versus 31.48 MiB.

No events were lost. Replacement samples were within 0.2% of the process counters. OrdinalObservationFields disappeared from the reported top types. Input binding still accounted for an estimated 289 MiB flat and 230 MiB skewed, led by value arrays and row snapshots. Sampled attribution shifted substantially even for unchanged code such as the MongoDB reader. Use the paired process counters for the size of the savings.

Reproduce the main comparison and profile from the materialized-view directory with both revisions in a trusted SDK clone. The profiler uses the checked-in comparison.

```sh
python3.13 twelve/indexed_sources.py /tmp/ordinal-pairs "$sdk" \
  --baseline 186fd716f64f0d31e0d92abdde74b7bbdf38de50 \
  --candidate 09d43c18f17364e08186902814db19961992dc80
python3.13 twelve/allocations.py /tmp/ordinal-profile "$sdk" --scale ordinal-comparison.json
```

## Packing fields into page storage

**Each 100,000-load replacement saved about 77 MiB of managed allocations.** The [matched comparison](field-comparison.json) used the same application and indexed source lookups on [b88450e3](https://github.com/cohesivesystems/cohesive/commit/b88450e3412f005d3468c81f1e5852b2b2f06f3d) and [186fd716](https://github.com/cohesivesystems/cohesive/commit/186fd716f64f0d31e0d92abdde74b7bbdf38de50). The SDK now writes complete scalar inputs directly into separate ranges of a shared array. Independent collection projections use the same approach for parents and children with up to 16 fields. Wider objects keep dictionary lookup. Each range belongs to one observation for its lifetime, so retaining one row can retain the rest of its chunk. Chunks hold at most 1,024 fields unless a single input exceeds that width.

Both SDKs passed all 11 checks and detected both dropped changes at the expected chain and move checks. The [matched workload](#comparing-the-two-references-at-100k) verified 20 publications and 336 changes. The medians below exclude initial builds. Each SDK ran four replacements and twelve seven-operation cycles per distribution, alternating which SDK went first.

| Operation | Before MiB | After MiB | Before time | After time |
|---|---:|---:|---:|---:|
| Flat replacement | 1,590.7 | 1,513.2 | 15.61 s | 15.60 s |
| Skewed replacement | 1,574.7 | 1,497.9 | 12.45 s | 11.75 s |
| Flat cycle | 16.00 | 15.25 | 140 ms | 142 ms |
| Skewed cycle | 76.36 | 72.69 | 575 ms | 561 ms |
| Busiest skewed rename | 68.53 | 65.20 | 492 ms | 481 ms |

All eight replacements allocated less, saving 4.9% in total on each distribution. All 24 cycles allocated less, saving 4.7% flat and 4.8% skewed. The two single-root moves per cycle together still allocated about 0.325 MiB.

Elapsed time varied. The candidate finished two of four flat replacements faster and all four skewed replacements faster. Summed replacement time fell 1.2% flat and 6.1% skewed. Total cycle time rose 0.7% flat and fell 2.3% skewed. This run supports an allocation reduction across both distributions. With only four pairs and flat replacements ranging from 13.7 to 19.2 seconds, the latency effect is less certain.

The [allocation profile](field-profile.json) independently verified eight builds and 112 changes. Process counters measured 1,513 versus 742 MiB for a flat replacement and 1,498 versus 735 MiB for a skewed replacement. Cohesive now allocates 2.04× conventional C# on both distributions, down from 2.14× in the [previous profile](snapshot-profile.json). Renaming a facility shared by 4,451 loads averaged 65.18 versus 31.49 MiB.

EventPipe lost no events and sampled totals were within 0.2% of replacement counters. Input binding remains the largest sampled SDK category, rising from 362 to 432 MiB flat and 347 to 381 MiB skewed. The field values still need storage. The new arrays hold multiple rows, and allocation ticks attribute an interval to a sampled allocation. Changing array sizes can shift those estimates. Independent collections plus nested assembly fell from 264 to 234 MiB flat and 287 to 262 MiB skewed. Only the combined saving is established by the paired counters. Separate runs with each optimization enabled independently would quantify their individual contributions.

Reproduce from the materialized-view directory with both revisions in a trusted SDK clone. The profiler reads the checked-in comparison.

```sh
python3.13 twelve/indexed_sources.py /tmp/field-pairs "$sdk" \
  --baseline b88450e3412f005d3468c81f1e5852b2b2f06f3d \
  --candidate 186fd716f64f0d31e0d92abdde74b7bbdf38de50
python3.13 twelve/allocations.py /tmp/field-profile "$sdk" --scale field-comparison.json
```

## Reusing validated input snapshots

**Managed allocations fell by 208–211 MiB per 100K replacement.** The [matched run](snapshot-comparison.json) used the same source lookup binding on [4957bb8d](https://github.com/cohesivesystems/cohesive/commit/4957bb8d945543cdc44f35df67062c8ef8f7f1dc) and [b88450e3](https://github.com/cohesivesystems/cohesive/commit/b88450e3412f005d3468c81f1e5852b2b2f06f3d). The new SDK returns validated scalar values directly when callers only consume the value. It keeps the existing wrapper for callers needing the full observation and retains the general validation path for unsupported inputs. Projection now indexes rows in the immutable input snapshot and associates traversal owners by position, instead of allocating a PageRow object per input.

| Median operation | Before MiB | After MiB | Before time | After time |
|---|---:|---:|---:|---:|
| Flat replacement | 1,801.5 | 1,590.8 | 13.48 s | 12.61 s |
| Skewed replacement | 1,781.9 | 1,574.3 | 13.79 s | 12.74 s |
| Flat cycle | 17.98 | 16.00 | 136 ms | 145 ms |
| Skewed cycle | 86.00 | 76.36 | 635 ms | 641 ms |
| Busiest skewed rename | 77.22 | 68.52 | 537 ms | 537 ms |

All eight replacement pairs and all 24 cycle pairs allocated less. Total replacement allocations fell 11.7% flat and 11.6% skewed. Mixed cycles saved 11.0% and 11.2%. One-root moves saved less than 1%. These measurements capture the two code changes together.

**Elapsed time varied.** The candidate finished seven of eight replacements faster and reduced summed replacement time by about 6% on each distribution. It won only four flat and five skewed cycle pairs. Summed cycle time rose 18.8% flat and 2.2% skewed. Two flat cycles took 321 and 390 ms for the candidate versus 134 and 128 ms for the parent.

The [flat repeat](snapshot-flat.json) used the same binaries in fresh processes and databases. It retained all five builds, twelve cycles and the original order per arm. Statement IDs refer to the main report's SQL dictionary. This added 10 builds and 168 verified changes. Replacement allocations again fell 11.7% and cycle allocations fell 11.0%. Total replacement time fell 1.8% and cycle time fell 1.9%. Median cycle time went from 152 to 145 ms. The first run's flat slowdown did not reproduce. These runs establish an allocation reduction, with no consistent incremental latency effect.

### Where the savings appeared

The [new EventPipe profile](snapshot-profile.json) repeated the [previous profile](#allocation-profile-at-100k) on fresh databases. Process counters measured 1,590 versus 742 MiB for a flat replacement and 1,575 versus 734 MiB for a skewed replacement. Cohesive now allocates 2.14× conventional C# on each distribution, down from 2.43×. For a rename affecting 4,451 loads the new mean was 68.50 MiB versus 31.49 MiB.

| Estimated MiB per replacement | Flat before | Flat after | Skewed before | Skewed after |
|---|---:|---:|---:|---:|
| Input binding | 432 | 362 | 402 | 347 |
| Attaching rows to the page | 156 | 39 | 159 | 36 |
| Independent collections and nested assembly | 260 | 264 | 276 | 287 |

The old Observation and PageRow objects no longer appear among the top sampled types for the optimized paths. Input binding remains the largest SDK category. Its field arrays account for about 148–172 MiB per replacement. The new owner arrays account for roughly 31–35 MiB in rooted page execution. The profiler recorded no lost events. For every replacement the sampled total was within 0.2% of the managed allocation counter. Individual stack estimates can shift with inlining and sampling. They cannot establish the exact saving from either change in isolation.

The [benchmark](indexed_sources.py) reran all 11 checks and both dropped-change controls for each SDK. Each passed the reference schedule and failed at the expected chain and move checks. The main comparison verified 20 builds and 336 changes using the [matched 100K workload](#comparing-the-two-references-at-100k). Each arm and distribution has one initial publication, four replacements and twelve seven-operation cycles. The table excludes the initial publications. The [allocation profiler](allocations.py) independently verified eight builds and 112 changes. Trace timings are excluded.

Reproduce from the materialized-view directory with both revisions in a trusted SDK clone. The profiler uses the checked-in verified comparison.

```sh
python3.13 twelve/indexed_sources.py /tmp/snapshots "$sdk" \
  --baseline 4957bb8d945543cdc44f35df67062c8ef8f7f1dc \
  --candidate b88450e3412f005d3468c81f1e5852b2b2f06f3d
python3.13 twelve/allocations.py /tmp/snapshot-profile "$sdk" --scale snapshot-comparison.json
```

## Allocation profile at 100K

**Cohesive allocated 2.43 times as much as conventional C# on each replacement.** Input binding was the largest sampled SDK category. Its largest site was converting each typed input row to a validated observation. The same site was prominent on the busiest skewed facility rename.

| Operation | Conventional MiB | Cohesive MiB | Extra MiB |
|---|---:|---:|---:|
| Flat replacement | 742.32 | 1,801.52 | 1,059.20 |
| Skewed replacement | 734.51 | 1,781.83 | 1,047.32 |
| Flat rename, 200 loads | 1.43 | 3.50 | 2.08 |
| Skewed rename, 4,451 loads | 31.48 | 77.19 | 45.70 |

These are process counter totals per replacement and means of three warmed renames. Differences use unrounded values. The [recorded profile](scale-allocations.json) pairs conventional C# with [SDK 4957bb8d](https://github.com/cohesivesystems/cohesive/commit/4957bb8d945543cdc44f35df67062c8ef8f7f1dc) using the same source lookup binding as the [dependency allocation rerun](#allocations-with-source-lookups).

### Where the bytes went

The table shows selected, disjoint EventPipe stack categories in MiB per operation. Values are estimates. The first three rows break down SDK work, while conventional C# does much of the equivalent work in application code. Removing an SDK category would save only the work its replacement avoids.

| Sampled Cohesive work | Flat replacement | Skewed replacement | Skewed rename |
|---|---:|---:|---:|
| Input binding | 432 | 402 | 14.2 |
| Rooted page execution excluding lookup preparation and independent collections | 273 | 268 | 11.0 |
| Independent collections and nested assembly | 260 | 276 | 15.2 |
| Lookup preparation | 103 | 113 | 5.9 |
| PostgreSQL adapter | 140 | 136 | 5.5 |
| Model conversion and field storage | 114 | 98 | 1.5 |

Within input binding, [scalar admission](https://github.com/cohesivesystems/cohesive/blob/4957bb8d945543cdc44f35df67062c8ef8f7f1dc/src/Cohesive.Relations/Execution/RootedInputAdmission.cs) accounted for 322 MiB flat and 311 MiB skewed. The main sampled types in the binding category were field arrays (153–154 MiB), Observation objects (99–103 MiB) and ordinal field views (59–65 MiB). Method and type totals describe the same samples and overlap.

**First experiment.** Have the [complete projection validator](https://github.com/cohesivesystems/cohesive/blob/4957bb8d945543cdc44f35df67062c8ef8f7f1dc/src/Cohesive/Model/Observation.cs#L182-L197) return the validated value directly where [binding](https://github.com/cohesivesystems/cohesive/blob/4957bb8d945543cdc44f35df67062c8ef8f7f1dc/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs#L216-L245) immediately extracts it from an Observation. Preserve scalar guards, detailed diagnostics, immutable field ownership and fallback for unsupported rows. This targets the wrapper alone. The estimated wrapper bytes are not a measured saving.

A second candidate is [attaching admitted rows to the page](https://github.com/cohesivesystems/cohesive/blob/4957bb8d945543cdc44f35df67062c8ef8f7f1dc/src/Cohesive.Relations/Authoring/RootedPage.cs#L239-L251), which accounted for 156–159 MiB per replacement. Test reusing snapshot storage or pre-sizing row buffers separately. Preserve owner propagation, coverage checks and canonical evaluation fallback.

Driver costs alone explain little of the overall difference. Npgsql's sampled costs were 97–102 MiB higher per replacement for Cohesive. MongoDB costs were 7 MiB higher on flat demand and 18 MiB lower on skewed demand. Conventional reference code itself accounted for 322–384 MiB versus 3–4 MiB in the Cohesive reference. The complete category breakdown is in the recorded profile.

### Profile method

The [profiler](allocations.py) reused the independent 100K verifier on fresh stores. One process per arm and distribution ran an initial publication, one replacement and four seven-change cycles. Conventional ran first for flat demand and second for skewed demand. Only the replacement and the busiest rename in cycles two through four were marked. This excludes initial setup, source mutations and document verification. All eight builds and 112 changes were verified.

The [analyzer](allocations/Program.cs) attributes each allocation tick to the first recognized frame from the allocating leaf outward. The triggering type receives the entire interval, so individual type and method estimates can vary with sampling and inlining. No events were lost. Sampled totals were within 0.2% of counters for each replacement and within 0.4% for each set of three renames. Flat renames had only 41 conventional and 102 SDK ticks combined across their three windows per arm, too few for detailed attribution. These are managed allocation volumes. The trace does not measure retained memory or establish a timing improvement.

Reproduce from the materialized-view directory with a trusted SDK clone containing the pinned commit.

```sh
python3.13 twelve/allocations.py /tmp/load-search-scale-profile "$sdk" --scale
```

## Allocations with source lookups

**The SDK allocated about 110–111 MiB less per 100,000-load replacement (5.8%).** It allocated 5.6–5.8% less per mixed cycle. A flat repeat reproduced the allocation savings but reversed the rebuild timing result. These measurements support lower allocation volume. They do not establish a consistent speedup.

The [paired run](source-allocations.json) compares [2a5dbb0d](https://github.com/cohesivesystems/cohesive/commit/2a5dbb0dc7247e0d0678fcffe60b700263e96e1f) with [4957bb8d](https://github.com/cohesivesystems/cohesive/commit/4957bb8d945543cdc44f35df67062c8ef8f7f1dc). Both use the same source lookup binding from the [earlier comparison](#published-sdk-source-lookups). The adapter used to build a dependency set for the entire page even when no route would store it. It now uses the existing request owners to count distinct root, input and lookup key combinations. Only stored routes produce dependency records. The page limit still includes repeated references once per distinct owner, even when the target is absent. Public page reads still return all dependencies.

Each row shows medians per operation, with four replacements or 12 cycles per arm and distribution. Allocations are in MiB. Cycle time sums seven verified changes.

| Operation | Before, MiB | After, MiB | Before | After |
|---|---:|---:|---:|---:|
| Flat replacement | 1,913.0 | 1,801.6 | 12.74 s | 11.65 s |
| Skewed replacement | 1,891.9 | 1,782.0 | 13.91 s | 12.49 s |
| Flat cycle | 19.06 | 17.99 | 165 ms | 163 ms |
| Skewed cycle | 91.27 | 86.00 | 735 ms | 642 ms |
| Busiest skewed rename | 81.95 | 77.21 | 633 ms | 545 ms |

Across the four replacements, summed elapsed time fell 8.2% on flat data and 8.8% on skewed data. The candidate won all eight pairs. It allocated less on all 24 cycles and finished faster on 10 of 12 skewed cycles. Single-root moves saved less than 1% in managed bytes.

**Flat cycle timing was unstable.** The candidate won five of 12 pairs. Its total time rose from 2.26 to 3.84 s. At steps 10 and 11 the candidate took 1,665 and 536 ms with 42 and 39 ms of PostgreSQL execution. The parent also slowed at step 10 to 398 ms. The measurements cannot identify the cause. All observations are included.

A [flat-only repeat](source-allocations-flat.json) reused the compiled binaries in new processes with fresh databases on the same image versions. It kept the original flat order, five generations, 12 cycles and all document checks. Its statement IDs refer to the first run's SQL dictionary. This adds 10 builds and 168 changes. Replacement allocations again fell 5.8% (median 1,913.3 to 1,802.0 MiB), while summed replacement time rose 8.0% (49.26 to 53.19 s). The two long stalls did not recur. Median cycle time went from 184 to 177 ms, with a maximum of 217 ms for the candidate. Cycle allocations fell 5.6%.

Both SDKs passed all 11 checks. Suppressing type and shipment move deliveries failed at the expected chain and move checks. The [runner](indexed_sources.py) alternated isolated processes on the same servers and verified 20 builds and 336 changes using the [100K schedule](#comparing-the-two-references-at-100k). Neither arm issued dependency SQL during measurement. The allocation counter measures managed bytes allocated during each operation. It does not measure peak memory or retained heap size.

Reproduce from the materialized-view directory with both commits in a trusted SDK clone.

```sh
python3.13 twelve/indexed_sources.py /tmp/source-allocations "$sdk" --candidate 4957bb8d945543cdc44f35df67062c8ef8f7f1dc
```

## Published SDK source lookups

The [matched run](indexed-sources.json) uses [SDK 2a5dbb0d](https://github.com/cohesivesystems/cohesive/commit/2a5dbb0dc7247e0d0678fcffe60b700263e96e1f) in both arms. The [runner](indexed_sources.py) changes only the application binding between arms. It builds the adapter directly from the archived commit, with no SDK edits. Both arms enable grouped storage. The source arm adds one call before opening the view.

```csharp
.GroupDependenciesByRoot()
.UseSourceLookups()
.Open(name, Plan, d => d.Id, operators);
```

Use `.UseSourceLookup<Facility>()` to select only facility changes. The SDK retains stored memberships for unselected and unsupported paths, including paths through custom intermediate readers. Inspect `view.SourceLookupInputs` to see the effective input IDs. The application must provide suitable indexes. A change to the effective lookup strategy requires a new generation.

**Choose the owner semantics first.** A facility arriving before a stop move can refresh the new load while the old load still contains the stop. Source routing requires reliable delivery of both images of the move. See the [delayed owner experiment](#when-a-move-or-delete-arrives-late) and [SDK contract](https://github.com/cohesivesystems/cohesive/blob/2a5dbb0dc7247e0d0678fcffe60b700263e96e1f/eng/examples/load-search/README.md#optional-source-lookups).

**Source lookup finished faster in all eight replacement pairs and all 24 cycle pairs.** Summed replacement times fell 36.8% on flat demand and 44.8% on skewed demand. Summed cycle times fell 20.6% and 24.2%. The table shows medians except for the single initial publication per arm and distribution.

| Measurement | Flat grouped | Flat source | Skewed grouped | Skewed source |
|---|---:|---:|---:|---:|
| Initial build (s) | 31.43 | 16.06 | 18.53 | 11.84 |
| Replacement (s) | 25.09 | 15.68 | 20.26 | 11.36 |
| Replacement statement WAL (MiB) | 1,091 | 135 | 1,067 | 168 |
| Replacement managed allocation (MiB) | 1,948 | 1,913 | 1,927 | 1,892 |
| Seven-change cycle (ms) | 197 | 155 | 693 | 529 |
| Busiest rename (ms) | 37.1 | 30.9 | 597 | 450 |
| Reverse SQL within busiest rename (ms) | 1.22 | 0.34 | 53.83 | 5.19 |

The source arm issued no dependency statements in the measured operations. Summed replacement WAL fell 87.7% and 84.8%. The busiest skewed rename still wrote 4,451 documents across 90 pages with an additional empty lookup. Its median statement WAL stayed at 4.29 MiB. That revision still built the full dependency set in memory. Managed allocation decreased about 1.8% on replacements and 2% on cycles.

Both settings passed all 11 checks. The dropped type and move deliveries failed at chain and move respectively in both arms. The [same alternating 100K histories](#comparing-the-two-references-at-100k) verified all 20 builds and 336 changes. Each distribution has one initial build, four replacements and 12 seven-operation cycles per arm. Timings exclude fixture edits and verification. These sequential measurements do not establish concurrent throughput. The benchmark exercises the full opt-in. PostgreSQL conformance tests separately cover mixed routes and a writer active during rebuild.

Reproduce from the materialized-view directory using a trusted clone with the pinned commit.

```sh
python3.13 twelve/indexed_sources.py /tmp/indexed-sources "$sdk"
```

## Deriving reverse lookups from source indexes

**Source lookups reduced rebuild time and sped up the busiest rename after tuning the query.** They also changed which documents get refreshed when source changes arrive out of order. Keep this strategy experimental until the delivery contract is explicit.

The [experimental compiler](SourceRoutes.cs) walks each traversal back through its parent binding and uses the table and lookup column registered by the application. It stops on the referencing side of the final edge. This matters when the target is missing, inserted late or deleted. MongoDB hosts three leaf inputs, but their referencing rows are all in PostgreSQL. No additional index or application query was needed on the [existing schema](scorer/Schema.cs).

| Changed input | How to find current loads |
|---|---|
| Stop, Shipment, TrackingEvent, DispatchNote | Look up the old and new load IDs from the change images against the load primary key. |
| Carrier, Customer, Equipment | Use the corresponding foreign-key column on loads, indexed with load ID. |
| Facility | Use the stops index on facility ID and load ID. Join to existing loads and deduplicate multiple matching stops. |
| EquipmentType | Find equipment by type ID and join to loads by equipment ID. |
| Profile, Preferences | Join through existing carriers or customers to loads. The intermediate row must exist. |

The generated SQL pages distinct root IDs in C order using a cursor and a limit. Backfill still computes page dependencies in memory and enforces the same limits. The [runner](source_routes.py) modifies only a disposable SDK archive. It skips dependency persistence and post-publication analysis for the entire view, while retaining document writes, checkpoints and publication. The existing grouped SDK is the control. This experiment isolates the combined effect of these changes. It does not provide a production planner or change the SDK default.

### Performance at 100,000 loads

The source prototype won every replacement pair. Summed replacement time fell 40.8% on flat data and 45.0% on skewed data. Statement WAL fell 88.4% and 85.3% respectively. Managed allocation dropped only 1.8% on each distribution.

| Median per operation | Grouped, flat | Source, flat | Grouped, skewed | Source, skewed |
|---|---:|---:|---:|---:|
| Replacement (s) | 25.67 | 15.81 | 22.45 | 12.28 |
| Replacement WAL (MiB) | 1,123 | 133 | 1,060 | 168 |
| Replacement managed allocation (MiB) | 1,949 | 1,913 | 1,927 | 1,892 |
| Seven-change cycle (ms) | 229 | 203 | 762 | 1,285 |
| Busiest rename (ms) | 40 | 36 | 670 | 1,186 |

The first generated query lost every skewed cycle. For a single busy facility it bound a one-element array and put the cursor on loads alone. PostgreSQL scanned stops in load order and discarded other facilities. The [query diagnostic](SourcePages.sql) replayed all 91 pages against a fresh skewed fixture, rotating six variants through six positions. Each returned the same ordered 4,451 IDs including a final empty page. Times include dynamic planning and array capture. The buffer column counts shared hits for a separate EXPLAIN ANALYZE at cursor 050000.

| Cursor predicate | Key predicate | Median full traversal (ms) | Middle page buffer hits |
|---|---|---:|---:|
| Load ID | Array | 870 | 102,505 |
| Load ID | Equality | 33 | 381 |
| Stop owner ID | Array | 213 | 2,756 |
| Stop owner ID | Equality | 188 | 550 |
| Both | Array | 36 | 2,232 |
| Both | Equality | 18 | 26 |

With equality and both cursors the merge join can seek into both the load primary key and the stops index on facility and load. Filtering on just one side can leave the other reading from the beginning on every page.

The [end-to-end follow-up](source_seek.py) used scalar equality for one key and applied the cursor to both IDs on inverse joins. It repeated qualification and both controls, then alternated 12 skewed cycles per arm after one initial publication per arm. The optimized version won all 12 pairs. [Raw results](source-seek.json) cover another 168 verified changes.

| Median, skewed | Grouped | Optimized source |
|---|---:|---:|
| Seven-change cycle | 676 ms | 501 ms |
| Busiest rename | 597 ms | 424 ms |
| Reverse SQL execution within that rename | 46.6 ms | 11.0 ms |
| Managed allocation per cycle | 93.2 MiB | 91.3 MiB |

Compare within each run. The follow-up used a fresh database and one generation, while the original paired workload used five generations. The follow-up measures the tuned source strategy against grouped storage. It cannot attribute the whole elapsed difference to the SQL change alone.

### When a move or delete arrives late

The [delayed delivery check](DelayedOwner.cs) first published stop a on load A, then moved it to Z or deleted it. The facility appeared before the stop event was delivered. Grouped storage refreshed A, the owner in the published view. Source lookup refreshed Z after the move and no load after the delete. Until the stop event arrived, the source prototype showed the stop on **both A and Z** after the move and still showed it on A after deletion. Both versions converged after the stop event, including a full check of the published documents.

**Keep grouped storage as the default.** Source-derived invalidation is a candidate for explicit opt-in where consumers accept eventual convergence and reliably deliver every root and intermediate change with old and new owner keys. If the owner event is lost, current source rows alone cannot reconstruct the old owner. Applications requiring the published owner set need persisted dependencies or equivalent history. A production implementation should also fall back for opaque intermediate readers, unsupported field mappings or missing indexes and version the strategy with the generation so a writer cannot read an empty dependency store. The experiment assumes the fixture's simple string IDs, compatible collations and one intermediate table at most. Concurrent change delivery during rebuilds, switching strategies and mixed persisted and derived routes remain untested.

### Reproduction

The same [reference workload](#comparing-the-two-references-at-100k) alternates the two builds of SDK 7db37a74. Each has its own databases. The first development attempt hit the scorer's refresh bounds check because it classified an array in the first parameter position as a root read. Binding the cursor first and the lookup array second let the unchanged scorer observe the paged query. All 11 checks then passed, and dropping a type or shipment move delivery failed at chain or move respectively. The [measurements](source-routes.json) cover 20 verified builds and 336 changes. The [delayed delivery and query plans](delayed-owner.json) use separate fixtures.

Run from the materialized-view directory with a trusted SDK clone and fresh output paths.

```sh
python3.13 twelve/source_routes.py /tmp/routes "$sdk"
python3.13 twelve/delayed_owner.py /tmp/delayed /tmp/routes
python3.13 twelve/source_seek.py /tmp/seek "$sdk"
```

## Comparing the two references at 100K

**Conventional C# finished all eight replacement rebuilds faster.** Across four replacements per distribution, Cohesive took 36% longer with flat demand and 70% longer with skewed demand. Incremental performance was closer. The busiest skewed rename accounted for 637 ms of the 799 ms cumulative gap over 12 cycles.

The [conventional reference](references/Conventional.cs) joins SQL lookups on read and finds a facility's owners through the indexed stops table. For a stop move it already knows the owner from the change. The [Cohesive reference](references/Cohesive.cs) uses [SDK 7db37a74](https://github.com/cohesivesystems/cohesive/commit/7db37a747197dc4debd16597be0543b98386d29a) with grouped dependencies. It writes a sorted dependency array per root and maintains a GIN index for reverse lookup. Both produce the same document contract. The benchmark measures the cost of these particular implementations. The conventional reference does not implement the SDK's concurrent rebuild and change replay protocol.

### Rebuilds

Each pair lists conventional C# first and Cohesive second. Replacement figures are medians of four observations. The percentages above use summed elapsed time.

| Distribution | Initial (s) | Replacement (s) | Replacement managed allocations (MiB) | Replacement WAL (MiB) |
|---|---:|---:|---:|---:|
| Flat | 19.10 / 21.67 | 17.85 / 24.98 | 742 / 1,949 | 162 / 1,062 |
| Skewed | 12.17 / 17.32 | 11.78 / 20.62 | 735 / 1,927 | 165 / 1,069 |

Cohesive allocated about 2.6 times as many managed bytes on both distributions. Compare within each distribution because the skewed run followed the flat run on the same host.

### Sustained changes

Pairs again list conventional C# first. Each row covers 12 cycles. The individual operation medians pool 24 moves, 48 smaller renames and 12 busiest renames per implementation. Cycle time sums the seven measured operations before taking the median.

| Distribution | Move (ms) | Smaller rename (ms) | Busiest rename (ms) | Cycle (ms) | All cycles (s) | Median allocated per cycle (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| Flat | 5.31 / 5.84 | 32.10 / 32.30 | 34.94 / 37.63 | 176 / 185 | 2.96 / 2.30 | 7.49 / 19.46 |
| Skewed | 5.39 / 5.42 | 19.67 / 20.65 | 569 / 636 | 668 / 745 | 8.27 / 9.07 | 35.23 / 93.20 |

Three conventional flat cycles took 408–505 ms with only 44–49 ms of PostgreSQL execution. Those observations reverse the ordering between median and total time. The counters cannot explain the stalls. Cohesive finished first in seven flat cycles and three skewed cycles.

### Database costs

The largest measured rebuild cost specific to Cohesive was writing dependencies. The median replacement spent 6.30 s on this statement with flat demand and 5.67 s with skewed demand, generating 767 and 775 MiB of write-ahead log (WAL). Retiring the previous generation took another 1.11 and 0.87 s respectively, compared with 0.10 and 0.07 s for conventional C#. These are individual PostgreSQL execution medians. Server work can overlap client work, so the differences cannot be added to predict wall time.

For a skewed rename affecting 4,451 loads, both references issued 91 paged owner queries including the final empty page. Median PostgreSQL execution across those queries was 4.4 ms for the conventional join and 52.3 ms for the grouped index. Cohesive spent another 42.3 ms checking dependency arrays even though the rename generated zero dependency WAL. Across all skewed cycles, document statements accounted for 88.85 of Cohesive's 89.79 MiB of WAL and 64.66 of the conventional 64.66 MiB (rounded).

The next comparison should isolate dependency writes during rebuilds and test whether a name-only change can safely skip membership checks. A fast path would need to preserve moves and any concurrent changes to related inputs.

### Method

The [runner](reference_scale.py) reuses the [seeded fixture](Scale.cs), [move and rename schedule](ScaleCycles.cs) and [alternating process barriers](scale_cycles.py). The synthetic distributions, key pools and child counts match the [scale study](#scale-and-key-sharing). The two processes run one at a time on separate databases on the same PostgreSQL and MongoDB servers. The starting position alternates each step and reverses for skewed demand. Both use 50-root pages, normal .NET tiering and automatic database maintenance. The runner uses the qualified SDK source without phase instrumentation. The C# application references are unchanged except for the previously qualified grouped-storage opt-in on Cohesive.

Each process makes one initial publication, then four replacements and 12 cycles against the last generation. Each cycle moves a stop, renames the old and new facilities, moves the stop back, renames both facilities again and renames the busiest facility. This writes 1,002 documents per flat cycle and 4,937 per skewed cycle. The verifier checks every rebuilt document, the exact set of writes and the contents of each refreshed document after every operation. Timing excludes source mutations and verification. The [raw results](reference-scale.json) include elapsed time, managed bytes allocated during each operation and PostgreSQL statement counters.

These are sequential operations on a shared host, with one process per implementation per distribution. They do not establish concurrent throughput or production latency. Allocation totals measure managed allocation volume. Peak memory was not measured. PostgreSQL WAL totals sum observed top-level statements including trigger work. They exclude source mutations, commit records and background work.

Reproduce from the materialized-view directory with a trusted SDK clone containing the pinned revision.

```sh
python3.13 twelve/reference_scale.py /tmp/load-search-references "$sdk"
```

## Interleaved rebuilds and sustained updates

**The earlier 6.6–10.1% rebuild penalty did not recur consistently.** The candidate averaged 0.5% faster on flat replacements and 4.1% slower on skewed replacements. The strongest sustained result was lower dependency WAL. Across the same 168 changes per SDK, it fell from 59.27 to 0.83 MiB. Client cycle times varied much more than the database counters.

We compared [parent 2b6b6696](https://github.com/cohesivesystems/cohesive/commit/2b6b6696488c655adba93a7ed1782a7b8065c789) with [candidate 7db37a74](https://github.com/cohesivesystems/cohesive/commit/7db37a747197dc4debd16597be0543b98386d29a) on the same [100,000-load distributions](#scale-and-key-sharing) with 50-root pages. The [runner](scale_cycles.py) kept two processes on separate databases on the same local servers. One process ran at a time, alternating first position across steps and reversing the starting order for skewed demand. Both used normal tiering and automatic maintenance. [Raw measurements](scale-cycles.json) include client phases, server counters and the schedule.

### Rebuilds

Each process made one initial publication and four consecutive replacements. This separates rebuilds from the subsequent update workload. The [prior comparison](#publication-statistics-and-unchanged-dependency-arrays) used separate servers and interspersed three renames per generation. These runs add phase timers to disposable SDK copies, so compare within each experiment.

| Distribution | First build, parent | First build, candidate | Mean replacement, parent | Mean replacement, candidate | Faster candidate replacements |
|---|---:|---:|---:|---:|---:|
| Flat | 20.97 s | 20.22 s | 20.35 s | 20.26 s | 2/4 |
| Skewed | 20.37 s | 19.55 s | 26.19 s | 27.25 s | 2/4 |

Mean replacement seconds by client phase. Persistence covers write batches, page commits and disposal. Statistics covers the entire post-publication call, including any wait. Other time includes root scans, lifecycle operations, binding, projection and preparing writes.

| Distribution and SDK | Providers | Persistence | Retirement | Statistics | Other |
|---|---:|---:|---:|---:|---:|
| Flat parent | 5.58 | 11.47 | 0.83 | — | 2.47 |
| Flat candidate | 5.18 | 11.28 | 0.85 | 0.18 | 2.78 |
| Skewed parent | 8.14 | 14.12 | 0.97 | — | 2.95 |
| Skewed candidate | 8.11 | 14.75 | 1.00 | 0.40 | 2.99 |

Statistics refresh took a median 151 ms across eight replacements, ranging from 116 to 1,148 ms. For skewed demand it accounted for 0.40 s of the 1.06 s mean gap. The persistence phase added 0.63 s. The prefilter runs only on changes and replay. These scans had no concurrent changes, so they used the existing dependency insertion path.

The third skewed replacement took 7.54 s longer on the candidate. Provider reads added 2.75 s, persistence added 2.89 s and statistics added 1.15 s. In the fourth pair the candidate finished 4.46 s sooner, including 3.15 s less provider time. The flat runs also showed variation in unchanged code, including an extra 0.23 s on average projecting documents on the candidate. This experiment measures the direct cost of analysis. It cannot attribute the other differences to a specific SDK change or explain the exact timing of the earlier run.

### Sustained changes

Each [cycle](ScaleCycles.cs) moves one stop from the least-used origin to a middle-ranked origin and renames both facilities. It moves the stop back, renames both again, then renames the busiest origin. The moved load rotates within the original set. The verifier checks the exact write set and every rewritten document after each operation. Moves change the dependency array. Renames change documents while leaving memberships unchanged.

The flat cycle refreshes 1,002 documents, including two single-load moves. The skewed cycle refreshes 4,937, including the 4,451-owner rename. Each process runs 12 cycles against its fifth published generation. Cycle time sums the seven SDK operations. It excludes source mutations, statistics collection and verification. These are sequential service times with verification gaps. They do not measure concurrent throughput.

| Distribution | Parent median | Candidate median | Faster candidate cycles | Total time, parent | Total time, candidate |
|---|---:|---:|---:|---:|---:|
| Flat | 167.27 ms | 163.55 ms | 7/12 | 2.047 s | 1.960 s |
| Skewed | 941.66 ms | 877.82 ms | 6/12 | 11.503 s | 11.244 s |

Total client time fell 4.2% on flat demand and 2.3% on skewed demand. For skewed demand the candidate saved 0.58 s in the first six cycles and lost 0.32 s in the last six. The 4,451-owner rename alone had median client times of 812 and 778 ms. Its reverse lookup and dependency upsert execution times both improved in all 12 pairs. Reverse medians fell from 91.5 to 53.6 ms and dependency upserts from 65.9 to 45.5 ms. Additional provider time across the full skewed workload offset part of those server savings.

### Write volume and interpretation

Statement WAL totals in MiB across the 12 cycles per distribution. These exclude source mutations, transaction records and other database work.

| Distribution | Parent dependencies | Candidate dependencies | Parent documents | Candidate documents |
|---|---:|---:|---:|---:|
| Flat | 5.56 | 0.47 | 18.04 | 17.18 |
| Skewed | 53.71 | 0.36 | 85.99 | 92.87 |

All 120 candidate renames produced zero dependency WAL. All 48 candidate moves changed one dependency row each. Document writes remained necessary. Checkpoint timing affects image volume, so the 98.6% reduction applies to dependency statements in this run.

**Keep the prefilter.** It preserved actual membership changes and consistently reduced work for renames. Statistics maintenance has a visible cost. On skewed demand one average replacement cost an extra 1.06 s, more than the 0.26 s saved across 12 cycles. The observed variability makes a precise break-even estimate unreliable. These histories use one process per SDK per distribution and no concurrent writers. They do not establish a general latency improvement or measure contention on a shared dependency table.

Reproduce from the materialized-view directory with a trusted SDK clone containing both pinned revisions.

```sh
python3.13 twelve/scale_cycles.py /tmp/load-search-cycles "$sdk"
```

## Publication statistics and unchanged dependency arrays

**The 4,451-owner rename took 20.2% less time, and unchanged dependency upserts produced zero WAL in all 18 candidate renames.** The rebuild tradeoff matters. The two replacement rebuilds per distribution averaged 6.6–10.1% longer with the changes. The statistics statement accounts for only part of that difference.

[SDK 7db37a74](https://github.com/cohesivesystems/cohesive/commit/7db37a747197dc4debd16597be0543b98386d29a) adds two changes to grouped storage relative to [2b6b6696](https://github.com/cohesivesystems/cohesive/commit/2b6b6696488c655adba93a7ed1782a7b8065c789).

- The operator runs `ANALYZE` on the shared dependency table after publication commits and releases the write gate. Backfill awaits the attempt with a two-second limit per lock acquisition or a shorter existing lock timeout. This does not cap the execution time of the analysis itself. Permissions or contention may prevent statistics refresh. Statistics apply to every view sharing the table.
- Live changes and replay compare each incoming array with the existing row by generation and root. Identical arrays bypass the conflict path and its tuple locks. Missing rows and changed arrays still reach the upsert. The initial scan skips the extra read.

### Results at 100,000 loads

| Distribution | First rebuild, parent | First rebuild, candidate | Replacement mean, parent | Replacement mean, candidate |
|---|---:|---:|---:|---:|
| Flat | 23.10 s | 26.26 s | 23.19 s | 25.52 s |
| Skewed | 22.74 s | 24.54 s | 23.17 s | 24.69 s |

All six candidate publications had the current generation in the statistics snapshot. None of the six parent snapshots did. The median analysis statement took 161 ms, with five at 126–216 ms and one at 1,165 ms. The replacement means include that cost. The largest statement time was on the final skewed rebuild. The measurements do not isolate lock wait time.

| Origin | Owners | Parent client ms | Candidate client ms | Parent reverse ms | Candidate reverse ms |
|---|---:|---:|---:|---:|---:|
| Flat, all three keys | 200 | 53.48 | 52.38 | 10.12 | 1.83 |
| Skewed, least used | 100 | 30.93 | 23.16 | 6.14 | 0.68 |
| Skewed, middle | 142 | 40.54 | 40.56 | 7.35 | 1.09 |
| Skewed, busiest | 4,451 | 1,001.63 | 799.51 | 313.69 | 60.29 |

Values are medians of nine flat changes or three per skewed key. Reverse time is the sum of PostgreSQL reverse queries per change, inside the client timer. The three busiest candidate changes took 801, 695 and 800 ms, compared with 1,002, 1,142 and 1,002 ms on the parent. Small changes showed mixed client latency despite lower reverse times.

### Write-ahead logging

Across the 18 renames per build, dependency upserts generated 81.44 MiB on the parent and zero bytes on the candidate. This is the statement-level WAL counter for unchanged arrays. The documents still changed. Document upserts generated 107.18 MiB on the parent and 108.28 MiB on the candidate. Checkpoint timing affects image volume, and these counters exclude other statements and transaction records.

### Why the operator waits briefly

The [first implementation](https://github.com/cohesivesystems/cohesive/commit/4a80306fa11b8546fab80d0a1e7fdcb8a9d7a47a) used `SKIP_LOCKED`. It passed [qualification](refresh-skip-qualification.json), but the [initial run](refresh-skip-scale.json) caught a missed refresh on the third flat publication. The statement returned in 0.07 ms and the new UUID was absent from the most-common-values statistics. Reverse lookup for three 200-owner keys took 43–53 ms each. A completed statement alone cannot verify the statistics are current. The first run overlapped other development builds and is retained for this diagnostic, outside the final comparison.

### Verification and reproduction

Both SDKs passed all eleven [qualification checks](refresh-qualification.json) and detected both seeded omissions. The [comparison runner](refresh_scale.py) used fresh local PostgreSQL and MongoDB servers for each SDK and distribution. It ran the parent first for flat and the candidate first for skew. Each process ran three rebuilds and nine verified renames using the [same inputs and 50-root pages](#scale-and-key-sharing). The [raw samples](refresh-scale.json) include statement counters, timings and an extra check of the published scope in PostgreSQL's most-common-values statistics outside the timer.

These are two combined changes. The paired histories cannot isolate the latency contribution of each change. One process per arm and two replacement rebuilds per process limit timing precision. The workload uses one view with no competing writers. The cost of analyzing a larger shared table remains unmeasured.

Use a trusted SDK checkout and fresh output paths from the materialized-view directory.

```sh
python3.13 twelve/compare.py /tmp/refresh-qualification "$sdk" 7db37a747197dc4debd16597be0543b98386d29a --baseline 2b6b6696488c655adba93a7ed1782a7b8065c789 --diagnose --grouped --grouped-baseline
python3.13 twelve/refresh_scale.py /tmp/refresh-scale /tmp/refresh-qualification
```

## Reverse plans and unchanged membership WAL

**Statistics affected the two keys in opposite ways.** The 200-owner lookup slowed when PostgreSQL scanned nearly the entire primary key. The 4,451-owner lookup slowed when it repeatedly intersected primary-key and GIN bitmaps. Current statistics let the planner choose different paths for each. Separately, unchanged memberships still generated WAL because the conflict check locked each matching tuple.

The [runner](lookup_probe.py) repeated the [100,000-load histories](#scale-and-key-sharing) using the same SDK and inputs. The [session probe](LookupProbe.cs) collected actual `auto_explain` plans through PostgreSQL notices only during live renames. It enabled execution, buffer and WAL counters with per-node timing off. The [report](lookup-probe.json) retains each cursor page's duration, access paths and buffer counters, representative plans, and WAL for the dependency heap from `pg_walinspect`. Instrumentation adds work, so these are diagnostic runs.

After three generations, each database repeated one selected change, ran `ANALYZE cohesive_root_dependencies`, repeated the change, forced a checkpoint in the disposable instance and repeated the change twice more. The selected keys were flat `o0` (200 owners) and skewed `o0` (4,451 owners). Every rename changed an actual facility name. The verifier checked exact writes and each resulting document, including the four extra controls per database.

### Reverse lookup

Numbers sum all queries for one rename, including the terminal empty page. Each query's root plan node supplies buffer counts, so a block accessed on multiple pages counts multiple times. Reads are shared-buffer misses and can hit the operating system cache.

| Key | Generation or control | Reverse ms | Hits | Reads | Access paths |
|---|---|---:|---:|---:|---|
| Flat | 1 | 10.52 | 1,266 | 554 | 5 intersections |
| Flat | 2 | 10.56 | 1,749 | 1,090 | 5 intersections |
| Flat | 3 | 11.18 | 1,741 | 1,093 | 5 intersections |
| Flat | Repeat | 9.93 | 2,834 | 0 | 5 intersections |
| Flat | After analysis | 1.67 | 1,429 | 200 | 4 GIN, 1 intersection |
| Skewed | 1 | 63.89 | 5,199 | 15,953 | 86 primary, 5 intersections |
| Skewed | 2 | 77.23 | 13,606 | 13,293 | 68 primary, 23 intersections |
| Skewed | 3 | 46.13 | 465 | 17,435 | 91 primary |
| Skewed | Repeat | 50.53 | 347 | 17,553 | 91 primary |
| Skewed | After analysis | 53.68 | 1,468 | 16,463 | 85 primary, 6 intersections |

The flat history did not reproduce the previous jump from 1.85 to 43.17 ms. In this run PostgreSQL intersected a primary-key bitmap with a GIN bitmap on every page before manual analysis. In generation three the first page estimated 6,250 primary-key entries and actually read 100,000. Even the middle page read 54,632. After analysis four of five queries used the GIN bitmap alone. The terminal query still intersected both. The warm repeat fell from 9.93 to 1.67 ms despite 200 buffer reads after analysis.

For the busy origin the ordered primary-key scan can stop at 50 matches and resume at the last root. In generation three it rejected 95,554 rows across all 91 queries to return 4,451 matches. After analysis, the first scan estimated 4,598 matches instead of one, but the overall time barely changed. A better estimate alone does not guarantee a faster plan.

### Controlling statistics history

The original scale benchmark recorded one automatic vacuum by the first flat publication and none in the skewed history. This diagnostic's maintenance timing differed. To isolate planner state, the [second runner](lookup_statistics.py) disabled automatic maintenance on the disposable dependency table only. It analyzed the flat table after generation one, then deliberately left those statistics unchanged. It left the skewed table unanalyzed. Both received the same final controls as the first run. The [controlled results](lookup-statistics.json) reproduce a mechanism for the earlier slowdown. The original run did not preserve its plans.

| Statistics history | Generation 1 ms | Generation 2 ms | Generation 3 ms | Repeat ms | After analysis ms |
|---|---:|---:|---:|---:|---:|
| Flat, analyzed after first publication | 0.97 | 45.49 | 44.22 | 39.54 | 1.97 |
| Skewed, no manual analysis until final controls | 350.37 | 308.56 | 328.29 | 301.95 | 52.58 |

The flat key's owners stayed fixed, but every publication introduced a new scope UUID. With statistics describing the old scope, PostgreSQL estimated one matching row on the first primary-key scan. Across five queries it filtered out 99,800 of 100,000 rows in generation two and again in generation three. The first, middle and terminal queries in generation three read 3,845, 4,848 and 40 shared blocks respectively. The repeat used 17,154 reads and 416 hits. With current statistics it used 404 reads and 2,026 hits, with four GIN-only bitmap queries and one intersection.

The skewed key used both bitmaps on all 91 queries before analysis. In generation three the first, middle and terminal primary-key bitmaps included 100,000, 49,868 and 5 entries. The GIN bitmap returned 13,353 entries on each of those queries, including earlier generations. Rebuilding both bitmaps repeatedly was expensive even with cached data. The repeat used 220,555 hits and 74 reads. After analysis 84 queries used ordered primary-key scans and seven used both bitmaps. Accesses fell to 4,433 hits and 13,693 reads. These controls changed the timing and access paths within one database per distribution. They do not measure the cost of running analysis on each publication.

### Why unchanged keys generate WAL

The SQL uses `ON CONFLICT DO UPDATE … WHERE stored.keys IS DISTINCT FROM excluded.keys`. All conflicts failed the update predicate. PostgreSQL had already locked each conflicting heap tuple. The plans count the rejected updates, and the WAL inspection independently counts one heap `LOCK` record per owner. The lock records can include full page images after a checkpoint. Concurrent maintenance can also emit records for this relation, so image totals below count only heap locks. The dependency statement counters exclude document writes.

| Key | Control | Locks | Full page images | Image bytes | Dependency WAL bytes |
|---|---|---:|---:|---:|---:|
| Flat | Before checkpoint | 200 | 0 | 0 | 10,800 |
| Flat | First rename after | 200 | 200 | 1,505,352 | 1,517,152 |
| Flat | Immediate repeat | 200 | 0 | 0 | 10,800 |
| Skewed | Before checkpoint | 4,451 | 0 | 0 | 240,354 |
| Skewed | First rename after | 4,451 | 3,978 | 29,895,704 | 30,155,948 |
| Skewed | Immediate repeat | 4,451 | 0 | 0 | 240,354 |

The busiest rename logged 54 bytes per lock on the immediate repeat. On the first rename after a checkpoint, images accounted for 99.1% of dependency WAL. Checkpoint timing explains why zero changed memberships can produce very different amounts of WAL.

The [SDK comparison](#publication-statistics-and-unchanged-dependency-arrays) tests publication-time analysis and a prefilter for unchanged arrays. These earlier diagnostics left the SDK unchanged.

Reproduce from the materialized-view directory with a trusted SDK clone containing `2b6b6696`. The runner uses only local disposable servers.

```sh
python3.13 twelve/lookup_probe.py /tmp/load-search-lookups "$sdk"
python3.13 twelve/lookup_statistics.py /tmp/load-search-statistics "$sdk"
```

## Scale and key sharing

**Rebuild time grew about elevenfold for ten times as many loads.** Skew mattered most for individual updates. At 100,000 loads, renaming the middle-ranked origin took 33 ms in the skewed fixture. Renaming the busiest took 1.01 seconds and rewrote 4,451 documents in one transaction.

The [fixture](Scale.cs) uses synthetic demand, without production telemetry. Both distributions have 200 carriers, 1,000 customers, 5,000 equipment units, ten equipment types and 500 facilities in each of two separate pools for origin and destination. All keys occur at least once. The flat case distributes the remaining loads evenly. The skewed case squares the normalized rank before assigning a key, concentrating demand on a few hubs. Each dimension is shuffled separately with a fixed seed. Equipment types follow the unit number modulo ten. Carrier profiles and customer preferences follow their owners.

The busiest 10% of origins serve 10% of loads with flat demand and about 31% with skew. Two stops and two rows in each other child collection keep the 50-root pages within the same 100-row limit. Distinct origin and destination keys yield exactly 12 memberships per load. These choices hold cardinalities and child counts fixed between distributions. They omit geographic correlations, sparse joins, changing fan-out per load and concurrent writes.

### Rebuilds

The first column of timings includes initial publication. Remaining timing and WAL columns are medians across subsequent rebuilds. Dependency execution and retirement are PostgreSQL statement times within elapsed time. WAL covers only dependency upserts.

| Loads | Sharing | First rebuild s | Later rebuild s | Dependencies s | Retirement s | Dependency WAL MiB |
|---:|---|---:|---:|---:|---:|---:|
| 10,000 | Flat | 2.50 | 1.91 | 0.46 | 0.07 | 49 |
| 10,000 | Skew | 2.93 | 2.04 | 0.49 | 0.07 | 57 |
| 100,000 | Flat | 19.74 | 21.11 | 6.03 | 0.88 | 882 |
| 100,000 | Skew | 19.93 | 23.55 | 6.24 | 1.00 | 827 |

Later rebuilds allocated 20.2–20.5 kB per load across all four histories. These counters measure cumulative managed allocations. Peak memory was not recorded. At 100,000 loads the dependency statement took about 27–29% of elapsed time. The two skewed replacements took 20.30 and 26.80 seconds. The flat replacements took 22.42 and 19.80 seconds.

The [small fixture's transition](#committed-rebuilds-across-generations) did not generalize to a fixed generation number. At 100,000 loads, GIN already had 40 data pages after the first flat build and 87 after the first skewed build. After three builds those counts were 500 and 638. Index sizes were both about 102 MiB. One automatic dependency-table vacuum was recorded in the flat history and none in the skewed history. These runs do not establish steady state.

### Facility renames

Medians across one rename per generation for each selected origin. The three flat origins are separate keys with equal owner counts.

| Loads | Sharing | Owners, low / middle / high | Refresh ms, low / middle / high |
|---:|---|---:|---:|
| 10,000 | Flat | 20 / 20 / 20 | 7.6 / 7.2 / 6.9 |
| 10,000 | Skew | 10 / 14 / 426 | 8.9 / 6.9 / 66.0 |
| 100,000 | Flat | 200 / 200 / 200 | 79.8 / 81.4 / 71.1 |
| 100,000 | Skew | 100 / 142 / 4,451 | 27.8 / 32.6 / 1,008.3 |

The busiest origin at 100,000 loads needed 90 nonempty pages and one final empty lookup. Reverse lookup alone took a median 296 ms of server execution. Its dependency upserts reported zero changed rows yet generated a median 21.95 MiB of WAL. The counters do not identify the underlying WAL records.

Even fixed fan-out exposed a change. For flat origin `o0`, five reverse queries returned the same 200 owners each generation, but total server execution went from 1.85 to 42.79 to 43.17 ms. Client time went from 52.6 to 79.8 to 84.0 ms. The [follow-up](#reverse-plans-and-unchanged-membership-wal) captures actual plans and buffer usage by cursor position and generation. This observation alone cannot distinguish plan selection, index history and caching.

### Method and limitations

The [runner](scale.py) used [SDK 2b6b6696](https://github.com/cohesivesystems/cohesive/commit/2b6b6696488c655adba93a7ed1782a7b8065c789) with grouped storage, immediate GIN maintenance and normal autovacuum. One fresh database and process per size and distribution ran six generations at 10,000 loads and three at 100,000. Flat ran first at 10,000 and skew ran first at 100,000. Each generation included a full rebuild followed by three separate atomic renames of the least-used, middle-ranked and most-used origins. Ties use ordinal ID order. MongoDB changes, inspection and verification occur outside the timer.

The [evidence](scale.json) includes the origin histogram, server statements, WAL, managed allocation counters and GIN page counts. A trigger records the exact write set. The scorer compares every rebuilt document and each refreshed document with expectations derived from the generated inputs. It reads persisted JSON in bulk to keep verification practical. The smaller qualification covers the public read API. These are successive observations in a shared local environment. Only two subsequent rebuilds contribute to each 100,000-load median. Small differences between distributions need replication.

Reproduce from the materialized-view directory with a trusted SDK clone containing the pinned revision.

```sh
python3.13 twelve/scale.py /tmp/load-search-scale "$sdk"
```

## Committed rebuilds across generations

**The earlier 31 ms dependency cost included a change in GIN storage.** The [page-size study](#persistence-and-database-round-trips) measured 30.74 ms over generations 3–7. Repeating that window here gave 31.91 ms. Across generations 6–12 the normal-run median was 18.29 ms, close to the [older index replay](#dependency-packing-and-gin-maintenance) at 16.29 ms. Retiring the old generation took a separate 3.71 ms over generations 6–12.

The [runner](generations.py) used the untouched [SDK at 2b6b6696](https://github.com/cohesivesystems/cohesive/commit/2b6b6696488c655adba93a7ed1782a7b8065c789), 512 loads, 50-root pages and immediate GIN maintenance. Four pairs of fresh databases alternated which history ran first. Both ran 12 continuous cycles of rebuild, single-owner refresh and 64-owner refresh. The control added one `VACUUM (INDEX_CLEANUP ON)` on the dependency table after cycle four. Normal autovacuum remained enabled. The [probe](GenerationProbe.cs) read PostgreSQL statistics and inspected the index before and after each rebuild outside the client timer.

[All 96 rebuilds](generations.json) committed 11 pages plus setup and publication. Each left one newly published generation, 512 documents and 5,696 dependency memberships. Every operation passed the original document and exact-write checks. A digest over the ordered root and key arrays stayed constant across histories and after the refreshes.

### What changed during the run

Each cell is a median across four databases at the same generation. Times and write-ahead log (WAL) bytes cover the dependency upsert only. Page counts show GIN data pages after publication. These pages hold posting trees for keys with many matching rows.

| Generation | Normal ms | Normal WAL MiB | Normal pages | Control ms | Control WAL MiB | Control pages |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 21.38 | 3.01 | 0 | 20.98 | 3.01 | 0 |
| 2 | 29.26 | 4.61 | 0 | 23.90 | 4.62 | 0 |
| 3 | 32.94 | 6.62 | 0 | 26.76 | 6.62 | 0 |
| 4 | 41.30 | 8.64 | 0 | 36.75 | 8.64 | 0 |
| 5 | 38.41 | 5.09 | 7 | 24.00 | 4.61 | 0 |
| 6 | 18.75 | 1.27 | 7 | 34.11 | 6.62 | 0 |
| 7 | 18.82 | 1.29 | 7 | 41.63 | 8.65 | 0 |
| 8 | 18.66 | 1.30 | 7 | 33.16 | 5.10 | 7 |
| 9 | 18.05 | 1.30 | 7 | 18.26 | 1.26 | 7 |
| 10 | 17.86 | 1.32 | 7 | 19.19 | 1.28 | 7 |
| 11 | 18.29 | 1.33 | 7 | 17.63 | 1.30 | 7 |
| 12 | 17.36 | 1.35 | 7 | 18.38 | 1.30 | 7 |

The control ran one extra vacuum between generations 4 and 5. The vacuum itself took a median 1.65 ms, excluded from the table.

All four normal databases gained seven GIN data pages during generation 5. With the extra vacuum, all four gained seven during generation 8. In both cases, dependency WAL fell to about 1.3 MiB on the next rebuild. The same pattern moving by three generations after cleanup points to index history as a major contributor to the discrepancy. The experiment did not independently control heap state or cache residency.

The extra vacuum made generation 5 cheaper but repeated the earlier rise in cost. Summing generations 5–12 per database, then taking medians, dependency execution totaled 165.82 ms normally and 207.38 ms with the extra vacuum. Corresponding WAL totaled 14.25 and 30.12 MiB. By generations 9–12 execution medians converged at 17.99 and 18.29 ms. One control database also reported an automatic vacuum by generation 9. None of the normal databases reported one during measurement.

**Keep normal maintenance enabled.** This fixture gives no reason to add a vacuum between rebuilds. For comparisons, report the first publication, the transition and later generations separately. Record actual posting-tree pages and WAL because the transition point can vary with key distribution and cleanup.

These are successive observations on four databases per arm. The first rebuild includes startup work and has no prior generation to retire. PostgreSQL statement execution and statement WAL exclude client work and commit records. Retirement includes cascaded deletes. Inspection reads the index and can warm its pages. This workload keeps the same shared keys across generations and has no concurrent writers.

Reproduce from the materialized-view directory with a trusted SDK clone containing the pinned commit.

```sh
python3.13 twelve/generations.py /tmp/load-search-generations "$sdk"
```

## Dependency packing and GIN maintenance

The [50-root comparison](#persistence-and-database-round-trips) measured about 31 ms of PostgreSQL dependency execution on later rebuilds. To isolate that work, the [runner](packing.py) first ran the same SDK on a fresh database, verifying all documents and writes. The [SQL replay](packing.sql) then read the stored memberships, reconstructed the SDK's input arrays and replayed the normalized upsert in 11 pages. Every variant produced the exact same ordered key arrays for 512 roots and 5,696 memberships.

Two controls separate the costs. The **prepacked** input passes ready-made arrays of composite rows directly to PostgreSQL. This bypasses token construction, grouping, sorting and joining to root IDs. It excludes the cost of preparing or transferring such arrays in an application. The **plain** table retains the primary key and foreign key but lacks the GIN reverse lookup index. Both tables are logged. The indexed copy uses immediate maintenance (`fastupdate=off`).

All copies start the measurement with one prior generation. The second history also inserts and deletes five older generations before timing, without vacuum. Each replacement precedes the previous generation's deletion. The [192 observations](packing.json) cover all 24 orders of the four combinations per history, alternating which history goes first. Each observation sums PostgreSQL `EXPLAIN (ANALYZE, WAL, TIMING OFF)` execution and WAL across a new generation. Setup, retirement and verification are excluded.

### Results

Median dependency execution in milliseconds per 512-root replay. Each row has 24 measurements per history.

| Packing | Reverse index | One prior generation | One prior plus five retired |
|---|---|---:|---:|
| SDK SQL | GIN | 22.08 | 16.29 |
| Prepacked | GIN | 18.03 | 13.13 |
| SDK SQL | Plain | 10.02 | 9.98 |
| Prepacked | Plain | 6.93 | 6.87 |

The following effects are median differences within each four-arm round, so they can differ from subtracting column medians.

| Paired cost | One prior generation | One prior plus five retired |
|---|---:|---:|
| GIN with SDK packing | 11.83 ms | 6.54 ms |
| GIN with prepacked arrays | 10.98 ms | 6.23 ms |
| SQL packing with GIN | 3.60 ms | 2.88 ms |
| SQL packing without GIN | 2.99 ms | 2.84 ms |
| Additional WAL from GIN with SDK packing | 4,136,796 bytes | 642,712 bytes |

GIN was the larger cost in both histories. The older index was cheaper to maintain here. PostgreSQL `pageinspect` found zero GIN data pages in the first history and seven in the second, both before and after each indexed replay. Data pages hold posting trees for keys with many matching rows. This layout difference coincided with much less write-ahead logging. The histories also differ in heap and cache state, so the comparison cannot attribute the entire effect to posting trees. A preliminary run without page inspection showed the same direction (10.96 and 5.81 ms of GIN overhead with SDK packing).

**Keep the indexed SQL path for now.** The plain table loses indexed reverse lookup. Moving packing to C# would have to cover its own CPU, allocation and transfer costs out of roughly 3 ms of server savings. The previous [buffering comparison](#buffered-gin-maintenance) also found little reason to defer maintenance. The history check did not explain the slower live upserts. The [committed rebuild follow-up](#committed-rebuilds-across-generations) tracks this transition and retirement on live generations.

The synthetic histories share one PostgreSQL transaction and one fixture. They omit per-page commits, application work, network waits and concurrent maintenance. The reconstructed inputs preserve memberships but can differ in order from the original SDK inputs. Use the paired differences to compare mechanisms within this replay. They cannot predict the end-to-end improvement from an SDK change.

Reproduce from the materialized-view directory with a trusted SDK clone containing `2b6b6696`.

```sh
python3.13 twelve/packing.py /tmp/load-search-packing "$sdk"
```

## Persistence and database round trips

We varied one setting on [SDK 2b6b6696](https://github.com/cohesivesystems/cohesive/commit/2b6b6696488c655adba93a7ed1782a7b8065c789) with grouped dependencies and immediate GIN maintenance. Increasing the root page from 20 to 50 keeps this two-stop fixture within the original limits of 100 rows per source and 1,200 dependencies per page. The 512 loads, expected writes and 5,696 dependency memberships stayed the same. PostgreSQL had both `fsync` and `synchronous_commit` on.

[Raw results and SQL](persistence.json) include two series with normal .NET tiering. The first used the untouched SDK. The second added SDK phase timers and Npgsql callbacks. Both collected PostgreSQL planning and execution statistics. Each series used six fresh process pairs with isolated databases. One warmup cycle preceded six measured cycles per process. Page sizes alternated first position across pairs and measured cycles. Each cycle verified documents and exact writes before the next process ran.

### Untouched SDK

Medians in milliseconds. Wins compare the two sizes within the same round and cycle. Cycles 2–6 share six process pairs.

| Operation | Timed cycles | 20 roots | 50 roots | Faster at 50 |
|---|---|---:|---:|---:|
| 512-load rebuild | 1 | 211.66 | 145.49 | 6/6 |
| 512-load rebuild | 2–6 | 166.81 | 109.22 | 30/30 |
| 64-owner refresh | 1 | 26.64 | 15.23 | 6/6 |
| 64-owner refresh | 2–6 | 18.87 | 12.37 | 29/30 |
| Single owner | 1 | 5.70 | 6.01 | 2/6 |
| Single owner | 2–6 | 5.00 | 5.06 | 17/30 |

Later rebuilds took 34.5% less time and allocated 24.6% less (10.41 to 7.84 MiB). Both multi-page workloads improved in all six pairs by process median. The single-owner control used one page in both configurations and showed little change.

### How many database calls disappeared?

| Per rebuild | 20 roots | 50 roots |
|---|---:|---:|
| Nonempty pages | 26 | 11 |
| PostgreSQL source SELECTs | 235 | 100 |
| Npgsql command or batch calls | 115 | 55 |
| MongoDB finds | 78 | 33 |
| PostgreSQL commits | 28 | 13 |

Each eliminated page removes four Npgsql calls (root scan, two lookup batches, one write batch), three MongoDB finds and one page commit. Start and publication still commit once each. The final empty root scan still runs. Npgsql callbacks count each batch once, while PostgreSQL counts its statements individually. Transaction control is measured separately. These counts describe logical calls and waits. We did not capture network packets.

### Where the savings came from

The traced series also favored 50 roots in 29 of 30 later rebuilds. A preliminary traced run before adding the untouched control showed the same direction (160.80 to 110.57 ms). The table uses the final traced series only. Compare sizes within each series because tracing adds overhead and host conditions varied.

| Later rebuild, ms | 20 roots | 50 roots | Median paired saving |
|---|---:|---:|---:|
| Entire operation | 189.43 | 123.21 | 63.13 |
| Source provider batches | 68.13 | 28.43 | 35.44 |
| Write batch | 72.60 | 60.34 | 14.64 |
| Page commit and disposal | 18.31 | 10.01 | 7.50 |
| Retire old generation | 4.30 | 4.39 | 0.02 |
| PostgreSQL planning and execution, all observed top-level statements | 63.13 | 55.26 | 8.18 |
| PostgreSQL dependency upsert execution | 32.70 | 30.74 | 1.79 |
| PostgreSQL document upsert execution | 10.53 | 9.40 | 1.08 |

The largest saving came from fewer provider batches. At 50 roots the write batch was the largest remaining client phase, and grouped dependency upserts still took about 31 ms on PostgreSQL. The [dependency replay](#dependency-packing-and-gin-maintenance) isolates packing and indexing at this page size. Each saving is the median of 20-root minus 50-root elapsed times within the same pair and cycle. Medians do not add.

Each write batch already combines document upserts, dependency reconciliation and checkpoint advancement. The client checks the checkpoint row count before committing. Live refreshes commit once for the whole change, so their commit falls outside the page timer. PostgreSQL statement counters overlap client phases and omit client work, transport and some transaction completion costs. The difference between client and server time cannot be assigned entirely to the network.

Fifty roots leave no spare capacity for another child in a full page of this fixture. A five-stop page would exceed the source limit. Larger pages also increase the working set and the amount of work repeated after a failed checkpoint. Keep the 20-root comparison baseline and choose page size against actual fan-out and memory limits. This experiment compares two settings on one SDK and provides no conventional C# comparison.

Reproduce from the materialized-view directory with a trusted SDK clone containing the pinned commit.

```sh
python3.13 twelve/persistence.py /tmp/load-search-persistence "$sdk"
```

## End-to-end latency investigation

Why did [compact child projection](#compact-child-fields-and-collection-assembly) speed up an isolated page while two short database runs got slower? The first measured rebuild still showed substantial warmup. On later rebuilds with normal tiering, projection and DTO conversion together took about 2.4% of elapsed time. Even a 10% saving there would remove less than half a millisecond from a 177 ms rebuild.

We compared parent `2236b0a0` and candidate `2b6b6696` in six fresh process pairs per setting. Each pair used separate databases on the same PostgreSQL and MongoDB servers. After one warmup cycle, each process ran six timed cycles of a 512-load rebuild, a single-owner refresh and a 64-owner refresh. Each cycle finished its document and write checks before the other process ran. First position alternated across pairs and measured cycles. Both arms used 20-root pages, two stops per load and grouped dependencies with immediate GIN maintenance.

### Where rebuild time went

[Instrumented SDKs](child-latency.json) with [phase timers](PageLatency.cs). Values are medians in milliseconds. The paired column takes the median of candidate minus parent within each round and cycle. Its values need not equal differences of medians or add up to the total. The 30 later observations per arm share six processes.

| Tiering | Cycle | Work | Parent | Candidate | Paired change |
|---|---|---|---:|---:|---:|
| Default | 1 | Entire rebuild | 238.90 | 230.42 | −5.55 |
| Default | 1 | Projection and DTO conversion | 17.11 | 16.62 | −0.78 |
| Default | 2–6 | Entire rebuild | 177.13 | 177.43 | +5.51 |
| Default | 2–6 | Projection and DTO conversion | 4.52 | 4.30 | −0.12 |
| Default | 2–6 | Provider batches | 58.21 | 58.51 | +0.08 |
| Default | 2–6 | Persistence | 87.81 | 86.30 | +3.96 |
| Disabled | 2–6 | Entire rebuild | 179.30 | 173.18 | −3.42 |
| Disabled | 2–6 | Projection and DTO conversion | 5.94 | 5.09 | −1.04 |

The isolated page experiment disabled tiering. With that setting the candidate projected and converted faster in 27 of 30 later rebuilds, versus 17 of 30 under normal tiering. With tiering disabled the parent already spent only 5.81 ms in this phase on cycle one. A single warmup cycle makes the default runtime particularly sensitive to when sampling starts.

Provider batches include driver work, materialization and waits. Persistence includes batch execution and commit. Under normal tiering the largest later paired increase was in persistence. PostgreSQL dependency inserts accounted for a paired +0.43 ms, and source SELECTs changed by −0.19 ms. These server counters overlap client phases. Root scans and lifecycle work fall under `control`. Process-wide JIT time can overlap foreground work, and GC pause time fell slightly. The timings cannot isolate a particular database wait or explain the exact cause of either earlier run.

### Untouched SDK control

The [control](child-control.json) repeated the default-tier schedule with only the benchmark barriers and cycle count changed. The last column compares medians within each fresh process pair.

| Operation | Cycle | Parent ms | Candidate ms | Paired change ms | Faster process pairs |
|---|---|---:|---:|---:|---:|
| Rebuild | 1 | 218.19 | 206.54 | −17.01 | 4/6 |
| Rebuild | 2–6 | 165.39 | 161.33 | −1.54 | 4/6 |
| Single owner | 1 | 5.53 | 5.75 | −0.005 | 3/6 |
| Single owner | 2–6 | 4.96 | 4.90 | −0.03 | 3/6 |
| 64 owners | 1 | 24.99 | 23.00 | −1.87 | 4/6 |
| 64 owners | 2–6 | 18.39 | 18.07 | −0.09 | 4/6 |

The candidate won 17 of 30 later rebuilds here and 12 of 30 with timers. The 64-owner refresh also changed direction, from a paired +0.66 ms with timers to −0.09 ms without. The series ran separately on a shared host, so these differences cannot be attributed to the timers alone. Neither an end-to-end regression nor a speedup is established. Rebuild allocations fell in all 36 control comparisons, from 12.32 to 10.41 MiB at the later medians. Keep the change for memory savings and report the first measured cycle separately in future comparisons.

Run from the materialized-view directory with a trusted SDK clone containing both commits. The [original probe runner](https://github.com/cohesivesystems/cohesive-evals/blob/288e9758ee6232bb919ab45955c506b9a62b1c7d/relations/sequence/materialized-view/twelve/child_latency.py) predates the control flag. The current runner supports both schedules.

```sh
python3.13 twelve/child_latency.py /tmp/child-timing "$sdk"
python3.13 twelve/child_latency.py /tmp/child-control "$sdk" --control
```

## Compact child fields and collection assembly

[SDK #764 at 2b6b6696](https://github.com/cohesivesystems/cohesive/commit/2b6b6696488c655adba93a7ed1782a7b8065c789) projects up to eight child fields into the SDK's existing small immutable field storage. Wider children keep the dictionary path. Each independent collection reuses a page-local identity map and sort buffer across roots. The shared assembler checks conflicting duplicate identities, sorts by the optional numeric field with ordinal identity as the tie breaker, and transfers a fresh immutable array to the parent. A large collection can retain scratch capacity until its page ends.

All comparisons use [2236b0a0](https://github.com/cohesivesystems/cohesive/commit/2236b0a0e8cec6a1a950cb9d6b0e492d5adbe99f) as the parent, grouped storage with immediate GIN maintenance on both SDKs, and conventional C# as a control. Both SDKs passed all eleven checks and caught both seeded omissions. The timing runs used all six orders. The two changes are measured together.

### Short runs and allocation trace

[First series](children-comparison.json) / [repeat](children-repeat.json), 512 loads with two stops each. Cells show medians and the final column counts paired wins over the parent SDK.

| Workload | Conventional | Parent SDK | New SDK | Paired wins |
|---|---:|---:|---:|---:|
| Rebuild, MiB | 5.078 / 5.333 | 12.461 / 12.705 | 10.573 / 10.796 | 12/12 |
| Refresh 1, MiB | 0.131 / 0.134 | 0.184 / 0.191 | 0.184 / 0.189 | 9/12 |
| Refresh 64, MiB | 0.720 / 0.729 | 1.652 / 1.722 | 1.432 / 1.484 | 12/12 |
| Rebuild, ms | 378.87 / 213.41 | 321.79 / 243.49 | 369.74 / 252.31 | 5/12 |
| Refresh 1, ms | 11.87 / 5.65 | 11.91 / 6.47 | 12.80 / 7.76 | 4/12 |
| Refresh 64, ms | 43.38 / 28.13 | 38.95 / 26.27 | 41.83 / 31.53 | 4/12 |

Rebuild allocations fell 15.2% and 15.0%. Median rebuild time rose 14.9% and 3.6%. Both short refresh medians also rose in both series. The conventional rebuild median varied from 379 to 213 ms across series. The mixed-store measurements show a latency risk that the isolated timings below cannot resolve.

A [separate allocation trace](children-allocations.json) measured 20 verified rebuilds per arm without losing events. Process allocations averaged 5.05 MiB conventional, 12.28 MiB on the parent and 10.49 MiB on the candidate. Samples attributed to independent collections and nested assembly fell from 3.52 to 1.56 MiB. Sampling estimates differ from process counters.

### In-memory page control

The [focused comparison](child-pages.json) retains the twelve-input relation and calls `ReadPageAsync` with precomputed arrays, two children per collection and shared targets. It includes input admission, dependency tracking, projection, validation and DTO conversion. It excludes database work, provider I/O and persistence. Each process verifies ordered document contents and dependency counts before and after timing. Each shape gets 500 warmup pages and 2,000 measured pages. Six pairs alternate order, with tiered compilation disabled for this control only.

| Roots per page | Parent µs | New µs | Faster | Parent KiB | New KiB |
|---|---:|---:|---:|---:|---:|
| 1 | 58.13 | 53.89 | 5/6 | 85.94 | 83.84 |
| 20 | 265.95 | 240.50 | 6/6 | 342.04 | 265.42 |

These are medians of process means. At 20 roots the page took 9.6% less time and allocated 22.4% less. Keep the change for the repeatable memory reduction. An end-to-end throughput benefit remains unproven.

### Sustained child updates

The [sustained series](children-sustained.json) used 2,048 loads with five stops each. Each process verified 17,216 document writes over eight cycles, then checked all documents before and after a final replacement. Both SDKs retained 28,736 memberships. Values are median process means in milliseconds.

| Operation | Conventional | Parent SDK | New SDK | Change | Faster than parent |
|---|---:|---:|---:|---:|---:|
| Reassign stop | 7.80 | 7.33 | 7.15 | −2.5% | 4/6 |
| Rename vacated facility | 1.62 | 1.83 | 1.77 | −3.6% | 3/6 |
| Rename new facility | 9.06 | 7.24 | 6.79 | −6.3% | 5/6 |
| Fixed single owner | 8.52 | 6.84 | 7.04 | +2.9% | 3/6 |
| 64 owners | 33.97 | 27.23 | 27.81 | +2.1% | 5/6 |
| 2,047 owners | 806.50 | 718.93 | 696.43 | −3.1% | 4/6 |
| Full cycle | 1,205.30 | 1,088.69 | 1,045.62 | −4.0% | 4/6 |

The new build won all six cycles against conventional C#. Elapsed times varied widely on the shared host. In one pair the new SDK took 1,405 ms against 931 ms on the parent. The vacated-facility control also shifted despite skipping child assembly. Treat the timing differences as local observations.

From the materialized-view directory, use the benchmark prerequisites and a trusted SDK clone containing both revisions. The profiler takes the pair and storage options from the checked-in first series.

```sh
revision=2b6b6696488c655adba93a7ed1782a7b8065c789
python3.13 twelve/compare.py /tmp/children-short "$sdk" "$revision" --grouped --grouped-baseline
python3.13 twelve/compare.py /tmp/children-long "$sdk" "$revision" --grouped --grouped-baseline --sustained
python3.13 -c 'from pathlib import Path
import sys
sys.path.insert(0, "twelve")
from allocations import profile
profile(Path("/tmp/children-alloc"), Path(sys.argv[1]).resolve(), "children")' "$sdk"
python3.13 twelve/compare.py /tmp/children-repeat "$sdk" "$revision" --grouped --grouped-baseline
python3.13 twelve/child_pages.py /tmp/child-pages /tmp/children-short
```

## Single-owner tracking and deferred evaluator binding

[SDK #764 at 2236b0a0](https://github.com/cohesivesystems/cohesive/commit/2236b0a0e8cec6a1a950cb9d6b0e492d5adbe99f) stores the first owner inline and adds a list only for additional distinct roots. The dependency set deduplicates repeated visits, including visits to absent targets. The SDK still checks source coverage and prepares placement before projection. It creates the fallback readers and evaluator only when needed, using the already admitted page.

Both arms use grouped storage with immediate GIN maintenance and the same application binding. The comparison measures both code changes together against [aec25cab](https://github.com/cohesivesystems/cohesive/commit/aec25cab6806347491498113c8ee864c04ef8495). Each SDK passed all eleven checks and failed both omission controls as expected. Each timing series used all six orders of conventional C#, previous SDK and new SDK.

### Rebuilds and short refreshes

[First run](owners-comparison.json) and [repeat](owners-repeat.json) on 512 loads with two stops each. Cells show medians for the first run / repeat. Paired wins count the lower value against the previous SDK.

| Workload | Conventional | Previous SDK | New SDK | Paired wins |
|---|---:|---:|---:|---:|
| Rebuild, MiB | 5.405 / 5.421 | 13.811 / 13.810 | 12.733 / 12.709 | 12/12 |
| Refresh 1, MiB | 0.137 / 0.137 | 0.211 / 0.211 | 0.191 / 0.191 | 12/12 |
| Refresh 64, MiB | 0.769 / 0.769 | 1.875 / 1.876 | 1.722 / 1.722 | 12/12 |
| Rebuild, ms | 160.10 / 151.15 | 234.37 / 184.62 | 204.11 / 190.40 | 6/12 |
| Refresh 1, ms | 5.97 / 5.29 | 6.20 / 5.53 | 6.45 / 5.94 | 5/12 |
| Refresh 64, ms | 21.79 / 20.32 | 25.69 / 25.20 | 25.58 / 24.70 | 7/12 |

**Keep both changes for the allocation savings.** Grouped rebuild allocations fell 7.8% and 8.0%. Rebuild time fell 12.9% in the first series and rose 3.1% in the repeat. The single-owner refresh median rose in both runs. Conventional C# still won 11 of 12 rebuilds and allocated about 42% as much.

The [separate trace](owners-allocations.json) measured 20 rebuilds per arm with no lost events. Mean process allocations were 5.13 MiB conventional, 13.48 MiB on the parent and 12.40 MiB on the candidate, an 8.0% SDK reduction. The existing stack classifier counts the new `Request` helper under other rooted relation work. Including that site (1.11 MiB) with lookup preparation (0.12 MiB) gives about 1.24 MiB versus 2.04 MiB previously, using unrounded values. These are sampled estimates. The trace does not separate the causal contributions of the two changes.

### Repeated updates

The [sustained run](owners-sustained.json) used 2,048 loads with five stops each and eight 63-change cycles after warmup and analysis. Every process checked 17,216 writes and all documents before and after a final replacement. Both SDKs retained 28,736 memberships in 2,048 rows. Times are milliseconds, taking the median of six process means.

| Operation | Conventional | Previous SDK | New SDK | Change | Faster than previous |
|---|---:|---:|---:|---:|---:|
| Reassign stop | 8.11 | 7.99 | 7.20 | −9.9% | 6/6 |
| Rename vacated facility | 1.72 | 1.99 | 1.79 | −10.2% | 6/6 |
| Rename new facility | 9.44 | 7.74 | 7.00 | −9.5% | 6/6 |
| Fixed single owner | 9.39 | 7.46 | 6.68 | −10.5% | 5/6 |
| 64 owners | 40.99 | 31.84 | 26.93 | −15.4% | 5/6 |
| 2,047 owners | 897.27 | 771.91 | 736.21 | −4.6% | 5/6 |
| Full cycle | 1,320.03 | 1,178.26 | 1,090.77 | −7.4% | 5/6 |

The new SDK finished the cycle faster than conventional C# in all six pairs in this run. However, the vacated-facility path also sped up in all six pairs against the parent. That path has no roots to project and skips both optimizations. Host variability is a plausible contributor. Treat the elapsed differences as observations on this machine.

Run from the materialized-view directory with the benchmark prerequisites and a trusted SDK clone containing both commits. Each output directory must be new.

```sh
revision=2236b0a0e8cec6a1a950cb9d6b0e492d5adbe99f
python3.13 twelve/compare.py /tmp/owners-short "$sdk" "$revision" --grouped --grouped-baseline
python3.13 twelve/compare.py /tmp/owners-long "$sdk" "$revision" --grouped --grouped-baseline --sustained
python3.13 twelve/allocations.py /tmp/owners-alloc "$sdk" --owners
python3.13 twelve/compare.py /tmp/owners-repeat "$sdk" "$revision" --grouped --grouped-baseline
```

## Buffered GIN maintenance

[First run](gin-updates.json) and [repeat](gin-updates-repeat.json) on [#764 at aec25cab](https://github.com/cohesivesystems/cohesive/commit/aec25cab6806347491498113c8ee864c04ef8495). Each series used six pairs at each size. Every process started with a fresh database, warmed the same grouped view with immediate maintenance, then set `fastupdate` to `off` or `on` before timing a replacement. Each round reversed the preceding order. All runs checked every document, the exact write set, the number of stored roots and the total memberships.

**Keep `fastupdate=off`.** Buffered upserts were faster in all 24 pairs. After charging cleanup, buffering won 23 of 24 comparisons of dependency execution plus cleanup but only 9 of 24 full replacements. The apparent large-fixture speedup reversed in the repeat. Elapsed times varied substantially on the shared host.

| Loads | Series | Immediate rebuild | Buffered rebuild | Cleanup | Buffered including cleanup | Faster including cleanup |
|---:|---|---:|---:|---:|---:|---:|
| 512 | First | 222.2 | 239.6 | 4.9 | 244.6 | 1/6 |
| 512 | Repeat | 222.6 | 222.1 | 4.8 | 227.3 | 3/6 |
| 2,048 | First | 726.2 | 598.2 | 33.2 | 631.4 | 5/6 |
| 2,048 | Repeat | 726.2 | 771.7 | 34.6 | 806.6 | 0/6 |

Times are median client milliseconds. Totals add cleanup to each buffered observation before taking the median. The immediate side needs no cleanup and excludes its diagnostic no-op. Cleanup includes one round trip. The statement comparison below adds that same cleanup cost to PostgreSQL dependency execution. WAL includes dependency upserts and cleanup only.

| Loads | Series | Immediate upserts, ms | Buffered upserts, ms | Buffered including cleanup, ms | Immediate WAL, MiB | Buffered WAL including cleanup, MiB |
|---:|---|---:|---:|---:|---:|---:|
| 512 | First | 24.0 | 14.9 | 19.7 | 4.61 | 1.68 |
| 512 | Repeat | 24.1 | 15.2 | 20.4 | 4.62 | 1.67 |
| 2,048 | First | 104.8 | 58.1 | 91.3 | 8.68 | 8.89 |
| 2,048 | Repeat | 99.3 | 61.7 | 96.4 | 8.68 | 8.92 |

The [probe](GinProbe.cs) recorded the SDK's single-key query during warmup. After publication it ran `ANALYZE`, checked one warm first page and measured 30 more first pages for each key. It repeated these reads after `gin_clean_pending_list`. Each page had to return the exact ordered IDs. Lookup times measure PostgreSQL execution only. The first page contains one root for the rare key and 20 for the other two.

| Loads | Owners | Immediate | Buffered before cleanup | Buffered after cleanup |
|---:|---:|---:|---:|---:|
| 512 | 1 | 9.2 / 10.1 | 87.7 / 93.4 | 8.5 / 11.2 |
| 512 | 64 | 13.6 / 13.0 | 15.6 / 15.6 | 12.1 / 12.5 |
| 512 | 511 | 15.9 / 16.3 | 12.5 / 13.5 | 15.9 / 16.8 |
| 2,048 | 1 | 5.8 / 5.4 | 430.9 / 526.2 | 5.6 / 5.7 |
| 2,048 | 64 | 19.9 / 21.5 | 14.7 / 15.4 | 19.4 / 21.9 |
| 2,048 | 2,047 | 15.3 / 15.9 | 16.0 / 16.3 | 15.0 / 15.9 |

Values are first / repeat in microseconds per lookup, taking the median of the six process means. The single-owner query slowed in all 24 buffered runs before cleanup. At 2,048 loads, shared buffer hits per rare lookup rose from 7 to 821 and returned to 7 after cleanup. Broad first pages stayed close to 16 microseconds.

Autovacuum was disabled on the dependency table for the measurement so background cleanup could not hide pending work. The buffered index held 86 pending pages at 512 loads and 413 at 2,048 loads. Both stayed below the 4 MiB pending-list limit and retained one pending tuple per root until explicit cleanup. The immediate index had no pending pages. Every cleanup emptied the list.

These runs isolate one replacement without concurrent writers. They do not measure automatic cleanup during larger builds. The GIN index is shared across generations. Changing its setting for a rebuild would also affect live updates. Reads ran before the forced cleanup, which may warm pages. Adding the measured cleanup time to the rebuild estimates the cost of paying both, without modeling publication delays or locking.

To reproduce each series from the materialized-view directory, use a fresh output directory and an SDK clone containing `aec25cab`. The PostgreSQL fixture uses `pg_stat_statements` and `pgstattuple`.

```sh
python3.13 twelve/gin_updates.py /tmp/gin-updates "$sdk"
```

## Rebuild costs after single-key paging

The [optimized comparison](#effect-of-grouping-on-the-optimized-build) measured 181.81 ms grouped versus 139.81 ms conventional on 512 loads. The rebuild never uses the new reverse lookup. Two different costs stand out on [#764 at aec25cab](https://github.com/cohesivesystems/cohesive/commit/aec25cab6806347491498113c8ee864c04ef8495). PostgreSQL maintains a reverse index while writing the new generation. In .NET the SDK prepares lookup keys, admits inputs and assembles intermediate objects before producing the final DTOs.

### What the reverse index costs

The [first series](rebuild-phases.json) and [repeat](rebuild-phases-repeat.json) each alternated the order of six conventional and grouped pairs. Every process warmed all three modes, reset statement statistics and measured a replacement across 26 pages. Each verified 512 writes and compared every document. The [runner](rebuild_phases.py) snapshots top-level PostgreSQL costs before verification, including trigger and cascade time in the owning statement. Conventional C# resolves changes from source relationships and has no separate dependency table.

| Paired cost per rebuild | First | Repeat |
|---|---:|---:|
| Client elapsed difference | +128.0 | +75.3 |
| PostgreSQL planning and execution difference | +42.7 | +43.6 |
| ↳ Dependency upserts | +34.9 | +35.6 |
| ↳ Document inserts | +5.7 | +6.1 |
| ↳ Retiring the previous generation | +5.2 | +5.1 |
| ↳ Source SELECTs | −2.2 | −2.2 |
| Client elapsed less tracked PostgreSQL time, difference | +82.4 | +32.1 |

Times are milliseconds. Differences are medians of grouped minus conventional within each pair. Individual medians do not add. A preliminary run included a verifier read and was discarded. Before adding the index replay, a corrected development run measured a 45 ms paired gap including 28 ms in tracked PostgreSQL work. The first archived series included a 984 ms grouped outlier. Keep the uninstrumented comparison as the latency reference. These diagnostics enable planning statistics, add SDK counters and run on a shared host. The remaining elapsed time includes application work, MongoDB, network waits and untracked database work.

The [index replay](rebuild_index.sql) runs after verification. It decodes the 5,696 memberships into page arrays and replays the recorded grouped upsert on two logged copies. Both have a prior generation with the same memberships, a primary key and a document foreign key. Only one has the SDK's GIN index with `fastupdate=off`. The order alternates, and both copies must reproduce all 512 key arrays. This isolates index maintenance for the statement. It excludes commits, index creation, the document writes and retiring a generation. It cannot predict the savings of a different production design.

The indexed copy took 38.9 versus 18.5 ms in the first series and 35.8 versus 16.2 ms in the repeat. GIN added a median 20.3 and 18.1 ms within pairs and cost time in all twelve. Statement write-ahead log (WAL) volume was 4.58 MiB indexed and 0.64 MiB without GIN in every pair. The actual grouped dependency statements accounted for about 4.62 MiB of 5.11–5.12 MiB of total statement WAL.

Keep the index for selective changes. The [follow-up](#buffered-gin-maintenance) includes pending-list cleanup and checks rare-key latency. The [earlier insert-only test](#fresh-grouped-generations) found little benefit from removing conflict handling.

### Where managed allocations go

An [independent EventPipe trace](ordered-allocations.json) covered 20 warmed rebuilds per arm with no lost events. Process counters averaged 5.17 MiB conventional, 13.46 MiB default SDK and 13.57 MiB grouped. Sampled stacks attributed 3.71 MiB per grouped rebuild to independent collections and nested assembly. Sampling can charge a whole allocation interval to its last allocation.

The [synchronous counters](RebuildMeter.cs) in the two statement runs measure disjoint regions of a disposable SDK build. They count current-thread bytes between explicit boundaries, reject overlapping or cross-thread intervals and exclude provider awaits. The table shows gross SDK allocations per rebuild. Conventional C# also allocates while reading, mapping and serializing, so these are not individually recoverable savings. Do not add the sample estimates to the counters.

| Median MiB per grouped rebuild | First | Repeat |
|---|---:|---:|
| Setup, lookup preparation, admission, attachment and evaluator construction | 5.18 | 5.19 |
| Projection indexes, parent and child assembly, validation and DTO conversion | 4.03 | 4.03 |
| Document checks and batch construction | 0.87 | 0.87 |
| All measured synchronous regions | 10.08 | 10.08 |
| Whole grouped process during rebuild | 13.57 | 13.62 |
| Whole conventional process during rebuild | 5.09 | 5.09 |

The largest individual regions were admitting 286 traversal batches (2.07–2.08 MiB) and preparing lookup requests and dependencies (1.76 MiB). Building 4,096 child field dictionaries cost 1.13 MiB, inserting those children into identity maps cost 0.41 MiB and finishing 512 documents cost 1.00 MiB. DTO conversion cost 0.33 MiB. Shape validation allocated no measured bytes.

The [follow-up](#single-owner-tracking-and-deferred-evaluator-binding) tests two changes suggested by this profile. In [RootedPage.cs](https://github.com/cohesivesystems/cohesive/blob/aec25cab6806347491498113c8ee864c04ef8495/src/Cohesive.Relations/Authoring/RootedPage.cs), each requested key originally got a hash set of root IDs even when only one root requested it. The 1.76 MiB includes other work and is an upper bound on savings from lookup preparation. Separately, evaluator construction cost 0.51 MiB before direct projection succeeded. Some of that work validates placement and must still run.

### Reproduce the optimized rebuild profiles

Run from the materialized-view directory with the benchmark prerequisites and a trusted SDK clone at `$sdk` containing `aec25cab`. For the repeat run the first command again with a new output directory. The allocation profiler reads both layouts from [the optimized comparison](ordered-comparison.json).

```sh
python3.13 twelve/rebuild_phases.py /tmp/rebuild-phases "$sdk"
python3.13 -c 'from pathlib import Path
import sys
sys.path.insert(0, "twelve")
from allocations import profile
profile(Path("/tmp/ordered-allocations"), Path(sys.argv[1]).resolve(), "ordered")' "$sdk"
```

## Fresh grouped generations

[SDK issue #768](https://github.com/cohesivesystems/cohesive/issues/768) asked whether bulk insertion could reduce the grouped rebuild cost. The grouped adapter already packs a page with unnest and array_agg. The [experiment](fresh-grouped.patch) omits ON CONFLICT only when the returned generation UUID matches the newly proposed UUID. A resumed generation can already contain rows even with an empty cursor. Resume, replay and live updates retain reconciliation.

In [six balanced pairs](fresh-grouped.json) on #749, both variants issued 103 dependency statements and stored 28,736 memberships in 2,048 rows. Both passed the original schedule and caught both omission controls. Median dependency execution fell from 93.8 to 86.8 ms, faster in all six pairs. Median statement WAL fell from 6,870,863 to 6,772,559 bytes. The measured rebuild window rose from 693 to 804 ms, with insert-only faster in one pair. Concurrent authoring and grading make wall time noisy. Keep the existing upsert path. There is no demonstrated end-to-end gain.

Run `python3.13 twelve/fresh_grouped.py /tmp/fresh-comparison /path/to/cohesive` with the rebuild prerequisites. The script applies the patch in an extracted archive. For the exact measured runner use compare.py from d9329e6eecd1ded3312997b9af10048e4f1d1cba, recorded in history.json.

## Where rebuild time goes

[Issue #231](https://github.com/cohesivesystems/cohesive-evals/issues/231) follows the six-arm comparison. The largest measured cost on #741 was **writing dependencies**. In all six paired rounds grouping reduced the execution time of that statement by 468–511 ms. Source SELECTs took about 12 ms in each SDK. Tuning the source joins alone has little room to close this gap.

The [diagnostic](rebuild-costs.json) uses all six orders of conventional C#, #741 and opt-in #749. Each of the 18 runs warms and updates the same 2,048-load database as the [sustained benchmark](#sustained-updates-after-analyze). Immediately before the final replacement it resets pg_stat_statements. It reads top-level counters before the verifier reads anything. All 18 runs passed the write checks and comparison of all documents before and after replacement.

| Median per rebuild | Conventional C# | #741 | #749 |
| --- | ---: | ---: | ---: |
| Client elapsed ms | 759 | 1,362 | 796 |
| PostgreSQL planning ms | 75 | 62 | 51 |
| Source SELECT execution ms | 17 | 12 | 12 |
| Document INSERT execution ms | 19 | 32 | 32 |
| Dependency statement execution ms | — | 583 | 101 |
| Prior generation DELETE execution ms | 1 | 23 | 16 |
| Other execution ms | 4 | 3 | 2 |
| Total tracked planning and execution ms | 117 | 716 | 214 |
| Client elapsed less tracked time, ms | 642 | 645 | 568 |
| Total statement WAL, MiB | 2.29 | 19.18 | 9.05 |
| Dependency statement WAL, MiB | — | 15.34 | 6.55 |

The 103 dependency statements on #741 compare requested keys with existing rows, delete stale memberships and insert 28,736 rows into the new generation. The grouped statements pack the same memberships into 2,048 rows. Grouping reduced dependency statement WAL by 57%. It changed both the SQL and the physical layout. The experiment cannot isolate the individual costs of index maintenance, conflict checks and packing. The remaining 101 ms makes the grouped insert path a useful target for a controlled fresh-generation insert experiment. Keep incremental reconciliation and recovery checks in that comparison.

Each component is a separate median. Source queries read the nine relational source tables. INSERTs include trigger time and generation retirement includes cascades. Other statements include checkpoints and transaction control. The untracked remainder includes MongoDB, network, serialization, runtime work and unmeasured database time. It cannot be assigned to the SDK. This trace enables planning statistics and overlapped with authoring and grading on a shared host. Use the [original six-arm series](typescript/README.md) for comparative end-to-end timings.

From the materialized-view directory with the same prerequisites as the six-arm run, use a fresh output directory and a trusted checkout containing both SDK commits.

```sh
python3.13 twelve/rebuild_costs.py /tmp/load-search-rebuild /path/to/cohesive
```

## Inferred source bindings

The [candidate constructor](bindings.cs) on [SDK #747](https://github.com/cohesivesystems/cohesive/pull/747) removes nine repeated SQL selectors and the application’s MongoDB query helper. For example, `Children<Stop>(s => s.LoadId)` already specifies the owner. The application binds `.Table<Stop>("stops")` and the SDK resolves `load_id`. The three MongoDB sources use `db.ById<T>(collection)` with a bounded string `_id` lookup. The application still selects physical sources, page limits and the output document key.

[All eleven checks passed](bindings.json). Skipping an equipment type update failed at `chain` and skipping an owner move failed at `move`, both on affected roots. This run checks behavior only. The pilot inputs, performance measurements and baseline remain unchanged.

From the materialized-view directory, use a fresh output path and a local SDK clone containing `90250be98e70a41890aa8053db746890a80e493c`. The runner stages the original reference, replaces only its constructor, adds the MongoDB adapter import and builds both adapters from that commit.

```sh
python3.13 twelve/bindings.py "$output" "$sdk"
```

## SDK comparison baseline

Use [#741 at 67f325e7](https://github.com/cohesivesystems/cohesive/commit/67f325e72d4f7d510d8beb7eab20042f6b0175bb) for new PostgreSQL performance comparisons on this workload. Pass the revision explicitly so later commits on an experimental branch retain the same comparison point.

```sh
python3.13 twelve/compare.py "$output" "$sdk" "$candidate" --baseline 67f325e72d4f7d510d8beb7eab20042f6b0175bb
```

Run from the materialized-view directory with a fresh output path and a trusted SDK checkout containing both commits. The [frozen authoring task](task.md) retains its original packages.

- [Input binding (#759)](#input-binding-and-root-evidence) reduced median rebuild allocations by 9.7% on the original projection.
- [Direct projection (#756)](#direct-projection-of-independent-collections) reduced rebuild allocations 8.7% in two series. Single-owner latency rose in both short series and was nearly unchanged in the [sustained run](#sustained-refreshes-with-direct-projection).
- [Scalar joins (#742)](#scalar-join-review-rerun) remain experimental. Both series reduced source SELECTs from 235 to 131 per rebuild. Neither series showed a median latency benefit for rebuilds or either refresh size.
- [Fresh generation inserts (#745)](#fresh-generation-follow-up) branch independently from #741. The small rebuild improvements varied across rounds and the two refresh sizes showed no consistent advantage.
- [Driver and server diagnostics](#driver-and-server-diagnostics) identify dependency writes as the larger measured server cost. The [per-root experiment](#dependency-persistence-per-root) measures that cost directly. The [opt-in SDK prototype](#opt-in-grouped-sdk-storage) then tests it end to end. The [larger workloads](#grouped-storage-at-larger-scale) test the tradeoff at up to 2,048 loads and five stops per load.

## Graph and contract

| Path from Load | PostgreSQL inputs | MongoDB inputs | Result |
| --- | --- | --- | --- |
| Root | Load | | ID and reference |
| Carrier | Carrier | Profile by carrier ID | Carrier name and profile |
| Customer | Customer | Preferences by customer ID | Customer name and preferences |
| Equipment | Equipment, EquipmentType | | Type name |
| Visits | Stop | Facility by facility ID | Stops ordered by sequence then ordinal ID |
| Other children | Shipment, TrackingEvent, DispatchNote | | Three independent arrays ordered by ordinal ID |

The [contract](Contract.cs) requires one durable document per existing Load. Optional lookups may be absent. A child belongs to one Load. Preserve empty arrays and ignore orphan rows. Use keyset pages of two Loads and at most 100 supplied rows per related source per page. Detect overflow with an extra row. The fixture is stable during a backfill and delivers committed changes sequentially. No cross-store snapshot or change capture is assumed.

* The [conventional reference](references/Conventional.cs) joins the scalar SQL sources, reads each child table in a separate batch and resolves the three external lookups with MongoDB finds. It uses indexed reverse queries and maintains publication and progress in SQL.
* The [Cohesive reference](references/Cohesive.cs) declares typed branches and binds nine tables and three external sources. The SDK maintains reverse dependencies, progress and publication. Source-row limits do not bound the product of sibling joins. The SDK's execution-row limit still applies.

The source files contain 239 and 73 physical lines respectively, counting SQL, comments and whitespace. The common fixture, contract and packages are excluded. Runtime measurements use these references. Agent submissions are graded separately.

## Obligations

The [scorer](scorer/Program.cs) constructs expected documents from explicit fixture values. It reads published keys from storage and compares public reads with those expectations on fresh connections. It uses the existing driver probe for root pages and bulk reads and a trigger for committed writes and injected failures.

| Check | Required observation |
| --- | --- |
| page | Six roots form three full two-root batches, with three Stop reads and nine MongoDB finds across the three collections. No duplicate IDs within a find. |
| collections | Independent arrays contain exactly their expected children. Tied Stops, a missing Facility, an empty root and repeated IDs across arrays preserve their meanings. |
| shared | One Facility rename refreshes five distinct roots across three batches, excluding the orphan and unrelated Load. |
| late | Inserting the missing Facility updates only its owner. |
| chain | Changing a shared EquipmentType and deleting a Carrier Profile traverse the intervening entities and update just their owners. |
| reassign | Move one Load to another Equipment. The old type now refreshes four owners and the new type refreshes just the moved Load. |
| move | Move a Shipment to the empty Load. Both owners change and unrelated arrays remain intact. |
| retry | Fail the second page of a Preferences delivery. No writes survive. Retrying on a fresh connection updates all five owners. |
| recovery | Fail a replacement on the second page. Keep the earlier publication and only the first pending page. Reopen and resume from page two. |
| overflow | Reject 101 DispatchNotes on a page, preserve publication and resume after repairing the input. |
| rebuild | Delete a Load, leave its orphan Stop and compare incremental and clean publications against independent expectations. |

Two negative controls skip delivery after a committed type change or shipment move. The scorer must reject the missing refresh at the corresponding checkpoint on each stack. These controls exercise detection of missed deliveries, not the frequency of implementation defects. Checks run in order and stop at the first mismatch. The probes cover these reference query shapes and do not establish a general SQL cost bound.

## Agent extension

Each author started from the qualified stage 6 source for its stack and received the [extension](task.md) after the [six earlier requirements](../pilot/tasks.md). The supplied contract already had the twelve input types. Both Cohesive workspaces used the [package-only guide](../pilot/package-only/README.md). The authors could compile offline. They had no database, private fixture, scorer or feedback. Each had a fresh context, 45 minutes and 60,000 uncached input plus output tokens, stopped at the first reported crossing. The isolated grader exercised the submitted Search.cs once against the eleven checks above. A pass covers only those checks. In particular, we sample changes along the graph and do not exercise every operation on every entity.

**Three of four submissions passed all eleven checks.** Both authors changed fewer lines on the Cohesive stack. GPT used more charged tokens on Cohesive and Claude used fewer. With one graded attempt per cell we cannot estimate success rates or rank models.

| Submission | Result | Uncached input | Output | Charged | Commands | Seconds | Lines + / − |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [GPT conventional](results/7-gpt-Conventional.cs) | Pass | 15,577 | 21,059 | 36,636 | 14 | 443 | 221 / 97 |
| [GPT Cohesive](results/7-gpt-Cohesive.cs) | Pass at limit | 54,137 | 9,021 | 63,158 | 33 | 216 | 39 / 4 |
| [Claude conventional](results/7-claude-Conventional.cs) | Failed shared | 16,523 | 9,339 | 25,862 | 2 | 62 | 130 / 50 |
| [Claude Cohesive](results/7-claude-Cohesive.cs) | Pass | 10,822 | 4,382 | 15,204 | 10 | 39 | 32 / 2 |

[Run evidence](results/results.json) includes input and submission hashes. Line changes use Git against each supplied starting file. Commands are completed shell calls and differ by controller. GPT's Cohesive file passed as frozen at the first budget crossing. The other three graded sessions finished normally. Anthropic interrupted an earlier conventional attempt at its provider limit after 7,111 uncached input and 12,081 output tokens. We excluded those 19,192 tokens from the table and retried after reset in a fresh context with a byte-identical dispatch. No partial solution or feedback carried over.

Claude's conventional reverse query grouped Stop owners without checking whether their Loads existed. The shared rename wrote the correct set of keys but fetched an extra root for an orphan Stop. This repeats the [earlier fan-out failure](../pilot/README.md#what-failed). Only the first two checks passed before the failure. Eight were unobserved. Adding `join loads on loads.id=stops.load_id` after `from stops` in that one query made a diagnostic copy pass all eleven. The recorded grade and source remain unchanged.

One gap remains in the schedule. The conventional Claude code uses the Load's foreign keys for Profile and Preferences even when the corresponding Carrier or Customer is missing. A fixture with a dangling foreign key and a matching MongoDB row would distinguish that behavior from traversing through the matched SQL row. This was outside the scored observations.

## Reference runtime

The [managed allocation profile](#managed-allocation-profile) compares the two current storage layouts with conventional C#. [Phase profile and controlled variations](profile.md) examine the cost of sibling combinations, source round trips and dependency writes separately.

Cohesive took **4.3× as long for a replacement** and **3.7× as long for a 64-owner change** by median. The one-owner medians differed by 3.9 ms. Cohesive allocated about 28× as many managed bytes on rebuild. Both stacks issued the same MongoDB traffic. The conventional reference combines scalar SQL lookups in one join, while the adapter reads the tables separately. These measurements do not isolate how much time is due to SQL, relation execution or maintaining dependencies.

| Operation | Stack | Median ms (min–max) | Allocated MiB | SQL calls / rows | Mongo finds / documents |
| --- | --- | ---: | ---: | ---: | ---: |
| Replace 512 | Conventional | 170.8 (145.7–319.8) | 5.26 | 157 / 5,120 | 78 / 83 |
| Replace 512 | Cohesive | 736.6 (651.6–980.7) | 145.16 | 261 / 5,224 | 78 / 83 |
| Refresh 1 | Conventional | 7.7 (5.6–10.3) | 0.13 | 7 / 10 | 3 / 4 |
| Refresh 1 | Cohesive | 11.5 (9.9–64.9) | 0.63 | 9 / 13 | 3 / 4 |
| Refresh 64 | Conventional | 21.6 (18.9–25.4) | 0.73 | 25 / 640 | 12 / 17 |
| Refresh 64 | Cohesive | 80.8 (73.4–101.3) | 18.16 | 36 / 592 | 12 / 17 |

Median replacement throughput was about 2,997 and 695 Loads/s respectively using the median times. Median process peak RSS was 124.5 and 166.3 MiB. Allocation figures are medians. Call and row counts were constant across repeats. The first measurement attempt returned zero for peak RSS via .NET on macOS. We repeated the full series using the OS counter. An offline author session was still open on this machine. These are local measurements with substantial variation, particularly for small changes.

The [workload](benchmark/Program.cs) uses 512 Loads and pages of 20. Each Load has two children in each of four collections, giving 16 possible sibling combinations. All share a customer, carrier and equipment. Each fresh process first builds a publication and delivers both Facility changes. It then times a replacement backfill, a rename affecting one Load and a rename affecting 64 Loads, in that order. Source mutations occur outside the timer. A trigger records document inserts and updates inside it. After each operation the harness verifies exactly one such write per expected owner and reads all 512 documents against independent expectations.

The [six pairs](benchmark.json) alternate which stack runs first. Each process has fresh PostgreSQL and MongoDB databases on the same local Docker services. Timing includes the adapter's transactions, source access, storage and publication. Allocation counts are process-wide managed bytes during each call. Peak RSS covers the entire client process including warmup and verification. Database memory is excluded.

PostgreSQL counts come from pg_stat_statements for SELECTs from source tables, including key scans and reverse lookups on those tables. They exclude SDK dependency reads and other storage work. A joined SQL result counts as one row regardless of its column count. MongoDB counts come from completed finds and their returned documents. A nonzero cursor fails the measurement. These figures describe traffic for these queries, not a general measure of database cost.

### Independent collection follow-up

[SDK PR #728](https://github.com/cohesivesystems/cohesive/pull/728) avoids the sibling product on eligible pages. In [six balanced rounds](comparison.json), the candidate reduced median time by 49% for both replacement and the 64-owner refresh. Both operations were faster than the parent in every round. Rebuild allocations fell 84%. The candidate still took about twice as long as conventional C# on replacement. Single-owner times varied widely and show no clear benefit.

| Operation | Conventional | SDK parent | SDK candidate |
| --- | ---: | ---: | ---: |
| Replace 512, ms | 193.7 | 753.1 | 383.1 |
| Refresh 1, ms | 6.9 | 9.4 | 9.7 |
| Refresh 64, ms | 25.2 | 91.0 | 46.3 |
| Replace 512, allocated MiB | 5.41 | 145.64 | 23.84 |
| Refresh 1, allocated MiB | 0.14 | 0.64 | 0.24 |
| Refresh 64, allocated MiB | 0.75 | 18.48 | 3.12 |

These medians come from a separate series using each ordering of the three implementations once. Compare within this table. The [runner](compare.py) builds the same application source against [40ce9a2d](https://github.com/cohesivesystems/cohesive/commit/40ce9a2d1fe76987f0d0c68c001a3c277e226d59) and its [direct successor af089011](https://github.com/cohesivesystems/cohesive/commit/af08901184508ffac1f8fae18b85442777a84bcc) using project references. Conventional C# retains its package lock. The original packages, agent evidence and benchmark above remain unchanged.

Both SDK revisions passed all eleven checks and failed both negative controls as expected. Source calls and returned row counts matched across revisions. The timed data have complete lookups. A missing forward target can send the entire page through general evaluation, so the measured gains may shrink on sparse data. The scorer exercises missing targets separately. The candidate leaves SQL batching and dependency writes unchanged.

### PostgreSQL batching follow-up

[SDK PR #731](https://github.com/cohesivesystems/cohesive/pull/731) batches ready PostgreSQL reads and page writes. It keeps unchanged dependency rows when replacing a document. The [six new rounds](postgres-comparison.json) compare [af089011](https://github.com/cohesivesystems/cohesive/commit/af08901184508ffac1f8fae18b85442777a84bcc) with [bc52d657](https://github.com/cohesivesystems/cohesive/commit/bc52d657c47eba2392cb4c42240095887f59c60d) and conventional C# in all six orders. Compare medians within this series. Each SDK passed all eleven checks and rejected both controls before timing.

| Operation | Conventional | SDK parent | SDK candidate |
| --- | ---: | ---: | ---: |
| Replace 512, ms | 300.2 | 463.8 | 400.1 |
| Refresh 1, ms | 12.4 | 16.8 | 9.9 |
| Refresh 64, ms | 37.2 | 59.5 | 52.9 |
| Replace 512, allocated MiB | 5.11 | 23.69 | 21.93 |
| Refresh 1, allocated MiB | 0.13 | 0.23 | 0.23 |
| Refresh 64, allocated MiB | 0.72 | 3.07 | 2.85 |

The candidate beat its parent in all six rebuilds and all six single-owner refreshes. Median time fell 14% and 41% respectively. The 64-owner refresh was faster in four rounds, with a wide candidate range of 35–94 ms. That result is less certain. The single-owner median was below conventional C# but the candidate beat it in only four rounds. Six local samples per operation cannot establish a general latency advantage.

The two SDK versions made identical source queries by count and returned the same row counts. A rebuild still issued 261 source SELECTs versus 157 for conventional C# and allocated 4.3 times as much managed memory. Both used 78 MongoDB finds.

In a separate diagnostic run ([reproduction](postgres-diagnostics.json)), we counted each Npgsql command or batch once during the call using the command and batch tracing callbacks. A rebuild went from 375 to 141 driver calls, a single-owner rename from 16 to 8 and a 64-owner rename from 55 to 23. These counts exclude transaction control and do not measure network packets. The rebuild still inserted 5,696 dependencies. For the two renames, PostgreSQL reported 12 and 768 inserted dependencies on the parent and zero on the candidate. An [SDK integration test](https://github.com/cohesivesystems/cohesive/blob/bc52d657/src/Cohesive.Tests/Storage/Conformance/PostgresRootedTablesTests.cs) separately checks inserts and deletes on rename and reassignment.

The scorer now inspects each statement inside a batch with the same rules as standalone commands. Requalifying the locked packages reproduced all reference and control outcomes in both schedules. Only the observer digest changed. The original benchmark and sibling comparison use the [original qualification](https://github.com/cohesivesystems/cohesive-evals/blob/b7e5cca75bf6f9226a16ec2e020dc587cafb52b3/relations/sequence/materialized-view/twelve/qualified.json) and [original observer](https://github.com/cohesivesystems/cohesive-evals/blob/b7e5cca75bf6f9226a16ec2e020dc587cafb52b3/relations/sequence/materialized-view/scorer/Probe.cs).

### Root scan and allocation follow-up

[SDK PR #741](https://github.com/cohesivesystems/cohesive/pull/741) reads each ordered root page once and builds a nested document without copying the parent for each child collection. The [six balanced rounds](scan-comparison.json) compare [ab3f1c1e](https://github.com/cohesivesystems/cohesive/commit/ab3f1c1ee03d96dc191bb02a83b30f7283c9a1b6) with [67f325e7](https://github.com/cohesivesystems/cohesive/commit/67f325e72d4f7d510d8beb7eab20042f6b0175bb). The parent differs from the previous candidate only in the recovery example. Compare medians within this series. The two changes were measured together.

| Operation | Conventional | SDK parent | SDK candidate |
| --- | ---: | ---: | ---: |
| Replace 512, ms | 194.1 | 329.2 | 293.0 |
| Refresh 1, ms | 8.4 | 6.3 | 7.6 |
| Refresh 64, ms | 29.5 | 33.5 | 27.8 |
| Replace 512, allocated MiB | 5.34 | 21.96 | 16.82 |
| Refresh 1, allocated MiB | 0.13 | 0.23 | 0.22 |
| Refresh 64, allocated MiB | 0.73 | 2.88 | 2.24 |

The candidate was faster than the parent in five of six rebuilds. Median rebuild time fell 11% and managed allocation fell 23%. Rebuilds still took 1.51 times as long and allocated about 3.1 times as much as conventional C#. The single-owner median increased in both series, with three wins and three losses in the repeat. The 64-owner median improved in the repeat but moved the other way in the first series. These local timings give limited evidence about incremental latency. Both SDK revisions passed all eleven checks and failed both controls as expected.

The [first series](scan-overlap.json) overlapped the end of six-stage qualification in its opening rounds. We repeated all six orders with no concurrent qualification. In the first series, parent and candidate median rebuild times were 356 and 330 ms, with 22.14 and 16.62 MiB allocated. Single-owner medians were 8.5 and 11.0 ms, and 64-owner medians were 37.2 and 40.1 ms. The table above uses only the repeat.

The combined scan removes 26 source SELECTs and 512 returned rows per rebuild. The remaining difference is three statements per nonempty page. Conventional C# reads IDs and then joins Loads with Carrier, Customer, Equipment and EquipmentType. Cohesive reads Loads and issues four separate scalar lookups. Both read four child tables per page and check for an empty final page. Batching makes the statement count an imperfect measure of network cost.

For a scan that returns full rows, the scorer checks the ordered query, page limits, cursor sequence through the terminal empty scan and the owner IDs sent to Stops. Resume must start after B and fetch C, D, E and Z. Incremental checks still inspect exact root IDs and committed writes. The [previous qualification](https://github.com/cohesivesystems/cohesive-evals/blob/daa5f0ad393771ea04d4e7bfe579f6c70b6e02b4/relations/sequence/materialized-view/twelve/qualified.json) records the [batching scorer](https://github.com/cohesivesystems/cohesive-evals/tree/daa5f0ad393771ea04d4e7bfe579f6c70b6e02b4/relations/sequence/materialized-view/twelve/scorer). The locked references, fixtures and control outcomes remain unchanged.

### Scalar join follow-up

[SDK PR #742](https://github.com/cohesivesystems/cohesive/pull/742) left joins Carrier, Customer, Equipment and EquipmentType after limiting the Load page. All four child tables stay separate. The [six balanced rounds](joins-comparison.json) compare [67f325e7](https://github.com/cohesivesystems/cohesive/commit/67f325e72d4f7d510d8beb7eab20042f6b0175bb) and [684ed4e0](https://github.com/cohesivesystems/cohesive/commit/684ed4e0407e5be23debcfd42ede8332c2639f6b). The references, workload and benchmark runner are unchanged. Compare medians within this series.

**Keep #741 as the baseline.** Both revisions passed all eleven obligations and failed both negative controls at the expected checks. The joins reduced statement counts but yielded no local speedup. The candidate was slower in four of six rebuilds, all six single-owner refreshes and four of six 64-owner refreshes. The small rebuild difference is within the variation across runs.

| Operation | Conventional | SDK parent | Joined candidate |
| --- | ---: | ---: | ---: |
| Replace 512, ms | 125.6 | 216.8 | 218.5 |
| Refresh 1, ms | 4.6 | 5.2 | 5.8 |
| Refresh 64, ms | 18.0 | 23.3 | 24.3 |
| Replace 512, allocated MiB | 5.40 | 16.82 | 17.06 |
| Refresh 1, allocated MiB | 0.137 | 0.219 | 0.224 |
| Refresh 64, allocated MiB | 0.77 | 2.25 | 2.28 |
| Replace 512, source SELECTs | 157 | 235 | 131 |
| Refresh 1, source SELECTs | 7 | 9 | 5 |
| Refresh 64, source SELECTs | 25 | 36 | 20 |

Each nonempty page saves four SQL lookups. On a rebuild the candidate runs 26 sets of five source SELECTs plus one terminal scan. Conventional C# also reads the root IDs separately on each page. The joined rows now repeat the shared target columns once per Load, so the lower count of result rows does not establish a reduction in bytes. MongoDB traffic stayed at 78 finds and 83 returned documents on both SDK revisions. This fixture measures short scalar fields with extensive sharing. Wider fields or different key distributions could change the tradeoff.

The observer checks the bounded root scan inside a join independently of the outer projection, alias and overflow expression. Every scan must expose the expected cursor sequence, including the terminal empty scan. An unsupported scan shape stops qualification. The scorer checks page owners from root lookups or, for full-row scans, the Stop queries. The [previous qualification](https://github.com/cohesivesystems/cohesive-evals/blob/24f43c704875d3a25f75e5317917182149dfb70a/relations/sequence/materialized-view/twelve/qualified.json) retains the [earlier observer](https://github.com/cohesivesystems/cohesive-evals/blob/24f43c704875d3a25f75e5317917182149dfb70a/relations/sequence/materialized-view/scorer/Probe.cs). The locked references and negative controls reproduced their prior outcomes.

A separate diagnostic ran parent, candidate, candidate, parent with Npgsql command and batch callbacks and PostgreSQL planning statistics enabled. Counting each batch once, a rebuild used 115 driver calls on the parent and 89 on the candidate. The difference was only one call per page because the parent already batches ready lookups. Source planning took 2.3–3.7 ms on the parent and 5.5–5.8 ms on the candidate. Across all four rebuilds, executing source SELECTs took 5.3–7.4 ms while the dependency reconciliation statement took 55–64 ms. These are server execution times, excluding client and network costs. This diagnostic suggests profiling dependency writes on fresh generations next. Results may differ with more network latency.

### Scalar join review rerun

The [review revision](https://github.com/cohesivesystems/cohesive/commit/46e8753d5294ffc56c329d2c2b9c71a996d73b87) skips ambiguous scalar bindings during join planning and falls back to table reads when admission requests differ from the captured keys or exceed the available budget. The [new six-round series](joins-review.json) uses the same #741 baseline as the original comparison. Both SDK revisions passed all eleven checks and rejected the missing-type and stale-owner controls at the expected checks.

| Operation | Conventional median ms | #741 median ms | Revised #742 median ms | Source SELECTs, #741 → #742 |
| --- | ---: | ---: | ---: | ---: |
| Replace 512 | 206.97 | 271.84 | 281.48 | 235 → 131 |
| Refresh 1 | 6.85 | 7.76 | 8.75 | 9 → 5 |
| Refresh 64 | 21.62 | 33.45 | 34.15 | 36 → 20 |

Keep #741 as the baseline. The revised joins took longer in four of six rebuilds, four of six single-owner refreshes and three of six group refreshes. Timings varied considerably across rounds, especially for group refreshes. All three arms ran slower than in the original series, so compare revisions within each series. The reduction in SQL statements replicated. A latency benefit remains unproven.

### Fresh generation follow-up

[SDK PR #745](https://github.com/cohesivesystems/cohesive/pull/745) branches directly from [#741](https://github.com/cohesivesystems/cohesive/pull/741), excluding the scalar joins. During the first scan of a new generation, documents and dependency rows are inserted directly. A resumed build can have replayed rows beyond its cursor. It still reconciles dependencies, as do live refreshes and replay. Each page commits with its checkpoint. Storage, foreign keys and indexes are unchanged.

The [first series](fresh-comparison.json) and [repeat](fresh-repeat.json) each ran all six orders of conventional C#, [67f325e7](https://github.com/cohesivesystems/cohesive/commit/67f325e72d4f7d510d8beb7eab20042f6b0175bb) and [fcef247e](https://github.com/cohesivesystems/cohesive/commit/fcef247e6e2afed8cb34667eaf56c820d9a13d97). The small first difference prompted the repeat. Compare medians within each series. Both SDK revisions passed all eleven obligations and rejected both controls in both series. Source traffic matched across revisions.

| Series | Operation | Conventional | SDK parent | Fresh inserts |
| --- | --- | ---: | ---: | ---: |
| First | Replace 512, ms | 164.1 | 263.0 | 258.7 |
| Repeat | Replace 512, ms | 230.8 | 289.2 | 279.5 |
| First | Replace 512, allocated MiB | 5.40 | 16.71 | 16.67 |
| Repeat | Replace 512, allocated MiB | 5.24 | 16.82 | 16.78 |
| First | Refresh 1, ms | 6.5 | 7.3 | 8.2 |
| Repeat | Refresh 1, ms | 8.4 | 7.9 | 8.2 |
| First | Refresh 64, ms | 24.0 | 34.7 | 32.1 |
| Repeat | Refresh 64, ms | 31.0 | 30.3 | 33.9 |

The candidate rebuilt faster in four of six rounds in each series. Median rebuild time fell 1.6% and 3.4%. The differences are small relative to local timing variation. Single-owner medians rose in both series and the 64-owner comparison changed direction. Incremental operations use the same reconciliation statements on both revisions. These samples do not establish a reliable end-to-end speedup.

#### Where dependency insert time goes

In separate instrumented rebuilds on the same workload, the dependency statement inserted 5,696 rows on each revision. Across two runs per revision in parent, candidate, candidate, parent order, PostgreSQL reported 3.5–4.3 ms planning and 64–74 ms executing reconciliation. Direct insertion took 0.5–0.6 ms planning and 56–61 ms executing. These measurements include server-side work on the dependency statement only.

A separate [EXPLAIN ANALYZE diagnostic](dependency-insert-plan.txt) copied the 5,696 dependencies of one completed candidate build into a temporary source table. Each trial inserted that set into an empty destination in one transaction and rolled it back. With the normal persistent table, PostgreSQL recorded 5,696 foreign-key trigger calls taking 33.6 of 46.8 ms and 33.3 of 45.7 ms. Temporary destinations took about 1 ms without indexes, 8 ms with the primary key and 10 ms with both indexes. Temporary and persistent tables differ in logging and buffer usage. The trigger timings come directly from the persistent table's plans. This single-statement diagnostic excludes page boundaries and does not measure an entire backfill.

### Dependency persistence per root

[Issue #226](https://github.com/cohesivesystems/cohesive-evals/issues/226) compares two logged PostgreSQL layouts on the same 5,696 dependencies from a validated 512-Load build at #741. The [SQL experiment](dependencies.sql) copies the current table and indexes for the edge layout. The owner layout stores a sorted array of length-prefixed input and lookup pairs per root, with a GIN index for containment. GIN fast updates are off so the write includes index maintenance. Both layouts reference the same documents with a cascading foreign key.

**Grouping by root reduced median insert execution by 63%** and cut foreign-key calls from 5,696 to 512. Trigger time fell from 33.48 to 3.37 ms. The owner layout inserted faster in all six rounds. The 64-owner lookup took longer in all six. Planning also cost more for every reverse lookup size.

| Operation | Edge execution ms | Owner execution ms | Edge planning ms | Owner planning ms |
| --- | ---: | ---: | ---: | ---: |
| Insert 26 pages | 46.656 | 17.053 | 0.287 | 0.785 |
| Reconcile 20 unchanged roots | 0.396 | 0.354 | 0.121 | 0.040 |
| Change one lookup on that page | 1.042 | 0.394 | 0.090 | 0.033 |
| Find 1 owner | 0.023 | 0.024 | 0.091 | 0.150 |
| Find 64 owners | 0.060 | 0.219 | 0.079 | 0.193 |
| Find 512 owners | 0.365 | 0.304 | 0.398 | 0.995 |

The table gives medians of [per-round totals](dependencies.json) from EXPLAIN ANALYZE. One warmup preceded six measured rounds alternating layout order. The input is a temporary copy of the actual dependency set. Each insert reads a page of up to 20 roots. The owner timing includes grouping and encoding. The edge timing measures direct insertion without reconciliation on an empty destination. Reverse queries use a single key and ordered pages of 20 including a final empty read. Cursors come from the source. The checks compare every reverse owner set, verify exact membership after changing a key, reject an orphan, and confirm cascade and rollback. Both test tables disappear on rollback.

These are server timings within one transaction. They exclude client work, network traffic, page commits and document writes. They do not estimate total backfill latency. The test has one generation and every root has dependencies. The owner upsert would need explicit handling for roots that lose their last dependency. Before adopting a new schema, test that case, high fan-out, multiple generations, migration and restart recovery in the SDK. Keep #741 as the baseline.

To reproduce, run `python3.13 twelve/dependencies.py /tmp/new-dependency-run /path/to/cohesive` from the materialized-view directory with the same prerequisites as the comparison. The [runner](dependencies.py) builds #741 from its pinned revision and verifies the original workload before measuring storage.

### Opt-in grouped SDK storage

[SDK #749](https://github.com/cohesivesystems/cohesive/pull/749) tests the [per-root layout](#dependency-persistence-per-root) end to end. Both [the first run](grouped-comparison.json) and [the repeat](grouped-repeat.json) cover all six orderings of conventional C#, [#741](https://github.com/cohesivesystems/cohesive/commit/67f325e72d4f7d510d8beb7eab20042f6b0175bb) and [the grouped SDK](https://github.com/cohesivesystems/cohesive/commit/f9d7669f83774873e34fd7e3f35ce84686ce9110). Each SDK passed all eleven obligations and failed the missing-type and stale-owner controls at the intended checks. Only the candidate adds `.GroupDependenciesByRoot()` to the frozen binding. The comparison excludes scalar joins and the fresh-generation shortcut.

**The grouped SDK rebuilt faster in all twelve paired rounds.** Median rebuild latency fell 17.3% and 19.9%. Conventional C# remained faster. Single-owner latency rose about 2% in both series. The 64-owner improvement shrank from 10.6% to 0.7% on repeat, with the grouped version faster in only three of the six repeat rounds. These local results support a rebuild benefit. They do not establish a general refresh benefit. Compare within each series because host timings varied.

| Series | Median latency, ms | Conventional | #741 v3 | #749 v4 |
| --- | --- | ---: | ---: | ---: |
| First | Rebuild 512 | 147.76 | 223.42 | 184.66 |
| Repeat | Rebuild 512 | 123.52 | 218.37 | 174.86 |
| First | Refresh 1 | 4.87 | 5.52 | 5.63 |
| Repeat | Refresh 1 | 4.53 | 5.08 | 5.19 |
| First | Refresh 64 | 18.33 | 25.20 | 22.53 |
| Repeat | Refresh 64 | 17.40 | 21.97 | 21.81 |

After timing, each SDK database showed 5,696 memberships. The v3 baseline stored 5,696 dependency rows. The v4 candidate stored 512. Both use a document foreign key and the same source reads. The [separate diagnostic](grouped-diagnostics.json) counted 115 driver calls per rebuild for both. PostgreSQL execution of dependency writes fell from 55.8–57.5 ms to 22.8–23.1 ms. Neither layout rewrote dependency rows during the measured refreshes. For 64 owners, the dependency reconciliation statement took 2.41–2.43 ms on v3 and 0.89–0.91 ms on v4. This work is separate from finding owners, which was slower for that group in the SQL-only probe.

The SDK [integration tests](https://github.com/cohesivesystems/cohesive/blob/f9d7669f83774873e34fd7e3f35ce84686ce9110/src/Cohesive.Tests/Storage/Conformance/PostgresRootedGroupedTests.cs) cover a failed migration with v3 recovery, a pending generation and receipt across a successful migration and reconnect, loss of the last key, deletion, and a 512-owner lookup. The timing series uses fresh stores and excludes migration. The layout is schema-wide. The [offline migration](https://github.com/cohesivesystems/cohesive/blob/f9d7669f83774873e34fd7e3f35ce84686ce9110/eng/examples/load-search/README.md#experimental-dependency-storage) requires stopping all workers and has no in-place downgrade. V3 remains the default.

To reproduce the timed series, use the following command from the materialized-view directory. Repeat with a fresh output directory. For the separate diagnostic, append `--diagnose` and use another fresh directory.

```sh
python3.13 twelve/compare.py /tmp/grouped-run /path/to/cohesive f9d7669f83774873e34fd7e3f35ce84686ce9110 --baseline 67f325e72d4f7d510d8beb7eab20042f6b0175bb --grouped
```

### Independent grouped implementation

[SDK #751](https://github.com/cohesivesystems/cohesive/pull/751) independently tested the same storage idea using a single array overlap predicate for all changed keys and the unchanged application binding. Use [#749](https://github.com/cohesivesystems/cohesive/pull/749) for further evaluation. Its explicit migration preserves table grants and leaves existing stores on v3. The #751 prototype replaces the dependency table automatically at initialization. Neither migration ran on a deployed store.

In [six balanced rounds](overlap-owners.json), #751 rebuilt 512 loads faster than #741 in every pair. Median latency dropped 20.4% from 232.56 to 185.14 ms. Conventional C# took 133.44 ms. Both SDKs allocated 16.82 MiB. Single-owner medians moved from 5.51 to 5.34 ms and 64-owner medians from 24.04 to 23.46 ms, with only three wins in six pairs for 64 owners. Both SDKs passed the eleven checks and failed both controls as expected.

The [separate diagnostic](overlap-owners-diagnostics.json) recorded 115 driver calls per rebuild for both SDKs. Across 26 dependency statements, inserted rows fell from 5,696 to 512 and execution fell from 61.4–61.7 to 24.4–24.6 ms. This runner predates the post-run membership count. Compare each prototype against its paired baseline. These runs do not isolate the effect of the reverse query or establish that either prototype is faster than the other.

To reproduce, use the [runner at 1c1f5c8](https://github.com/cohesivesystems/cohesive-evals/tree/1c1f5c8f7ba8aa136b8a2664d4f63f9d876c4797/relations/sequence/materialized-view/twelve) with the baseline command above, candidate `a854723863958b889e7506f749d254680a439a44` and no `--grouped` flag. Append `--diagnose` in a fresh output directory for the traced run.

### Grouped storage at larger scale

[Issue #228](https://github.com/cohesivesystems/cohesive-evals/issues/228) crosses load count with stops per load. At five stops, a full 20-load page hits the 100-row source limit. Each additional stop has a distinct facility. The first 64 loads share one facility, the first load alone uses another, and every load except the first uses the broad refresh target. Repeated visits to that target still require one refresh per owner.

**Grouped storage rebuilt faster in 22 of 24 pairs and refreshed the broad target faster in 21 of 24.** The largest workload had 28,736 logical memberships in both stores. V4 stored them in 2,048 rows. Conventional C# had the lowest median latency for every operation and shape. Rebuild allocations on the largest shape were 24.71 MiB for conventional C#, 81.51 MiB for #741 and 81.48 MiB for #749.

The [72 timed runs](grouped-scale.json) use all six orders of the three arms per shape. The table shows median milliseconds. The last column counts paired rounds where #749 was faster than #741. The broad refresh updates 511 or 2,047 loads.

| Loads | Stops per load | Operation | Conventional | #741 v3 | #749 v4 | Faster pairs |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 512 | 2 | Rebuild | 141.44 | 244.26 | 204.51 | 6/6 |
| 512 | 2 | Refresh 1 | 5.29 | 6.99 | 5.79 | 4/6 |
| 512 | 2 | Refresh 64 | 18.49 | 49.55 | 22.85 | 6/6 |
| 512 | 2 | Broad refresh | 131.60 | 257.31 | 136.97 | 5/6 |
| 512 | 5 | Rebuild | 172.63 | 262.63 | 222.78 | 4/6 |
| 512 | 5 | Refresh 1 | 5.36 | 8.36 | 7.77 | 3/6 |
| 512 | 5 | Refresh 64 | 21.03 | 66.20 | 26.94 | 6/6 |
| 512 | 5 | Broad refresh | 126.44 | 399.75 | 171.58 | 6/6 |
| 2,048 | 2 | Rebuild | 459.02 | 808.03 | 642.80 | 6/6 |
| 2,048 | 2 | Refresh 1 | 4.58 | 5.02 | 5.36 | 3/6 |
| 2,048 | 2 | Refresh 64 | 16.39 | 25.29 | 18.09 | 5/6 |
| 2,048 | 2 | Broad refresh | 459.05 | 694.96 | 477.82 | 4/6 |
| 2,048 | 5 | Rebuild | 468.11 | 1,024.75 | 579.57 | 6/6 |
| 2,048 | 5 | Refresh 1 | 4.51 | 14.75 | 5.78 | 5/6 |
| 2,048 | 5 | Refresh 64 | 16.17 | 147.00 | 19.18 | 6/6 |
| 2,048 | 5 | Broad refresh | 432.91 | 4,137.37 | 478.63 | 6/6 |

Each fresh process warms all four operations, then measures them in order. Each step checks exactly which documents were written and compares every document to independently generated expected values. SQL and MongoDB source traffic matched across the SDK layouts within each shape and operation. Both SDKs passed the original eleven checks and rejected both controls before timing. Migration is outside this workload.

The new broad refresh also runs during warmup. This changes database history relative to the earlier three-operation series. Compare within this series. The six v3 broad refreshes on the largest shape ranged from 648 to 4,330 ms. The v4 range was 408 to 711 ms. The measurements cover fresh local databases.

#### Planner sensitivity at 2,048 loads and five stops

The [separate diagnostic](grouped-scale-diagnostics.json) ran each SDK twice per policy in opposite orders. One policy let PostgreSQL maintain its own statistics. The other ran `ANALYZE cohesive_root_dependencies` before each measured operation, excluding that maintenance from the counters. Both layouts used 104 reverse queries to return 2,047 owners and 103 reconciliation statements. Neither rewrote any unchanged dependencies. The table gives PostgreSQL execution time ranges in milliseconds for that broad refresh.

| Statistics policy | #741 find owners | #749 find owners | #741 reconcile | #749 reconcile |
| --- | ---: | ---: | ---: | ---: |
| Automatic | 2.09–2.29 | 30.21–31.79 | 241.43–242.08 | 30.05–30.60 |
| Explicit ANALYZE | 2.20 | 48.75–50.95 | 37.21–39.01 | 29.81–30.14 |

With refreshed statistics the v3 reconciliation cost fell substantially, and v3 spent less time across these two statements combined. The v4 reverse lookup cost more under both policies. For rebuilds, v4 dependency writes took 91–94 ms across policies versus 366–507 ms on v3. The trace did not reproduce the full multi-second gap in the uninstrumented runs. It measures a subset of server work and cannot establish how much of the client latency difference planner statistics explain.

Keep grouping opt-in. Rebuild-heavy workloads are the strongest candidates. For workloads dominated by shared-key changes, measure end-to-end latency on a long-lived store with representative planner statistics before switching.

From the materialized-view directory use a fresh path for each invocation. The [timing revision](https://github.com/cohesivesystems/cohesive-evals/commit/2040e31981df448af8843de52f898475aff7141d) predates the extra diagnostic counters. The current runner supports both schedules.

```sh
python3.13 twelve/compare.py /tmp/grouped-scale /path/to/cohesive f9d7669f83774873e34fd7e3f35ce84686ce9110 --baseline 67f325e72d4f7d510d8beb7eab20042f6b0175bb --grouped --scale
python3.13 twelve/compare.py /tmp/grouped-trace /path/to/cohesive f9d7669f83774873e34fd7e3f35ce84686ce9110 --baseline 67f325e72d4f7d510d8beb7eab20042f6b0175bb --grouped --scale --diagnose
```

### Sustained updates after ANALYZE

[Issue #229](https://github.com/cohesivesystems/cohesive-evals/issues/229) follows the planner diagnostic with [18 client runs](grouped-sustained.json). Each of the six rounds uses a different order of conventional C#, #741 (v3) and opt-in #749 (v4). Each process starts with fresh PostgreSQL and MongoDB databases, backfills 2,048 loads with five stops each, runs one warmup cycle and issues one database-wide `ANALYZE`. The same published view then handles eight measured cycles without a forced statistics refresh or intervening rebuild.

Each cycle moves the third stop of 20 loads to different facilities, rotating through four cohorts. Each move is followed by renaming the vacated facility and its replacement. The expected write counts are one, zero and one. Three further renames affect one, 64 and 2,047 loads respectively. That makes 504 timed changes and 17,216 document writes per process. Only `ApplyAsync` is timed. Source mutations and verification happen outside the timer.

A trigger records the exact multiset of written roots for every event. The fixture checks the first affected document after every nonempty event, then compares all 2,048 documents with independently constructed expectations both before and after a final rebuild. Both SDKs must retain 28,736 memberships through warmup, churn and rebuild.

All 18 runs passed. PostgreSQL initially estimated exactly 2,048 loads, 10,240 stops and the correct dependency row counts in every applicable run. After churn the dependency table including indexes occupied 11.27–11.28 MiB on v3 and 6.69–6.75 MiB on v4.

Times below are milliseconds. Compute a mean per operation within each process, then take the median across six processes per arm. The cycle row sums all 63 calls per cycle before averaging. The eight cycles share state and are repeated observations within a run.

| Change | Conventional C# | #741 v3 | #749 v4 |
| --- | ---: | ---: | ---: |
| Reassign stop | 4.87 | 7.67 | 5.46 |
| Rename vacated facility | 1.07 | 1.88 | 1.43 |
| Rename new facility | 5.75 | 7.30 | 5.33 |
| Rename fixed single-owner facility | 6.07 | 6.92 | 4.97 |
| Rename 64-owner facility | 21.52 | 27.81 | 21.63 |
| Rename 2,047-owner facility | 550.55 | 678.60 | 591.34 |
| Full cycle | 821.96 | 1,050.06 | 861.55 |

**Keep grouping opt-in.** The median cycle was 18% shorter with v4 than v3 and 5% longer than conventional C#. The broad refresh accounted for most of a cycle. Its earlier multi-second gap did not recur at the median. The workload, maintenance and observation schedule all changed, so this comparison cannot isolate the effect of planner statistics.

| Execution order (C means conventional) | C ms/cycle | v3 ms/cycle | v4 ms/cycle |
| --- | ---: | ---: | ---: |
| C, v3, v4 | 740 | 1,125 | 819 |
| C, v4, v3 | 796 | 975 | 805 |
| v3, C, v4 | 848 | 1,696 | 904 |
| v3, v4, C | 857 | 1,445 | 782 |
| v4, C, v3 | 753 | 723 | 1,251 |
| v4, v3, C | 908 | 951 | 1,374 |

V4 won four pairs and lost both rounds where it ran first, by 73% and 45%. Those were also the last two rounds, so order and time are confounded. Comparing the first two cycles with the last two, median cycle times fell from 895 to 724 ms for C#, 1,056 to 1,028 ms for v3 and 957 to 838 ms for v4. These short, serial, synthetic runs cannot establish long-term maintenance costs or production latency. A repeat with randomized order across multiple balanced blocks would test whether the reversal persists.

From the materialized-view directory run

```sh
python3.13 twelve/compare.py /tmp/grouped-sustained /path/to/cohesive f9d7669f83774873e34fd7e3f35ce84686ce9110 --baseline 67f325e72d4f7d510d8beb7eab20042f6b0175bb --grouped --sustained
```

### Managed allocation profile

**Start with the two projections of each parent and child.** On the 512-load fixture, projecting independent collections and assembling nested results together account for about 5 MiB per SDK rebuild. The two storage layouts have nearly identical managed allocation totals. The [earlier phase profile](profile.md) describes a different SDK revision that still produced a Cartesian product.

| MiB per warmed rebuild | Conventional | #741 v3 | #749 grouped v4 |
| --- | ---: | ---: | ---: |
| Mean process allocation counter | 5.06 | 16.48 | 16.52 |
| Sampled independent collections | — | 2.65 | 2.55 |
| Sampled nested assembly | — | 2.34 | 2.48 |
| Sampled input binding | — | 2.69 | 2.81 |
| Sampled lookup preparation | — | 1.95 | 1.92 |
| Sampled PostgreSQL adapter | — | 0.88 | 0.75 |
| Sampled MongoDB, Npgsql and JSON | 3.47 | 3.29 | 3.35 |
| Sampled application reference | 1.58 | 0.01 | <0.01 |
| Remaining samples including model conversion and other SDK work | 0.00 | 2.72 | 2.68 |

[IndependentCollections.TryProject](https://github.com/cohesivesystems/cohesive/blob/67f325e72d4f7d510d8beb7eab20042f6b0175bb/src/Cohesive.Relations/Authoring/IndependentCollections.cs#L109-L150) creates a dictionary of intermediate slots. [NestedQueryResultAssembler.Project](https://github.com/cohesivesystems/cohesive/blob/67f325e72d4f7d510d8beb7eab20042f6b0175bb/src/Cohesive.Relations/Execution/NestedQueryResultAssembler.cs#L126-L138) then copies selected values into a dictionary keyed by output field name. This path handles 512 parents and 4,096 children per rebuild. On #741 the two Project methods account for about 1.54 and 1.08 MiB respectively, **already included** in the first two sampled rows. The first experiment should write output fields directly from bound slots where the mapping permits. Retain missing-field, identity, conflict, ordering and shape checks. The output still needs storage, so these figures do not predict the savings.

The next two areas are [binding source records](https://github.com/cohesivesystems/cohesive/blob/67f325e72d4f7d510d8beb7eab20042f6b0175bb/src/Cohesive.Relations/Execution/RelationQueryInMemorySources.cs#L216-L251) and [preparing reverse dependencies](https://github.com/cohesivesystems/cohesive/blob/67f325e72d4f7d510d8beb7eab20042f6b0175bb/src/Cohesive.Relations/Authoring/RootedPage.cs#L190-L214). Samples include observation arrays, hash set entries and the backing arrays for RootDependency. Grouping rows in PostgreSQL leaves the in-memory membership work in place.

#### Reproduce the allocation profile

Run from the materialized-view directory with the comparison prerequisites, .NET 10 and an SDK clone containing both commits from [the grouped comparison](grouped-comparison.json). The [trace reader](allocations/Program.cs) uses TraceEvent 3.2.8. Use a fresh path outside the checkout. Keep raw traces local because they can include process and database details.

```sh
python3.13 twelve/allocations.py /tmp/new-allocation-run /path/to/cohesive
```

The [runner](allocations.py) instruments disposable copies of the benchmark. It runs conventional, #741 and #749 in fresh processes, then reverses the order. Each process warms up with a rebuild and two refreshes, then repeats ten rebuilds of 512 loads with two stops per load and 20 loads per page. Every rebuild checks the exact written roots and all documents outside the allocation window. Each SDK database finishes with 5,696 memberships. This diagnostic excludes migration and model calls.

[Recorded results](allocations.json) retain each process-wide GC.GetTotalAllocatedBytes delta, the sampled bytes per window and the top three methods and types per group. Means use 20 rebuilds per arm. Repeated rebuilds allocate slightly less than the first measured one, which explains why the means differ from the single-rebuild timing runs. The counter measures allocation volume. Retained memory was outside the scope of this run.

Each EventPipe GC allocation tick assigns the bytes since the previous sampling point to the first recognized stack frame from the leaf outward. The sampled type is the allocation that triggered the tick. Framework helpers, inlining and boundary effects make individual estimates approximate. A dash means the conventional arm has no matching SDK frame. No events were reported lost. In each process the sum of sampled bytes was within 0.3% of the counter total. This measures coverage. Attribution to individual frames remains approximate. Use the separate untraced runs for latency.

### Direct projection of independent collections

[SDK #756](https://github.com/cohesivesystems/cohesive/pull/756) compiles each output field and grouping key to a position in a page-local buffer. A 512-load rebuild avoids one intermediate field dictionary for each of 512 parents and 4,096 children. Each output still owns its final dictionary.

[First series](projection-comparison.json) and [repeat](projection-repeat.json) each used all six orderings of conventional C#, #741 and [the candidate](https://github.com/cohesivesystems/cohesive/commit/461605371e3a97efc01042bb33986a7349f94876). The application and the v3 database layout stayed fixed. Both SDK revisions passed all eleven checks and rejected the skipped type update at `chain` and the skipped move at `move`. Both issued the same source reads.

**Rebuild allocation dropped 8.7% in both series.** The candidate allocated less in all 12 paired rebuilds, although it still allocated 15.35 MiB against 5.40 MiB conventional. Rebuild and 64-owner refresh latency changed direction on repeat. Single-owner refresh latency rose 6.0% and 8.4% at the median and the candidate was slower in eight of twelve pairs. The repeat had substantial timing variation across all three arms. The [sustained follow-up](#sustained-refreshes-with-direct-projection) checks whether the same pattern persists after warmup.

| Series | Operation | Conventional ms | #741 ms | #756 ms | #741 MiB | #756 MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| First | Rebuild 512 | 139.95 | 238.51 | 240.99 | 16.818 | 15.354 |
| First | Refresh 1 | 5.04 | 5.46 | 5.79 | 0.218 | 0.217 |
| First | Refresh 64 | 19.68 | 23.95 | 25.57 | 2.253 | 2.071 |
| Repeat | Rebuild 512 | 192.63 | 276.29 | 272.27 | 16.816 | 15.354 |
| Repeat | Refresh 1 | 6.70 | 6.47 | 7.01 | 0.219 | 0.217 |
| Repeat | Refresh 64 | 22.60 | 31.15 | 28.87 | 2.238 | 2.048 |

The table reports untraced medians. The [separate allocation profile](projection-allocations.json) repeated 20 verified rebuilds per arm across six processes. Mean process allocations were 5.12 MiB conventional, 16.48 MiB on #741 and 15.06 MiB on #756. The combined samples for independent collections and nested assembly fell from 4.97 to 3.53 MiB. Combine the two categories because the final dictionary now originates in the independent collection code. Input binding stayed near 2.80 MiB. No trace events were reported lost. Both SDKs retained 5,696 dependency memberships.

To reproduce, run the [baseline comparison](#sdk-comparison-baseline) twice with candidate `461605371e3a97efc01042bb33986a7349f94876`, using fresh output paths and no storage flag. For the traced run, use `python3.13 twelve/allocations.py /tmp/new-projection-profile /path/to/cohesive --projection`. This selects the SDK pair recorded in the first series and checks v3 storage for both.

#### Sustained refreshes with direct projection

The two short series above raised a question about single-owner latency. [Eighteen sustained runs](projection-sustained.json) compared #756 directly with #741, both on v3. The [sustained schedule](#sustained-updates-after-analyze) reuses one analyzed store for eight cycles per process with 2,048 loads and five stops each. It differs from the 512-load, two-stop fixture in scale, warmup and source churn. Each of the six rounds used a different order of the three arms.

**The fixed single-owner slowdown did not recur here.** Each SDK was faster in three rounds. The median difference was under 0.01 ms. Renaming the new facility just after a move also showed similar medians. The full cycle favored #756 in five pairs, but the candidate-to-baseline cycle ratios ranged from 0.78 to 1.28. The most consistent reason to consider #756 remains lower allocation volume.

| Change | Conventional ms | #741 ms | #756 ms | Pairs faster on #756 |
| --- | ---: | ---: | ---: | ---: |
| Reassign stop | 4.68 | 5.53 | 5.32 | 4/6 |
| Rename vacated facility | 1.01 | 1.34 | 1.32 | 4/6 |
| Rename new facility | 5.49 | 5.25 | 5.23 | 5/6 |
| Rename fixed single-owner facility | 5.72 | 5.07 | 5.06 | 3/6 |
| Rename 64-owner facility | 20.61 | 20.33 | 20.33 | 4/6 |
| Rename 2,047-owner facility | 534.98 | 552.73 | 531.49 | 5/6 |
| Full cycle | 780.90 | 815.18 | 794.51 | 5/6 |

Each entry is the median of six process means. Each process verified 504 changes, exactly 17,216 document writes and all 2,048 final documents before and after rebuilding. Both SDK arms retained 28,736 dependency memberships. Both passed the eleven qualification checks and rejected both negative controls. To reproduce, append `--sustained` to the direct projection comparison command with a fresh output directory. Leave `--grouped` off.

### Input binding and root evidence

[SDK #759](https://github.com/cohesivesystems/cohesive/pull/759) branches directly from #741. It sizes the owned snapshot and identity set from bounded arrays and lists, transfers the full buffer to immutable storage and delays sorted root evidence until canonical evaluation needs it. For example, a page of 40 stops can populate one snapshot array without intermediate growth or a final copy. The original projection and v3 storage stay in place.

**The candidate allocated less in all six pairs for each operation.** [Six balanced rounds](inputs-comparison.json) show 9.7% lower median rebuild allocations and 9.8% lower allocations on a 64-owner refresh. The candidate was faster in four pairs for those two modes and three for single-owner refreshes. The small latency differences are sensitive to run order and variation. Both SDKs passed all eleven checks, rejected both negative controls and made the same source reads.

| Median | Conventional ms | #741 ms | #759 ms | Conventional MiB | #741 MiB | #759 MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rebuild 512 | 199.22 | 291.51 | 284.92 | 5.405 | 16.822 | 15.185 |
| Refresh 1 | 7.76 | 7.99 | 7.89 | 0.135 | 0.219 | 0.214 |
| Refresh 64 | 27.43 | 33.94 | 32.62 | 0.729 | 2.253 | 2.033 |

The [separate trace](inputs-allocations.json) covered 60 verified rebuilds. Mean process allocations were 5.07 MiB conventional, 16.35 MiB on #741 and 14.84 MiB on #759. Samples attributed to input binding fell from 2.60 to 1.33 MiB per rebuild. Within that category, the Bind method fell from about 1.74 to 0.68 MiB. Both SDKs retained 5,696 dependency memberships and the reader reported no lost events. The [sampling limitations](#reproduce-the-allocation-profile) apply to individual methods.

Use the [baseline command](#sdk-comparison-baseline) with candidate `6127d9aae3c9fdc4b24c6292e08aef74d29f36a4` and no flags. Then run `python3.13 twelve/allocations.py /tmp/new-inputs-profile /path/to/cohesive --inputs` in a fresh directory. The profile uses the two SDK commits pinned in the timing report. These runs do not measure #759 combined with direct projection or grouped storage.

## Combined SDK results

[SDK #764](https://github.com/cohesivesystems/cohesive/pull/764) combines [grouped storage](#opt-in-grouped-sdk-storage), [direct projection](#direct-projection-of-independent-collections) and [input snapshot sizing](#input-binding-and-root-evidence) on [#741](https://github.com/cohesivesystems/cohesive/commit/67f325e72d4f7d510d8beb7eab20042f6b0175bb). The only application edit is calling `.GroupDependenciesByRoot()` before `.Open(...)` in the candidate. Both SDKs passed all eleven checks. Skipping the equipment type update failed at `chain` and skipping the owner move failed at `move`. The new runs compare the three changes together. They cannot isolate each change's contribution.

**Keep #741 as the baseline and grouping opt-in.** #764 reduced median rebuild allocations 17.9% in both series and rebuilt faster in 10 of 12 pairs against #741. Conventional C# still rebuilt faster than #764 in 11 of 12 pairs. Short refresh timings varied across series. The sustained update cycle was 12.6% slower at the median on #764 and slower in every pair against #741.

### Short runs with 512 loads

The [first series](combined-comparison.json) and [repeat](combined-repeat.json) each used all six orders of conventional C#, #741 and [the combined revision](https://github.com/cohesivesystems/cohesive/commit/bdad3ebdb23c3c612f9a26e6e828d73c7ef90177). Each fresh process measured a warmed rebuild and two facility refreshes. The SDKs returned the same source row counts with the same query counts and retained 5,696 memberships, stored in 5,696 rows on #741 and 512 on #764. The table shows medians. The final columns count rounds where #764 had the lower value.

| Operation | Conventional | #741 | #764 | Change vs #741 | Lower than #741 | Lower than conventional |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First · Rebuild 512, ms | 209.40 | 293.27 | 262.51 | -10.5% | 4/6 | 0/6 |
| First · Rebuild 512, MiB | 5.245 | 16.817 | 13.808 | -17.9% | 6/6 | 0/6 |
| First · Refresh 1, ms | 7.65 | 6.46 | 8.30 | +28.5% | 1/6 | 2/6 |
| First · Refresh 1, MiB | 0.133 | 0.218 | 0.212 | -3.0% | 6/6 | 0/6 |
| First · Refresh 64, ms | 24.28 | 27.60 | 32.28 | +16.9% | 2/6 | 2/6 |
| First · Refresh 64, MiB | 0.727 | 2.224 | 1.863 | -16.2% | 6/6 | 0/6 |
| Repeat · Rebuild 512, ms | 191.63 | 267.16 | 211.95 | -20.7% | 6/6 | 1/6 |
| Repeat · Rebuild 512, MiB | 5.404 | 16.817 | 13.808 | -17.9% | 6/6 | 0/6 |
| Repeat · Refresh 1, ms | 7.39 | 6.57 | 6.52 | -0.9% | 3/6 | 5/6 |
| Repeat · Refresh 1, MiB | 0.135 | 0.219 | 0.212 | -3.4% | 6/6 | 0/6 |
| Repeat · Refresh 64, ms | 23.60 | 27.37 | 28.08 | +2.6% | 3/6 | 1/6 |
| Repeat · Refresh 64, MiB | 0.732 | 2.253 | 1.879 | -16.6% | 6/6 | 0/6 |

The [separate allocation trace](combined-allocations.json) confirmed the reduction across 60 verified rebuilds. Mean process allocations were 5.14 MiB conventional, 16.37 MiB on #741 and 13.35 MiB on #764. Samples attributed to independent projection and nested assembly fell from 5.01 to 3.33 MiB per rebuild. Input binding fell from 2.46 to 1.22 MiB. The trace reader reported no lost events. See the [sampling method](#reproduce-the-allocation-profile) for attribution limits.

### Sustained changes with 2,048 loads

The [sustained run](combined-sustained.json) reused an analyzed database for [eight cycles per process](#sustained-updates-after-analyze) with five stops per load. Each of 18 processes checked 504 changes, exactly 17,216 writes and all documents before and after a final rebuild. Both SDKs retained 28,736 memberships throughout. Times are milliseconds per operation, calculated as the median of six process means. A full cycle includes all 63 changes.

| Operation | Conventional | #741 | #764 | Change vs #741 | Faster than #741 | Faster than conventional |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Reassign stop | 6.01 | 5.74 | 6.63 | +15.5% | 0/6 | 1/6 |
| Vacated facility | 1.35 | 1.41 | 1.71 | +21.1% | 0/6 | 0/6 |
| New facility | 7.31 | 5.81 | 6.47 | +11.4% | 1/6 | 3/6 |
| Fixed single owner | 7.35 | 5.56 | 5.97 | +7.4% | 1/6 | 4/6 |
| 64 owners | 27.88 | 23.41 | 27.35 | +16.9% | 1/6 | 3/6 |
| 2,047 owners | 685.90 | 626.15 | 689.22 | +10.1% | 0/6 | 3/6 |
| Full cycle | 1016.59 | 904.48 | 1018.65 | +12.6% | 0/6 | 2/6 |

The dependency table including indexes occupied 11.27–11.28 MiB after churn on #741 and 6.69–6.75 MiB on #764. Both retained 28,736 memberships. The 2,047-owner refresh accounted for most of the cycle. Even the vacated-facility path with zero document writes slowed down in all six pairs, so the slowdown also appears on a path that skips document projection. The earlier grouped-only series ran separately. The [follow-up](#storage-on-the-same-sdk-revision) holds the integrated revision fixed.

### Storage on the same SDK revision

Both SDK arms used [#764 at bdad3ebd](https://github.com/cohesivesystems/cohesive/commit/bdad3ebdb23c3c612f9a26e6e828d73c7ef90177). The only application change was calling `GroupDependenciesByRoot()` for the candidate. The parent used the default layout with one row per membership (v3). The candidate used one row per root (v4). Each passed all eleven checks and failed the two negative controls at the expected checks. Each timing series ran all six orders of the three arms on fresh databases. Migration costs are excluded.

The [sustained series](layout-sustained.json) repeated the 2,048-load workload above. Values are medians of six process means in milliseconds. The final column counts paired rounds where grouping was faster than the default.

| Operation | Conventional | Default | Grouped | Change vs default | Faster with grouping |
|---|---:|---:|---:|---:|---:|
| Reassign stop | 4.41 | 5.46 | 5.27 | −3.6% | 4/6 |
| Vacated facility | 0.97 | 1.35 | 1.36 | +1.1% | 2/6 |
| New facility | 5.25 | 5.37 | 5.15 | −4.1% | 3/6 |
| Fixed single owner | 4.89 | 5.61 | 5.46 | −2.7% | 3/6 |
| 64 owners | 19.14 | 22.59 | 20.98 | −7.1% | 3/6 |
| 2,047 owners | 520.35 | 557.38 | 586.19 | +5.2% | 2/6 |
| Full cycle | 757.75 | 831.27 | 852.95 | +2.6% | 2/6 |

Grouping reduced dependency storage including indexes by about 40% (11.27–11.28 to 6.74–6.75 MiB) while preserving 28,736 memberships. The broad refresh dominated each cycle. Grouping lost four of six cycles, with paired differences ranging from 9.9% faster to 8.0% slower. The two slowest SDK runs both came in the last round. This mixed result gives little reason to enable grouping for sustained update speed. The previous #741 comparison ran separately, so subtracting the two percentages cannot isolate the cost of the other SDK changes.

The [short series](layout-comparison.json) measured 512 loads with two stops each. Both layouts retained 5,696 memberships and read identical numbers of source rows. Rebuild allocations differed by less than 0.1%, consistent with the earlier allocation savings coming from the other SDK changes. Short refresh timings varied. For 64 owners the grouped median was higher even though grouping won four pairs.

| Operation | Conventional | Default | Grouped | Change vs default | Lower with grouping |
|---|---:|---:|---:|---:|---:|
| Rebuild 512, ms | 152.00 | 276.85 | 231.45 | −16.4% | 5/6 |
| Rebuild 512, MiB | 5.385 | 13.812 | 13.808 | <0.1% lower | 5/6 |
| Refresh 1, ms | 6.56 | 7.63 | 9.05 | +18.6% | 2/6 |
| Refresh 1, MiB | 0.136 | 0.211 | 0.212 | +0.4% | 1/6 |
| Refresh 64, ms | 22.32 | 26.00 | 27.97 | +7.6% | 4/6 |
| Refresh 64, MiB | 0.747 | 1.848 | 1.874 | +1.4% | 1/6 |

The [PostgreSQL diagnostic](layout-diagnostics.json) ran the 2,048-load fixture separately in both SDK orders. With explicit `ANALYZE` on the dependency table before each operation, both orders showed the same tradeoff. Values below are server execution milliseconds for the two runs in matching order.

| Statement | Default | Grouped |
|---|---:|---:|
| Rebuild dependency inserts | 666.0 / 669.8 | 96.0 / 129.4 |
| Find 2,047 owners across 104 queries | 3.8 / 4.2 | 75.1 / 83.8 |
| Reconcile those owners’ dependencies | 52.1 / 58.8 | 35.4 / 39.7 |

The extra lookup time exceeded the reconciliation savings in both analyzed pairs. Without explicit statistics the results varied sharply. Default reconciliation took 328 and 4,270 ms, and grouped lookups took 44.4 and 2.5 ms. All observations are retained. The sustained run analyzed once after warmup and included repeated changes, so the diagnostic identifies a likely bottleneck without accounting for the exact cycle difference.

**Keep grouping opt-in.** It helps rebuilds and storage footprint. The [reverse lookup plans](#why-a-shared-key-is-expensive) explain the cost for a widely shared key.

### Why a shared key is expensive

On #764, the grouped query puts the facility key behind `unnest` and a lateral join. PostgreSQL sees a variable in the array containment test. Even after `ANALYZE`, it estimated **10 matches for a key with 2,047 owners**. On the first page it used the GIN index, visited 820 heap blocks and sorted the matches to return 20 roots. Halfway through, at cursor `1041`, it still touched the same 820 heap blocks and rejected 1,040 rows already passed. Near the end it switched to the ordered primary key.

The [SQL probe](reverse_plans.sql) also tried supplying the one key directly to the same containment test. PostgreSQL could then estimate 2,047 matches and walk the existing `(scope, root)` primary key in order. It stopped after 20 matches. For the 1- and 64-owner keys it kept using the GIN index. Both SDK queries and the alternative returned exactly the expected ordered roots for every page of all three keys, including the empty final page.

| 2,047 owners, 104 calls | Shared buffer hits | Execution, ms | Planning, ms |
|---|---:|---:|---:|
| Default SDK | 2,102 | 2.26 | 2.90 |
| Grouped SDK | 67,272 | 47.15 | 4.06 |
| Grouped, direct single key | 731 | 1.51 | 1.45 |

[Captured plans](reverse-plans.json) include the first, middle, last populated and empty pages. Totals sum the top-level counters across every page. Hits count repeated accesses and all shared reads were zero. This is one warm PostgreSQL replay with value-specific plans, using the statements recorded by `pg_stat_statements` after a verified refresh. The probe restores the normalized colon in the grouped key and executes each page again to verify the roots. It excludes network time, writes and application work. Generic prepared plans may behave differently.

The [SDK follow-up](#single-key-paging-in-the-sdk) measures this change end to end.

### Single-key paging in the SDK

[SDK #764 at aec25cab](https://github.com/cohesivesystems/cohesive/commit/aec25cab6806347491498113c8ee864c04ef8495) now uses the direct lookup for grouped changes with one key. Multiple keys still use the ordered merge with deduplication. The schema and application binding are unchanged.

#### Effect of the SDK change

The [sustained comparison](key-sustained.json) and [short comparison](key-comparison.json) enabled grouped storage on both the previous commit (`bdad3ebd`) and its successor (`aec25cab`). Each ran all six orders with conventional C# as a third arm. The sustained fixture measured eight 63-change cycles per process on 2,048 loads. Each process verified 17,216 writes and all documents before and after rebuilding. Short runs used 512 loads. Times are medians in milliseconds, using process means for sustained operations. The final column counts paired wins over the previous grouped build.

| Workload | Conventional | Previous grouped | New grouped | Change | Faster |
|---|---:|---:|---:|---:|---:|
| Sustained cycle | 1,301.05 | 1,340.70 | 1,177.46 | −12.2% | 5/6 |
| ↳ Refresh 2,047 owners | 848.91 | 867.22 | 764.06 | −11.9% | 5/6 |
| ↳ Refresh 64 owners | 33.40 | 32.02 | 29.75 | −7.1% | 4/6 |
| ↳ Refresh fixed single owner | 8.57 | 8.12 | 8.08 | −0.5% | 3/6 |
| ↳ Reassign stop | 8.59 | 9.02 | 8.50 | −5.8% | 4/6 |
| ↳ Rename vacated facility | 1.81 | 2.37 | 2.13 | −10.0% | 5/6 |
| ↳ Rename new facility | 10.11 | 8.72 | 8.11 | −6.9% | 5/6 |
| Short rebuild | 137.41 | 188.56 | 200.56 | +6.4% | 2/6 |
| Short refresh 1 | 5.74 | 6.08 | 5.56 | −8.5% | 4/6 |
| Short refresh 64 | 20.23 | 23.91 | 24.59 | +2.9% | 3/6 |

The new build won five cycles against the previous grouped build and four against conventional C#. Host performance varied considerably. Conventional cycles ranged from 775 to 1,802 ms. The short rebuild does not exercise reverse lookup and its median increased. Rebuild allocations stayed close at 13.812 and 13.811 MiB respectively. Treat these as local observations and compare within each series.

The [sustained repeat](key-repeat.json) used the same six orders after the other measurements below. The conventional control was steadier (627–707 ms per cycle). Median cycle time fell from 717.52 to 665.77 ms (7.2% faster, five of six pairs). The 2,047-owner refresh fell from 499.20 to 456.98 ms (8.5% faster, six of six). Conventional C# took 656.42 ms per cycle and split the pairs evenly with the new build. Across the two series the optimization won 10 of 12 cycles and 11 of 12 broad refreshes against the previous grouped SDK. The direction held, while the size of the gain varied.

#### Effect of grouping on the optimized build

The [sustained](ordered-sustained.json) and [short](ordered-comparison.json) series held both SDK arms at `aec25cab`. The only binding difference was `GroupDependenciesByRoot()`. The final column counts paired wins over default storage.

| Workload, ms | Conventional | Default | Grouped | Change | Faster |
|---|---:|---:|---:|---:|---:|
| Sustained cycle | 669.74 | 670.14 | 648.51 | −3.2% | 5/6 |
| ↳ Refresh 2,047 owners | 454.81 | 456.58 | 442.15 | −3.2% | 5/6 |
| ↳ Refresh 64 owners | 17.77 | 18.22 | 17.76 | −2.6% | 3/6 |
| ↳ Refresh fixed single owner | 4.54 | 4.19 | 3.99 | −4.7% | 5/6 |
| ↳ Reassign stop | 3.93 | 4.21 | 4.18 | −0.7% | 3/6 |
| ↳ Rename vacated facility | 0.87 | 1.07 | 1.03 | −3.8% | 5/6 |
| ↳ Rename new facility | 4.73 | 4.22 | 4.05 | −4.0% | 4/6 |
| Short rebuild | 139.81 | 229.43 | 181.81 | −20.8% | 6/6 |
| Short refresh 1 | 5.14 | 5.73 | 5.45 | −4.9% | 3/6 |
| Short refresh 64 | 19.03 | 26.45 | 23.24 | −12.1% | 5/6 |

The dependency table and indexes used 6.69–6.75 MiB grouped versus 11.27–11.28 MiB by default after churn. Both retained 28,736 memberships. Conventional C# won all six short rebuilds and allocated 5.40 MiB against 13.81 MiB on either SDK layout. Both SDK arms passed the eleven checks and both seeded faults failed as expected.

The [separate SDK diagnostic](ordered-diagnostics.json) measured 104 reverse queries for 2,047 roots. With explicit `ANALYZE`, grouped lookup took 1.88 and 1.86 ms in the two orders, against 2.33 and 2.79 ms by default. This is consistent with the [direct query experiment](#why-a-shared-key-is-expensive). Without explicit statistics the grouped runs took 33.59 and 1.80 ms. A fast plan is still sensitive to planner statistics after a bulk load.

Keep the single-key path. Leave grouping opt-in given the offline migration and the variable results without fresh statistics.

### Reproduction

Run from the materialized-view directory with a trusted SDK clone containing both commits. Use a fresh output path for each command. The grouped layout requires [explicit offline migration](#opt-in-grouped-sdk-storage) for existing stores. All measured databases started empty.

```sh
candidate=bdad3ebdb23c3c612f9a26e6e828d73c7ef90177
baseline=67f325e72d4f7d510d8beb7eab20042f6b0175bb
python3.13 twelve/compare.py /tmp/combined-first "$sdk" "$candidate" --baseline "$baseline" --grouped
python3.13 twelve/compare.py /tmp/combined-repeat "$sdk" "$candidate" --baseline "$baseline" --grouped
python3.13 twelve/compare.py /tmp/combined-long "$sdk" "$candidate" --baseline "$baseline" --grouped --sustained
python3.13 twelve/allocations.py /tmp/combined-trace "$sdk" --combined

# Hold the SDK fixed and vary the storage layout.
python3.13 twelve/compare.py /tmp/layout-long "$sdk" "$candidate" --baseline "$candidate" --grouped --sustained
python3.13 twelve/compare.py /tmp/layout-short "$sdk" "$candidate" --baseline "$candidate" --grouped
python3.13 twelve/compare.py /tmp/layout-diagnostics "$sdk" "$candidate" --baseline "$candidate" --grouped --scale --diagnose
python3.13 twelve/reverse_plans.py /tmp/reverse-plans /tmp/layout-diagnostics

# Single-key SDK change, both grouped, then isolate grouping on the new build.
optimized=aec25cab6806347491498113c8ee864c04ef8495
python3.13 twelve/compare.py /tmp/key-long "$sdk" "$optimized" --grouped --grouped-baseline --sustained
python3.13 twelve/compare.py /tmp/key-short "$sdk" "$optimized" --grouped --grouped-baseline
python3.13 twelve/compare.py /tmp/ordered-long "$sdk" "$optimized" --baseline "$optimized" --grouped --sustained
python3.13 twelve/compare.py /tmp/ordered-short "$sdk" "$optimized" --baseline "$optimized" --grouped
python3.13 twelve/compare.py /tmp/ordered-diagnostics "$sdk" "$optimized" --baseline "$optimized" --grouped --scale --diagnose
python3.13 twelve/compare.py /tmp/key-repeat "$sdk" "$optimized" --grouped --grouped-baseline --sustained
```

## Reproduce

The [original timing runner and evidence](https://github.com/cohesivesystems/cohesive-evals/tree/105ff938f13ca8c66ea8d739602d4a8778d83d34/relations/sequence/materialized-view/twelve) predate the diagnostic flag. [History](history.json) stores the runner hashes and only the scorer hashes needed to reconstruct each historical qualification digest. Tests rebuild those digests from the unchanged cases and fixture inputs. They compare traffic across repetitions of each SDK revision and against independently collected diagnostic samples. The reduction in SQL calls is a measurement, not a pass criterion.

From the materialized-view directory, with the [original prerequisites](../README.md#reference-qualification), run `python3.13 twelve/qualify.py /tmp/new-twelve-run` with a fresh output path. This runs trusted references only. It reuses the original locked dependencies, database lifecycle and observation code. Each schedule has a fresh database. Build diagnostics and run logs are retained separately from named mismatches.

For the reference measurements run `python3.13 twelve/benchmark.py /tmp/new-twelve-bench` from the same directory after qualification. Use a fresh path and macOS or GNU `/usr/bin/time` for peak RSS.

For agent trials follow the [pilot setup](../pilot/README.md#reproduce) from the pilot directory. Use stage `7` with `--package-only` for both arms. Grade each frozen submission with `grade.py` at stage 7 into its own `grade` directory. Reconcile with `python3.13 collect.py "$out" "$out/results" --twelve`. Use the isolated grader for submitted code. The benchmark runs trusted references only.

To reproduce the sibling comparison with a trusted local Cohesive clone containing both commits, run
`python3.13 twelve/compare.py /tmp/new-sibling-run /path/to/cohesive af08901184508ffac1f8fae18b85442777a84bcc`.
The runner archives the two SDK revisions without changing either checkout.

For the PostgreSQL comparison run
`python3.13 twelve/compare.py /tmp/new-postgres-run /path/to/cohesive bc52d657c47eba2392cb4c42240095887f59c60d`.
The timing runner omits the separate driver tracing diagnostic.

For the combined scan comparison run
`python3.13 twelve/compare.py /tmp/new-scan-run /path/to/cohesive 67f325e72d4f7d510d8beb7eab20042f6b0175bb`.
Run separately from qualification and other benchmarks.

For the scalar join comparison run
`python3.13 twelve/compare.py /tmp/new-join-run /path/to/cohesive 684ed4e0407e5be23debcfd42ede8332c2639f6b`.
The additional driver and planning diagnostics are separate from the timed comparison.

For the fresh generation comparison run
`python3.13 twelve/compare.py /tmp/new-fresh-run /path/to/cohesive fcef247e6e2afed8cb34667eaf56c820d9a13d97`.
Use a second fresh output directory for the repeat. The SQL diagnostics are separate from these timings.

To repeat the review series with #741 as the fixed baseline, run
`python3.13 twelve/compare.py /tmp/new-join-review /path/to/cohesive 46e8753d5294ffc56c329d2c2b9c71a996d73b87 --baseline 67f325e72d4f7d510d8beb7eab20042f6b0175bb`.
The [earlier runner](https://github.com/cohesivesystems/cohesive-evals/blob/075eb5d7b7e25230b5fef4330943c2c698e45e0a/relations/sequence/materialized-view/twelve/compare.py) always selected the immediate parent.

### Driver and server diagnostics

Run the same comparison with `--diagnose` and a fresh directory. Both SDK revisions must pass qualification and reject both controls. This mode runs parent, candidate, candidate, parent. It omits conventional C# and reports no client timings. For example, to reproduce the scalar join investigation, run

```sh
python3.13 twelve/compare.py /tmp/trace-joins /path/to/cohesive 684ed4e0407e5be23debcfd42ede8332c2639f6b --diagnose
```

For revised joins, add `--diagnose` to the fixed baseline command above and use a new output directory. Use the PostgreSQL or fresh generation revision above to repeat the other diagnostics. The following results come from new runs of the committed diagnostic. Earlier timing observations above are retained separately.

| Rebuild experiment | Driver calls, parent → candidate | Source execution, ms across both arms | Dependency execution, ms across both arms |
| --- | ---: | ---: | ---: |
| [Batching](postgres-diagnostics.json) | 375 → 141 | 5.6–5.8 | 48.2–55.6 |
| [Scalar joins](joins-diagnostics.json) | 115 → 89 | 5.3–7.2 | 55.7–57.1 |
| [Revised joins](joins-review-diagnostics.json) | 115 → 89 | 5.0–6.8 | 54.3–56.0 |
| [Fresh generation](fresh-diagnostics.json) | 115 → 115 | 5.0–5.1 | 47.8–54.9 |

In `report.json`, each sample counts an Npgsql command or batch once under `driver.calls` and counts individual statements under `driver.statements`. Both counts cover the operation only. They exclude transaction control and do not count network packets. The disposable server enables planning statistics. After each reset the runner sums top-level pg_stat_statements entries for source SELECTs and for statements inserting dependencies, including reconciliation CTEs. Each group reports planning and execution separately. Dependency `inserted` counts the outer INSERT rows, excluding deletes. The historical numbers vary with server load. The reproduced scalar join runs again spent substantially more server time writing dependencies than executing source SELECTs.
