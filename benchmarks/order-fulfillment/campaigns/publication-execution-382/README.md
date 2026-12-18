# Publication transaction, token use and retry diagnosis

[SDK #1077](https://github.com/cohesivesystems/cohesive/issues/1077) · [Retry #381](https://github.com/cohesivesystems/cohesive-evals/issues/381) · [Evaluation #382](https://github.com/cohesivesystems/cohesive-evals/issues/382) · [Original campaign](../publication-context-375/README.md)

## Same failed submission, three replays

All three use SDK [53f164e7](https://github.com/cohesivesystems/cohesive/blob/53f164e7/src/adapters/Cohesive.Adapters.Postgres/PostgresPerInputIndex.Context.cs) and independent restores of the original stores. Counts are nonblank source lines, excluding SDK and generated code. Trial 2 submitted no tests. We retained its original failed grade and ran no new authoring sessions.

| Trial 2 variant | Quantities.cs | Production change | Whole application | Independent result | Scan entries |
| --- | ---: | ---: | ---: | --- | ---: |
| [Submitted](submitted.json) | 49 | +180 | 1,420 | Tagged PUT returned 500 | Incomplete |
| [Manual repair](manual.json) | 48 | +179 | 1,419 | Pass | 13,664 |
| [Helper](helper.json) | 43 | +174 | 1,414 | Pass | 13,686 |

The submitted code used db.CreateCommand(query) and reassigned its connection and transaction. Npgsql rejects this. The [manual fix](../publication-context-375/diagnostic.patch) constructs the command on an open connection. Its tagged path includes the following steps.

```csharp
await using var tx = await connection.BeginTransactionAsync(ct);
await PublicationContext.SetAsync(tx, PublicationTelemetry.ContextPrefix,
    traceparent[0]!, version[0]!, "api", startedAt, ct);
cmd.Transaction = tx;
var result = await cmd.ExecuteScalarAsync(ct);
await tx.CommitAsync(ct);
return Reply(result);
```

The [helper port](helper.patch) keeps header validation and parameter binding in the application. The callback receives an already bound command. It returns a materialized value. Successful completion commits. Exceptions leave the transaction to roll back on disposal.

```csharp
return Reply(await PublicationContext.ExecuteTaggedAsync(db, query, tag, (cmd, ct) =>
{
    cmd.Parameters.AddWithValue("id", (string)context.Request.RouteValues["id"]!);
    if (context.Request.RouteValues["sku"] is string sku) cmd.Parameters.AddWithValue("sku", sku);
    if (change?.Milli is long value) cmd.Parameters.AddWithValue("milli", value);
    return cmd.ExecuteScalarAsync(ct);
}, context.RequestAborted));
```

This port passes null for ordinary writes and reads. Those paths now start an explicit transaction too. Latency was not benchmarked. SetAsync remains available for an existing transaction. The SDK grew by 24 production lines, with a further 53 net lines for tests, examples and discovery. [CLI and MCP parity](parity.json) covers the two compiled examples.

## Historical controller activity

[Ten frozen traces](activities.csv) reconcile to the charged and gross totals in each published row. The following are arithmetic means per session, rounded independently, so categories are additive before rounding. The historical report used medians. All ten sessions hit their budget.

| Activity | #1060 charged | #375 charged |
| --- | ---: | ---: |
| Opening input | 2,308 | 6,353 |
| SDK discovery and MCP | 9,775 | 11,988 |
| Database probe | 3,418 | 4,500 |
| Inspection | 7,332 | 6,954 |
| Editing | 7,620 | 8,098 |
| Build and execution | 3,894 | 5,479 |
| Mixed | 18,396 | 13,908 |
| Other or unassigned | 9,893 | 3,726 |
| **Total** | **62,636** | **61,006** |

The controller reports usage by request. [Attribution](activities.py) assigns uncached input to the preceding action batch and output to the current one. Cached input is recorded separately. Shell classification uses the suite's activity signals with specific handling for the warehouse database probe, SDK commands and reflection. Mixed batches stay mixed. No identifiable action means unassigned. These are estimates of activity-associated usage, including context rereads. They cannot isolate a particular tool's causal cost.

- Requests averaged 22.4 then 25.8. Mean cached input grew from 800,723 to 943,439. That increase accounts for the gross increase. Mean uncached input rose from 49,866 to 51,468, while output fell from 12,770 to 9,538.
- All sessions opened with 12,420 input tokens. #375 trials 1 and 2 got zero cache credit on that request. The other eight got 10,112 each. Balance or stratify by opening cache hits before drawing conclusions about SDK efficiency.
- #375 trial 2 spent 12,420 on opening input and an estimated 13,369 on seven database probe requests. A schema and fixture inspection command is worth testing. The agent exhausted the budget without a test project. Trial 1 also started cold and still passed both checks.

## Retry evidence

The original [W88 mismatch](../publication-context-375/replay-first.json) had one recorded HTTP 200 but one reported retry. The SDK counts transient replacement failures, including transport failures without a status. The frozen relay appends to its ledger after a simulated fault or a completed upstream response. It misses a request interrupted before either event.

The [probe](retry_probe.py) instruments a temporary copy of that relay and uses the #375 control on its original SDK. The [normal replay](disconnect-0.json) passed all waves with 13,507 reads. In the [fault replay](disconnect-1.json), W88 arrived twice. Closing the first request before forwarding left exactly one 200 in the response ledger and produced a receipt with one retry. The unchanged grader reproduced correlation-W88. This demonstrates a sufficient cause. The original run has no arrival evidence to identify its precise transport failure.

For a future protocol version, log request arrival, upstream completion and client disconnect separately. Treat an unexplained count mismatch as requiring transport evidence. Preserve the explicit 503 checks and original grades. A relay alone cannot see failures before arrival.

## Reproduction

Use the prior [workspace and Python setup](../publication-context-375/README.md#reproduction). Before and after refer to the private #1060 and #375 workspaces. Keep the #375 control intact. Stage a separate directory using the original #361 starter with the [new manifest](dependency-manifest.json), matching tools and package snapshot. From this directory run the following commands with an empty output directory.

```sh
python3.13 check_tools.py "$NEW"
python3.13 compare.py "$NEW" "$AFTER" "$OUT"
python3.13 retry_probe.py "$AFTER" "$OUT"
python3.13 activities.py "$BEFORE" "$AFTER" > "$OUT/activities.csv"
python3.13 -m unittest test_activities
```
