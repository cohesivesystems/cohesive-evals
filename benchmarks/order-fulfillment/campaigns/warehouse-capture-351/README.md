# Warehouse author comparison · #351

Five blocks each cover three starters at two depths. One trial per starter contains two fresh GPT 6.2 Sol sessions. Historical import starts after ranked picking. Search cutover starts after a known passing import in that stack. This isolates discovery at cutover from failures on import. Paired successes are not end-to-end sequence passes. Within each block run import first, then cutover, randomizing starter order independently with seed 351.

[Input hashes](pins.json) and [dispatch order](order.json) were frozen before authoring. Use Codex CLI 0.177.3, inherited effort, 45 minutes and 60,000 uncached input plus output tokens per fresh session. Record usage at the notification boundary, including overruns. Gross includes cached input. Keep budget stops and any resulting code in the denominator. Separate controller and fixture errors from build, migration, startup and named HTTP failures.

- Cohesive uses the #348 C# handoffs, package version `0.1.0-eval.55be1866`, the local CLI and a package-only MCP server. Both resolve the compiled venue example through the shared catalog. No solution snapshot or task-specific SDK hint is given.
- The two #340 Alchemy starters use the same locked Node image. Raw SQL persists snapshots under a database lock. Native persists events via Effect Cluster and mirrors them to SQL. Agents can choose implementation techniques on both tasks.
- The six live controls passed before dispatch. Each new submission gets a separate offline build, a fresh restore, two migration invocations, and the same task-specific live verifier. The C# reference controls create their schema at startup. Candidate C# upgrades get an explicit `--migrate` requirement equivalent to Node.
- The primary score is the live task contract. It excludes participant test quality, the additional fault probes from reference qualification and any requirement to use a particular API. A difference between stacks cannot isolate the effect of discovery.

## Replay

Use Python 3.13. Set `PYTHONPATH` to the pinned #340 checkout at 9554b0f5, its order-fulfillment task directories driver, ranked, remainder, historical and search-cutover, and benchmarks/sdk-discovery. That revision provides both runtime adapters for the same verifiers. Run [run.py](run.py) in a new interpreter per invocation.

1. Use the #338 ranked handoffs and #340 historical reference outputs. Use [native-warehouse](../../tasks/native-warehouse) at 4f91cfa7 for the reconstructed C# parent and completed import. Keep only the application C# files at the appropriate depth and the original contract, schemas, solution, global.json and build properties. Use the original application project with Cohesive references repinned and Cohesive.Adapters.Elastic added. Restore, stage the locked packages offline and copy the project lock to the root for lookup. Place each C# tree under `ROOT/trees/TASK/cohesive-mcp/work`.
2. Publish CLI and MCP into `ROOT/tools/PROJECT` and export `ROOT/packages.json` using the suite's PackageSnapshot.cs against the common C# lock and packages. Check that CLI snippet and MCP learn return WatchMappedThrough and lookup finds the locked method. Use `freeze RANKED HISTORY TYPESCRIPT` after the root argument for the three handoff directories. Use `pin BINARY` to fingerprint local inputs and compare with the published pins before using them.
3. Place qualified reference work directories under `ROOT/controls/1-TASK-ARM/work` for indices 0–5. Run `python3.13 run.py ROOT control INDEX` for each. Run `python3.13 run.py ROOT author INDEX BINARY` then `python3.13 run.py ROOT grade INDEX` for indices 0–29. Use freeze_session.freeze to retain the diff, usage, events and grade before discarding transient builds. Do not dispatch an already authored index again.

[Packaged parity](parity.json) records both CLI and MCP methods and examples. Run `python3.13 parity.py ROOT` before dispatch. [Control observations](controls.json) omit the repeated history page rows.

## Results

The live grader passed 29 of 30 independent submissions. Both Alchemy starters passed both tasks in all five blocks. Cohesive passed both in four blocks. Every Cohesive author reached the token cap. The shorter Cohesive cutover submissions delivered less test code.

Each table cell for tokens and lines is a median over all five trials, including the failure and budget stops. See the [trial CSV](results.csv) for individual grades, elapsed seconds, example exposure and submission hashes.

