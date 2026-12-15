# Order Details over HTTP

## Typed query authoring

The [same-process basket comparison](authoring/basket/README.md) isolates the original p50 alert. Across 884,736 reads, the concise declaration differed by at most 0.13% in the two aggregate comparisons. Both fresh matrix pairs cleared the original regression checks.

[Compare explicit and concise C# declarations](authoring/README.md) on the same pinned SDK. The matched version produced identical SQL and fingerprints for four readers. The report preserves both direct runs and a basket p50 alert against the second control.

## Short PostgreSQL page reads

[Two passes through all six loading orders](page-tail/rotation/README.md) checked 5,308,416 repeated-tenant calls and did not reproduce the earlier p99 increase. In separate instrumented trials the candidate spent 97.5% of its mean tail time in `ExecuteReaderAsync`.

[The positioned decoder](page-tail/README.md) at SDK `f3c13a03` reduced eight-row loop p50 by 4.8% and p99 by 4.4%. Whole-page p99 varied by workload and rotation. Allocation remained 35.9% below hand-written C#.

## Bounded PostgreSQL UTF-8 decoding

[Decoding from pooled buffers](page-buffer/README.md) at SDK `7a561c6c` saved 3,039–3,270 B per single-row page for text above 8 KiB. At 8,193 bytes, the SDK allocated 4.1% less than C# for ASCII and 8.5% less for multibyte text.

## PostgreSQL stream reader allocation

[The constructor profile](page-reader/README.md) at merged SDK `fda77784` measured 3,280 B per streamed text field above 8 KiB. The SDK allocated about 2.2 KB more per single-row page than C# at 8,193 bytes.

## Medium and large PostgreSQL text

[The UTF-8 size sweep](page-sizes/README.md) found an allocation regression above 8 KiB on SDK `391d19e9`. Restoring the pooled segment decoder in `17eb5c86` brought all six larger cases within 0.04% of the merged SDK. At exactly 8 KiB allocation fell 15.9% for ASCII and 25.5% for multibyte text.

## Npgsql column stream length

[Reusing the stream length](page-stream/README.md) at SDK `391d19e9` reduced row-loop p50 by 4.9% with repeated tenants and 4.7% with distinct tenants. Whole-page p99 changed +0.66% and −0.11%, respectively, against the merged SDK. Neither workload showed a consistent end-to-end gain. The native matrix measured 36.0% fewer bytes per page than C#.

## Distinct text in pooled pages

[Testing pages without repeated strings](page-wire/README.md) compared merged SDK `dadc2ea6` with `36bad54a`. Whole-page p99 changed by +0.25% in 216 paired rounds. Column stream access took the largest share of distinct ID acquisition time in all three diagnostic trials.

## Repeated text in pooled pages

[Sharing adjacent text within a page](page-fields/README.md) at SDK `4d008731` cut pooled allocation to 1,638 B/page (36.0% below C#) and reduced row-loop p99 by 3.2%. Whole-page p99 was effectively unchanged against `36bad54a` (+0.10%) and 1.65% above C# across six interleaved trials with normal resets.

## Returning pooled pages

[Single-consumer reads](return-path/README.md) at SDK `644ae72c` reduced whole-page p99 by 1.9% against `ReadAsync` with equivalent wrappers, leaving a 1.5% gap to C#. Direct ValueTask forwarding allocated 1,473 B/page (42.5% below C#), but p99 rose 1.1% against direct Task forwarding.

## Pooled page DTO construction

[Compiling DTO constructors into the page loop](page-project/README.md) at SDK `fe4ddf34` reduced median construction time by 23.1%. Full-page p50 fell 0.29% and p99 rose 0.58% against `fff4a042`, with the p99 direction reversing between runs. Pooled p99 was 2.2% above C# and the matrix measured 31% fewer bytes per page.

## Pooled page row decoding

[Deferring row continuations until I/O is needed](page-finish/README.md) at SDK `fff4a042` reduced row-loop p99 by 10.9% across 108 paired rounds. Whole-page p99 was essentially unchanged against `26569643` and 2.1% behind C# in six interleaved trials. Pooled allocation held at 1,763 B/page with normal resets.

## Pooled page tail latency

[Bounded decoding and ordered page projections](page-cost/README.md) at SDK `26569643` brought pooled p99 within 3.1% of C# across 216 interleaved rounds. P99 fell 1.46% against `6691cf69`, with the improvement concentrated in the repeat. Allocation stayed at 1,763 B/page with normal connection resets.

## Pooled page reads

[Reusing one idle command](pool-read/README.md) at SDK `6691cf69` reduced pooled allocation 38.4% to 1,763 B/page. Interleaving SDKs on the same pool improved p99 by 2.7%, leaving a 4.3% gap to C#. Reset traffic added latency for both readers. Separate-process p99 comparisons varied.

## Short UTF-8 fields

[Reading short text through the column stream](text-read/README.md) at SDK `9134a25a` kept allocation at 1,373 B/page. The interleaved comparison improved p50 by 0.7% and p99 by 1.3% versus `94685fae`. The separate pooled and retained trials showed wider gaps to C#.

## Bounded row decoding

[Completing positioned cells inline](row-loop/README.md) at SDK `94685fae` reduced median row-loop time from 391 to 334 ns/row. Against `9c9cec04` in the same process, p50 fell 1.4% and p99 fell 2.6%. Retained allocation stayed near 1,373 B/page with the same cumulative UTF-8 limit.

## Scalar command binding

[Sharing immutable command metadata](command/README.md) at SDK `9c9cec04` cut retained page allocation from 1,533 to 1,373 bytes, 0.7% above C#. Three interleaved trials put the SDK 4.1% behind C# at p50 and 5.1% at p99. The binding change alone showed no clear p99 effect.

## Unboxed page results

[Keeping integers typed through DTO construction](boxing/README.md) at SDK `da9f30dc` cut retained allocation by 11.6%, from 1.27× to 1.12× C#. With both readers retaining a connection and command, the paired p50 gap was 9.1% and the p99 gap widened from 7.7% to 10.4%.

## Typed page integer decoding

[Reading a positioned binary integer asynchronously](integers/README.md) at SDK `535505c8` cut retained allocation by 9.9%, from 1.41× to 1.27× C#. With both readers retaining a connection and command, the p50 gap widened from 6.0% to 6.3% and the p99 gap from 1.5% to 2.8%.

## Compiled page storage

[Reusing cleared scratch rows](buffers/README.md) at SDK `bfffabf0` reduced allocation by 18.2%, from 1.73× to 1.41× C# with both readers retaining a connection and command. The paired p50 gap narrowed from 6.8% to 6.1% and the p99 gap widened from 4.2% to 8.0%.

## Retained page allocation

[Reusing internal async state](retained/README.md) at SDK `d79bf897` reduced managed allocation by 20.7%, from 2.18× to 1.73× hand-written C# with both readers retaining a connection and command. The matched p50 and p99 gaps were 7.1% and 9.5%. Repeat runs of the control varied substantially at p99.

## Typed read sessions

[Retaining a connection and command for a bounded sequence of pages](socket/README.md) cut paired p50 by 13.9%, p99 by 12.6% and allocation by 34.9% versus pooled SDK reads at `7627ac5d`. Against C# with the same reuse policy, the session was 8.6% slower at p50 and 1.4% slower at p99 and allocated 2.18× as many bytes. Ordinary pooling remains the default.

## Typed page latency

[Interleaving three published SDKs on the same connection](decoder/README.md) did not reproduce a latency regression from string reuse. SDK `08e9fe0a` cut eight-row median decode time by 6–16% in the diagnostic and kept allocation at 1.78× C# in both native runs. Whole-page p99 remained variable.

## Buffered text

[Reusing Npgsql's buffered string](strings/README.md) reduced typed page allocation by 6.3%, from 1.90× to 1.78× hand-written C# at SDK `565be252`. The paired p99 gap widened from 5.6% in the fresh control to 7.8% and 10.6%.

## Scalar decoding

[Opening text readers on the positioned column](scalars/README.md) reduced typed page allocation from 5,534 to 4,847 bytes at SDK `d5f1783e`, about 1.90× hand-written C#. Both runs saved 12.4%. Page p99 remained variable, with paired gaps of 6.9% and 15.2% versus 9.1% in the control.

## Typed row materialization

[Direct DTO arrays](materialization/README.md) reduced the allocation gap on typed pages from 3.01× to 2.17× hand-written C# at SDK `751c4ebf`. SDK allocation fell 28% to 5.53 KB per page. The paired median latency gap was 8.4–9.7% across the two runs.

## Pagination

[Matching the index order on non-null keys](pagination/README.md) cut the paired page latency gap from 67.9% to 8.4% in two native runs at SDK `b99f030a`. For the first eight results PostgreSQL read eight qualifying rows instead of sorting 1,024. Allocation stayed near 3× hand-written Npgsql.

## Broader reads, writes and ordinary pooling

[Compiling sibling collections and reducing bounded text allocations](siblings/README.md) cut the standard typed reader from 87.9 KB to 19.9 KB for eight lines and three notes. At SDK `2227de51` it allocated 2.57× as much as hand-written Npgsql. The paired median latency gap was 43.1% and 41.9% in two runs. Absolute timings varied considerably. Pagination had the largest remaining median gap.

The [native typed query and write trials](matrix/README.md) compare the standard SDK APIs at `060e7db1` with hand-written Npgsql. Across a warmed baseline and a fresh repeat, writes were within 3.3% on paired median latency. Typed reads took 31–80% longer. Two sibling collections showed the largest gap, with 11.4× the allocations in both runs. See the [regression checks](matrix/README.md#regression-checks) for repeatable comparisons.

At 32 clients the [HTTP pooling study](pooling/README.md) kept the specialized JSON projection and varied connection lifetime. Ordinary pooling delivered 3.2% less paired throughput than C# and the bounded lease delivered 7.6% more. A reversed allocation counter prevents a byte comparison in this run.

## Capped client follow-up

**Linux at 24,000 requests/s reproduced the regression.** The final reader’s paired HTTP p99 was 4.6% worse than scoped at 23,972 versus 23,967 reads/s. The Mac often missed that cap. At 18,000/s both clients sustained the target within 2% in every batch. Final was 2.4% better on Linux and 0.8% worse on Mac. The fresh uncapped Linux result reversed the earlier regression, so throughput alone cannot explain it. See the [rate checks and stage timings](allocation/principal/stalls/paced/README.md).

## Client placement and scheduling

**At 32 clients, the final reader’s paired p99 was 3.8% worse than the scoped control on Linux loopback.** All 154 final-reader requests over 10 ms fell in two batches and overlapped gaps in an independent Linux sampler. Moving the client to macOS on the same machine reversed the paired result (5.5% better) but more than halved throughput. These instrumented runs show no reliable p99 improvement. See the [six trials and scheduling evidence](allocation/principal/stalls/scheduler/README.md).

## Tail latency at 32 clients

**The 51 ms stall did not recur in three fresh trials.** At 32 clients, pooled p99 was 1.216 ms for the scoped control and 1.130 ms for the final reader. Across all five earlier attempts, including two with invalid allocation counters, pooled p99 went the other way, from 2.918 to 3.502 ms. The tail is sensitive to bursts. The allocation result is more consistent. See the [counter exclusions, repeat and shared stalls](allocation/principal/stalls/README.md).

## Anonymous claims and ambient flow at 32 clients

**The allocation gap to C# narrowed from 7.2% to 3.4% in this rerun.** Deferring unused anonymous claims saved 2.5% against the scoped reader in 36 of 36 paired rounds. Keeping the built-in ambient token in the async frame saved another 0.9% against deferred claims alone in 29 of 36 rounds. Together they cut allocations 3.6% and won all 36 rounds. See the [four-host comparison](allocation/principal/README.md) for timing variability, two excluded counter reversals and the allocation profiles. The benefit applies to a fixed-identity request that leaves its anonymous user unread.

## Request-scoped operation context at 32 clients

**Direct request-scope binding cut allocations 3.2%** against the previous leased reader, winning 34 of 36 paired rounds. The allocation gap to C# narrowed from 9.9% to 6.5% in this run. Throughput rose 3.9%. Paired p99 was essentially flat (+0.4%, 18 of 36 wins). See the [registration control and allocation profiles](allocation/scope/README.md).

## Reusing commands at 32 clients

Reusing the command cut allocated bytes per request by **11.1%** in the paired comparison and used fewer bytes in 36 of 36 rounds. The allocation gap to C# fell from **24.9% to 11.2%** in this rerun. Paired throughput was 2.2% lower (16/36 wins) and p99 was 6.3% lower (23/36 wins) against fresh commands. See the [native comparison, allocation profiles and controls](allocation/rebind/README.md).

## Fixed request identity at 32 clients

The final fixed-identity change used **3.3% fewer allocated bytes per request** than the original lease, winning 36 of 36 paired rounds. The paired allocation gap to C# went from 29.1% to 25.2%. See the [native comparison and allocation stacks](allocation/context/README.md).

## HTTP dispatch at 32 clients

**Server GC contributed to slow HTTP dispatch at 32 clients.** Suppressing collections only during instrumented batches cut paired p99 by 16.1%. The intervention moves GC costs outside the timer. Keep Kestrel's default I/O queues, which had better throughput in the uninstrumented comparison. See the [dispatch study](dispatch/README.md), [native results](dispatch/README.md#kestrel-scheduling-without-timing-hooks) and [reproduction steps](dispatch/README.md#replay-and-collection).

## Direct Linux connections

**At 32 clients, running the HTTP workload and PostgreSQL together on Linux reached 66,302 leased requests/s.** The Mac host reached 28,690. Direct Linux access cut typical batch p99 from 2.272 to 1.281 ms. Bursts persisted on both paths. See the [controlled routing comparison](linux/README.md), [raw trials](linux/README.md#evidence) and [reproduction steps](linux/README.md#reproduce).

## Shared stalls and admission control

**The 32-client latency bursts coincided with delays on two independent idle databases.** Reducing active SDK reads to 24 or 16 did not reliably improve p99 and reduced throughput. See the [burst analysis](burst/README.md), [native comparisons](burst/README.md#sustained-32-clients) and [reproduction instructions](burst/README.md#reproduce).

## Parallel sessions

**At sustained 32-client load, the opt-in session increased throughput by 12.7% and reduced median latency by 10.8% against ordinary SDK pooling.** The median paired p99 fell 16.7% across 36 rounds. Combining all requests first gives a 1.4% increase in p99. The lease helped typical requests and typical rounds. It did not eliminate bursts.

See the [socket and PostgreSQL profile](io/README.md), [native comparisons](io/README.md#sustained-32-clients) and [reproduction instructions](io/README.md#reproduce).

## Earlier experiments

**The original 60.8% p99 gap at 32 clients did not repeat in longer runs.** On both C# and Cohesive, about 83% of slow-request time was spent awaiting the database reader. Reusing suspended async state in `51b28dc4` saved 205 bytes per request at 32 clients. The direction of the latency change depended on the aggregation method.

See the [32-client scheduling study](tail/README.md), [raw evidence](tail/README.md#evidence) and [reproduction instructions](tail/README.md#reproduce).

[Bounded JSON scratch reuse](allocation/README.md) saved 568 bytes per eight-child read on `e168de60`. Eight-child serial latency rose 9.3% in the first run and 2.4% after reversing service startup.

The [Npgsql execution study](npgsql/README.md) found that keeping one connection for a batch saved 30.5 µs per eight-child driver read. On `9f17eda8`, the opt-in session reduced paired HTTP latency by 2.6% versus per-call pooling. With ordinary pooling, inlined joins saved 415 allocated bytes and reduced paired latency by 2.3% against `187b3539`.

[Direct scalar binding](parameters/README.md) took 9.5% less time in the stage profiles and saved about 289 allocated bytes per eight-child HTTP request. The eight-child gap to C# was 4.4% on `187b3539` in that comparison.

The [buffered decoder comparison](fixed-cost/native/README.md) measured 8.1% less decoding time for `5c36bcde` against `8fd5bc5c` with no HTTP speedup. The gap to C# was 5.1% in that run.

The [column equality comparison](column/README.md) measured an 18.7% reduction in eight-child latency for `8fd5bc5c` against forced `C`, winning all 36 rounds. The C# gap narrowed from 27.6% to 4.2% in that run.

The [previous schema change](final/README.md) measured a 5.7% gap to C# for eight children on `5067a665`. The current query inherits the column collation and keeps the original schema.

The original [ordering](order/native.md), [collation](partition/README.md) and [decoder](hot/evidence/sdk.json) studies used SDK `dd90c209` with recorded changes. The [first comparison on published commits](partition/README.md#rerun-from-published-sdk-commits) used `dea9eaa7` and `f5239409`. Those trials remain separate from the final measurements.

**Earlier PGlite results.** [Ordering children during JSON projection](order/README.md) cut isolated ordering and JSON time by 40–48% for 512 children. Prepared HTTP latency fell 3.8–4.9% versus the previous Cohesive reader on PGlite. The random-ID comparison with conventional C# was close.

[Fusing prepared child decoding](hot/README.md) failed to reduce latency and used more application CPU in all three PGlite trials. The SDK retains the previous decoder.

[Flattening the SQL](flatten/README.md) reduced unprepared latency by 25% for eight children and 14% for 512 versus the previous Cohesive reader on PGlite. Prepared latency showed no consistent gain. Conventional C# remained faster in most matched rounds.

[Covering the reservation lookup](covering/README.md) brought prepared 512-child reads to 412 µs for Cohesive and 401–402 µs for conventional C# on vacuumed PGlite tables. Background writes erased the improvement. The index took 6.6 times the space.

[Inferring outer join presence](provider/README.md) reduced prepared 512-child latency by 9–10% against keyed decoding. Result bytes matched conventional C# and managed allocations were 20% lower. Conventional C# remained 17–30 µs faster on PGlite.

[Streaming a parent selected by key](keyed/README.md) cut managed allocations by 26% on prepared 512-child reads with unchanged SQL. Suppressing repeated parent values saved 16% of result bytes and increased loopback latency.

[Parent factoring](factor/README.md) cut prepared 512-child result bytes by 34.6% and application CPU by 24.7% relative to flat JSON. HTTP latency rose 66.9% on PGlite. The flat reader remains the default.

[Application CPU and managed stacks](cpu/README.md) shows that direct JSON saved 39 KiB per prepared 512-child request while application CPU stayed flat.

[Direct Web JSON projection](json/README.md) reduced managed allocations by 24–32% for 512 children. HTTP latency varied with warmup, so the writer remains opt-in.

[Strict equality and fixed limits](lowering/README.md) together reduced prepared HTTP latency by 29–48% on the indexed fixture. Default Npgsql calls showed no gain.

[Indexing inverse traversal](indexes/README.md) measured a 6.3× speedup on prepared eight-row reads with 35,805 reservations. Conventional C# remains faster.

[Folding redundant SQL projections](sql/README.md) reduced unprepared HTTP latency by 5.5–8.5% on PGlite. Prepared calls showed no consistent gain.

[Command construction and parameter binding](fixed-cost/README.md) reduces managed allocations for an empty order from 24.00 to 5.47 KiB.

[Streaming child construction and response fusion](streaming/README.md) measures each step separately and checks managed allocations.

**Follow-up.** The [compiled PostgreSQL projection](generated/README.md) tests automatic SDK lowering against generic assembly on the same SDK build. The original handwritten experiment follows below.

**The biggest opportunity on large orders is how Cohesive turns PostgreSQL rows into the response.** With 512 reservations, a handwritten reader reduced warmed HTTP latency by 67–71% while retaining Cohesive's generated SQL and bindings. It still took 1.25–1.66× as long as conventional C#. With eight reservations, the reduction was only 8–13%.

These are local, single-client measurements using PostgreSQL 19.0 in PGlite 0.6.3 (WebAssembly). Docker access was denied and native PostgreSQL 17.10 could not allocate shared memory in the sandbox. The ASP.NET services and Npgsql ran normally over loopback. The database version, execution engine and socket bridge limit what these numbers predict about native PostgreSQL. The later [native comparison](order/native.md) uses a different set of readers and a larger fixture.

## Warm request latency

Each cell is the mean of 12 round medians in **µs per complete HTTP request**, rounded to the nearest µs. The reduction compares the direct reader with the pinned Cohesive application within the same preparation setting.

| Npgsql auto-prepare | Reservations | Conventional C# | Cohesive | Direct reader | Reduction |
|---|---|---:|---:|---:|---:|
| Off | 0 | 349 | 531 | 493 | 7.1% |
| Off | 8 | 363 | 569 | 521 | 8.4% |
| Off | 512, sequential IDs | 682 | 2,925 | 855 | 70.8% |
| Off | 512, random IDs | 632 | 2,907 | 834 | 71.3% |
| On | 0 | 308 | 440 | 420 | 4.6% |
| On | 8 | 296 | 480 | 419 | 12.7% |
| On | 512, sequential IDs | 565 | 2,841 | 936 | 67.0% |
| On | 512, random IDs | 588 | 2,780 | 924 | 66.8% |

The direct reader beat pinned Cohesive in all 48 paired large-order rounds and conventional C# in only one. Auto-prepare lowered the observed eight-row time for all three paths. On large orders it had mixed results, including slower direct-reader times. With two fresh launches per setting the experiment gives limited evidence about preparation effects.

## What changed

The [conventional store](../../conditions/conventional/src/Fulfillment.Application/OrderStore.cs) reads six columns into response objects. The [Cohesive query](../../conditions/cohesive/src/Fulfillment.Application/FulfillmentQueries.cs) already fuses the two joins into one SQL statement. The [pinned packages](../../conditions/cohesive/dependency-manifest.json) use SDK revision `b0af008`. This endpoint uses the PostgreSQL reader and nested result assembler, a separate execution path from the in-memory mapper.

The [diagnostic patch](direct.patch) changes only `GetDetails` in a scratch copy. It binds the compiled query, retains its projection, presence columns and outer limit, reads typed fields into the final DTOs, checks parent consistency and joined keys, then sorts once in ordinal order. It bypasses generic row storage, observation assembly, JSON-mediated materialization and the [application's](../../conditions/cohesive/src/Fulfillment.Application/FulfillmentBackend.cs) second sort and projection. The measurement covers these changes together.

An untimed eight-reservation request captured one Execute per application. Cohesive's SQL was 6,641 UTF-8 bytes, compared with 163 for C#. The diagnostic and Cohesive produced identical SQL and Bind messages. After warmup, the same request produced one Parse with defaults and zero with auto-prepare. The [protocol samples](evidence/default1/results.json) and [prepared counts](evidence/prepared1/results.json) describe that request only. Differences in SQL, schemas, result columns and application work remain between the diagnostic and C#.

**Next compiler experiment.** Lower a supported single-root projection directly from the Npgsql reader into typed constructors. Verify the bound column layout, preserve presence, conflict and size checks, and use a single ordinal sort where the contract permits it. Fall back to generic assembly for unsupported shapes. The handwritten diagnostic assumes eight fixed columns and unique reservation IDs. It rejects repeated keys even when consistent and does not implement the general graph or decoded-size checks. Its timings estimate the opportunity before restoring all those semantics. Recheck the generated path against the generic reader and repeat on native PostgreSQL before making a deployment claim.

## Method and checks

- macOS arm64, .NET SDK 10.0.402, Release, Npgsql 10.0.3, Node 26.3.1. Each application has its own freshly seeded database followed by `ANALYZE`. Each uses a pool of one. Auto-prepare uses a capacity of 32 and a threshold of 12 uses.
- The [fixture](../../../../cohesive_evals/order_details/fixture.py) shuffles 3,037 reservations across seven orders with 64 inventory items using seed 635. Random IDs are 32 hexadecimal characters. The sequential case uses shorter, common-prefix keys, so the fixtures differ in payload size too.
- One outstanding GET at a time on a persistent HTTP/1.1 connection per service. The [runner](runprobe.py) warms each service for at least three seconds and 800 requests. Timing covers the request through reading the full body. Startup, initial compilation, protocol tracing and validation are outside the timed interval.
- Four launches in default, prepared, prepared, default order. Each launch rotates fixture order and uses all six permutations of the three implementations, with 60 requests per batch. The 17,280 individual timings are repeated observations within processes. This measures steady-state latency and says little about cold starts, saturation or concurrent throughput.
- Before and after timing, the runner checks independent expected hierarchies and compares status and body bytes across all three applications. It also checks every timed response after stopping the clock. Cases include missing orders, empty children, UTF-16 ordinal ordering, 1,000 accepted reservations and rejection of 1,001 with HTTP 422.
- A [separate check](limits.py) uses the shipped byte fixtures for Details and Availability. All three returned identical bodies at 1,000,000 bytes and the same 422 error one byte over. See [boundary observations](evidence/limits.json).

## Reproduce

From the evaluation repository root, check the [summary](evidence/summary.json) against the raw samples, digests, schedules and matching trial metadata. The script regenerates the summary.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
python3.13 -B "$probe/summarize.py" "$probe/evidence"
```

For a fresh run, continue in the same shell. The build uses locked NuGet restores and verifies the Cohesive package hashes. Keep all output directories fresh.

```sh
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 runprobe.py conditions default1 --engine pglite
python3.13 runprobe.py conditions prepared1 --engine pglite --prepare
python3.13 runprobe.py conditions prepared2 --engine pglite --prepare
python3.13 runprobe.py conditions default2 --engine pglite
python3.13 summarize.py .
python3.13 limits.py conditions boundaries --engine pglite
```

For native PostgreSQL, use a new work directory, skip npm installation and omit every `--engine pglite` flag. The repository Docker helper requires the local `postgres:17.10-alpine3.24` image. Only the [PGlite bridge](postgres.mjs) records protocol traces. Keep each engine's results separate.


## Published SDK inputs

For `--queued`, `--parallel`, `--async-state`, `--allocation`, `--execution`, `--session`, `--order`, `--binding`, `--buffered`, `--equality`, `--partition` and `--hot`, start with Python 3.13, .NET 10, Node and a local Git repository containing the SDK commits in [Cohesive #686](https://github.com/cohesivesystems/cohesive/pull/686). For example, from the eval checkout run

```sh
export COHESIVE_SDK="$(mktemp -d)/cohesive"
git clone --no-checkout https://github.com/cohesivesystems/cohesive.git "$COHESIVE_SDK"
git -C "$COHESIVE_SDK" fetch origin refs/pull/686/head
```

The [preparation command](prepare.py) and diagnostic profiles use a [shared builder](../../../../cohesive_evals/order_details/build.py) to export SDK sources via `git archive` with the exact revisions in the [experiment registry](../../../../cohesive_evals/order_details/experiments.py). It ignores checkout edits. Ordering compares the [tuple](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43) and [compact](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) readers. The `--equality` study compares the compact reader with [column equality](https://github.com/cohesivesystems/cohesive/commit/8fd5bc5c0fce46bb4331e0e008d0c3ae11f74246) on identical schemas. The historical `--partition` study compares the compact reader with [matching partition collation](https://github.com/cohesivesystems/cohesive/commit/5067a6653fe349135beba517eef6d6499e5585ec). The `--buffered` study compares column equality with [single-pass buffered reads](https://github.com/cohesivesystems/cohesive/commit/5c36bcde1ba4c86125f09eed9f71ecbc61390df6) using the same SQL. The `--binding` study compares that buffered reader with [typed input binding](https://github.com/cohesivesystems/cohesive/commit/187b3539c7d980f98638ef293b20ba094bde4671). The `--execution` study compares typed binding with [inlined joins](https://github.com/cohesivesystems/cohesive/commit/9f17eda8b7f7ad34f2f4038aab6024194f8af226). The `--session` study compares connection lifetimes on that same build. The `--allocation` study compares inlined joins before and after [bounded JSON scratch reuse](https://github.com/cohesivesystems/cohesive/commit/e168de6084d35595d0f70d8c4308483aa16abd0c). The `--async-state` study compares that reader with [recycled async state](https://github.com/cohesivesystems/cohesive/commit/51b28dc41cfe16730f31d602d41f10685c02992a). The `--parallel` study compares ordinary pooling and [parallel leases](https://github.com/cohesivesystems/cohesive/commit/7319d23869a4feb7fe058b4ba6a6c6a76c3b6059) on identical binaries. The `--queued` study compares the ordinary lease with [bounded waiting](https://github.com/cohesivesystems/cohesive/commit/a4818ccf6653b967c600a9fcd5bf0a18ae036994) using the same adapter. All eleven revisions expose `RequireCompiledProjection()` for untimed verification. Only the rejected hot decoder prototype still applies a forward patch to a disposable tuple-reader tree. Older experiments outside this group accept a development checkout and record its changes. For experiments with a guard, use a checkout with the strict projection API and typed row and byte exceptions.

The [lookup probe](hot/LookupProbe.cs.in) asks PostgreSQL for a verbose plan of the exact prepared statement before taking the first counter snapshot. It records the schema-qualified scan sources and, for Cohesive, the mapped tables from `Artifact.StorageBinding.Tables`. The verifier checks each reader against independent source and parameter contracts. The equality, buffered, binding, execution, session, allocation, async state, parallel lease and bounded waiting studies additionally verify the full statement digest for each SDK reader and require default partition collations on both sides. The older archives predate source capture, so verification checks the SHA-256 of each complete recorded statement against the two reviewed statements from those trials.

Each scratch build records its experiment in `sdk.json`. The launcher uses the registered labels to select readers through `ORDER_DETAILS_READER` at startup. The [guard template](generated/ReadGuard.cs.in) supplies the verification code only in the untimed copy.

The `--queued` builds embed absolute debug-symbol paths in service binaries. A fresh workspace can therefore produce different SHA-256 hashes from the archive at the same SDK revision. To compare two harness revisions byte for byte, use the same absolute workspace path and toolchain for both builds, moving the first build aside before preparing the second. Within a run, keep checking the launched binaries against that run's manifest.

The [benchmark archive branch](https://github.com/cohesivesystems/cohesive/tree/benchmarks/order-details-208-70bbb8c2) preserves the SDK history used before the three build revisions were arranged in a linear series. To fetch the historical inputs into a single-branch clone, run `git -C "$COHESIVE_SDK" fetch origin refs/heads/benchmarks/order-details-208-70bbb8c2`.

The older prepared comparisons use verification-only recipes named `archive-hot`, `archive-order`, `archive-partition` and `archive-pinned`. The manifests preserve the original revision, local changes and patch hashes alongside the recorded labels. The original partition comparison used one adapter for both treatments. The pinned comparison uses two. All saved measurements and plans retain their original values.

The [native launcher](order/run_native.py) runs guards and three fresh trials. The [fixture](../../../../cohesive_evals/order_details/fixture.py), [collector](../../../../cohesive_evals/order_details/sampling.py) and [paired statistics](../../../../cohesive_evals/paired.py) are shared by the probe commands. Set `PYTHONPATH` to the evaluation checkout root.