| Task | Starter | Passed | At cap | Charged | Gross | Net production LOC | Net test LOC |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Import | Native Alchemy | 5/5 | 0 | 37,912 | 545,051 | 142 | 228 |
| Import | Raw SQL Alchemy | 5/5 | 0 | 41,625 | 624,883 | 126 | 240 |
| Import | Cohesive | 5/5 | 5 | 60,874 | 1,010,532 | 182 | 362 |
| Cutover | Native Alchemy | 5/5 | 1 | 51,373 | 777,471 | 237 | 218 |
| Cutover | Raw SQL Alchemy | 5/5 | 2 | 48,542 | 624,754 | 226 | 222 |
| Cutover | Cohesive | 4/5 | 5 | 60,670 | 966,835 | 103 | 0 |

Across ten scored sessions native Alchemy used 457,421 charged tokens (5,935,089 gross), raw SQL Alchemy used 480,176 (6,029,546 gross) and Cohesive used 608,240 (10,130,409 gross). Budget stops censor the cost to finish. All reported grades apply to submitted code at stop, even if a turn was incomplete.

### What the patches and tool results show

- All five Cohesive import authors built custom workers. None used MapImport. All 20 TypeScript changes added SQL and timers, including those on the event-sourced starter. The Alchemy comparison measures the effect of the starter and inherited architecture. It does not require a native implementation of the new feature.
- On cutover, the venue snippet appeared in four of five Cohesive tool traces. Two included MCP results and shell output, and two included shell output alone. Exposure requires the exact generic call in a returned tool result. This does not establish that the model understood it. Trial 1 queried Elastic, which yielded no matching topic in the packaged CLI. Trial 2 retrieved the full example through both tools and wrote SQL triggers and a change table.
- The two custom publishers added 305 and 296 production lines. The three using PostgresPerInputIndex added 91, 103 and 90. All three used explicit WatchThroughMutable. Trials 4 and 5 used WatchMapped for stock. None used WatchMappedThrough. These choices were self-selected. A randomized comparison is needed to estimate the effect of the example.
- Only one of five Cohesive cutovers added counted test lines. All ten Alchemy cutovers did. Counts follow transfer.sizes for nonblank C#, TypeScript, JavaScript and SQL lines including comments, excluding generated outputs and packages. The tests directory or a .test. filename determines test classification. These are scope diagnostics. There was no independent score for participant tests or comprehension.
- The C# starters had 1,069 and 1,150 production LOC, native Alchemy 529 and 602, raw SQL Alchemy 465 and 538. SDK internals are excluded. The two tasks have different inherited test suites and the C# controller also asks about Assurance and Simulation. Any stack differences include those effects.

### Failure replay outside the scores

Trial 3 used explicit watches, an on-demand index and a retry predicate that missed the SDK's provider exception. During the write block the host stopped responding on /warehouse-publications. Replaying the frozen diff reproduced a connection refusal on a pick read. The worker log identified ElasticMaterializationTransportException during create-index (HTTP 403), followed by StopHost. Adding only the following guard before the original predicate passed the complete verifier on an independent restore.

```csharp
if (exception is ElasticMaterializationTransportException { Retryable: true })
    return true;
```

[Diagnostic replay](diagnose.py) uses the frozen trial 3 submission. The repaired verification observed 3 activation read rounds, 195 ms for stock visibility, 276 ms for the move and 4 external reads. The original grade remains a failure. Follow-ups cover [search terms and import guidance](https://github.com/cohesivesystems/cohesive/issues/1039) and [provider-aware retry and publication composition](https://github.com/cohesivesystems/cohesive/issues/1051).

### Infrastructure and verification

Two infrastructure interruptions were kept separate. Trial 4 native cutover lost the host trace to a full disk before a terminal report. Its last observed usage was 28,044 charged and 181,977 gross, excluded from scored totals. Docker was started again after its engine stopped. Trial 5 raw SQL import lost its container before inference. Both were repeated from byte-identical dispatch manifests. No behavioral failure was replaced. The [report check](results.py) reapplies all 30 frozen patches, verifies tool inventories and token arithmetic and recalculates LOC. Run `python3.13 results.py ROOT results.csv` on the retained local evidence. The public summary omits raw traces, transient databases and participant worktrees.
