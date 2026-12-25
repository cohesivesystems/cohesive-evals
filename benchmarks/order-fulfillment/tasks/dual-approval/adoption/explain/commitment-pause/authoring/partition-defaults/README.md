# Warehouse pause with per-partition defaults

**Both authors who edited the app used mapped defaults. Two others exhausted the budget exploring the app and SDK.** All four saw the registration example. In [#383](../set-input/) all four wrote initialization SQL. One of four now passed every first check, down from two. This is a discovery result with a completion problem.

[SDK #1089](https://github.com/cohesivesystems/cohesive/pull/1089) and the [nearby library example](starter.patch) changed together. The [assignment](protocol.md) kept the two-warehouse task, executable starter logic, development guide, model, checkpoint, controller and limits fixed. The experiment cannot separate the effects of the example and SDK or establish a CLI advantage.

## First grades

Each row includes 27 common schedules and the second warehouse. Times and charges refer to the fresh sessions. An empty patch preserves the starter exactly.

| Submission | #383 → current passed | Initialization in final app | Charge before first edit, prior → current | Total charge, prior → current | Seconds |
|---|---:|---|---:|---:|---:|
| [1 source](submissions/1-source.patch) | 26 → 14 | Mapped, hosted | 42,064 → 31,586 | 61,462 → 60,431 | 210 |
| [1 CLI](submissions/1-cli.patch) | 25 → 28 | Mapped, explicit call | 52,681 → 29,732 | 60,925 → 65,110 | 238 |
| [2 CLI](submissions/2-cli.patch) | 28 → 14 | No edit | 38,841 → none | 65,420 → 60,404 | 126 |
| [2 source](submissions/2-source.patch) | 28 → 14 | No edit | 29,106 → none | 60,715 → 60,614 | 131 |

All four passed the 14 retained checks. A 400 on valid pause blocked the first source implementation. The unchanged starters lacked the routes and returned 404. Several schedules stop at the same prerequisite. There were no new setup or build failures. In #383 four first outcomes were setup failures and one missed a receipt deadline. All five passed separate rechecks. This time grading ran serially. Keep both sets of first grades intact.

## How authors found the API

The first source author saw the example on command 4 and searched for `AddPostgresPartition` on command 5. The first edit still used SQL. After repairing a registration error and an unmapped identity, the author checked package XML and the README, removed the insert and passed the development check including `postgres.partition.1` on command 26.

```csharp
// 1 source, mapping and host registration, mapping expression abbreviated
storage.Entity(domain.PartnerCommitments, mapping,
    initialForPartition: site => new PartnerCommitments(PartnerCommitments.ControlId, site, Paused: false));
builder.Services.AddPostgresPartition(site);
```

The first CLI author saw the example on command 2 and read package docs before using mapped defaults on the first edit. Hosted registration passed preflight on command 16. The author then replaced that registration with a custom background service that retries transient startup failures while publication is active. The final explicit call uses the mapping, but the earlier host preflight no longer covers that call.

```csharp
// 1 CLI, mapping and call inside PartnerCommitmentBootstrap, mapping expression abbreviated
storage.Entity(domain.PartnerCommitmentPolicies, mapping,
    initialForPartition: site => new PartnerCommitmentPolicy(PartnerCommitmentPolicy.PolicyId, site, Paused: false));
await storage.InitializePartitionAsync(site, cancellationToken);
```

The passing author never invoked the CLI. The second CLI author inspected types and reached targeted snippets on command 22 after 41,985 tokens, then looked up partition registration and service APIs. The second source author also searched the registration API and spent the final commands on reflection and IL inspection in scratch space. Neither produced a production edit. No session ran `cohesive explain`. See [command positions](observations.json), [per-file changes](comparison.json) and [first outcomes](results.json).

All four reached the 60k uncached input plus output limit, including the crossing event. Combined charge fell 248,522 → 246,559 (−0.8%). Uncached input rose 216,608 → 218,637 and output fell 31,914 → 27,922. Recorded shell bytes rose 842,364 → 875,202 across 93 → 97 commands, with one and two missing outputs respectively. Two socket bridge reset warnings occurred around the last pair. Both traces reached their token cutoff without a session error or replacement. With two empty submissions and all sessions capped, these totals cannot establish savings.

## Checks outside the score

- Before dispatch, the reference passed all 28 checks and the grader caught seven planted defects. [Preflight](preflight.json) rejected the wrong host key for explicit and mapped defaults. The previous check accepted the explicit mismatch. A valid mapped copy of the earlier CLI submission passed [warehouse isolation](mapped-control.json).
- The source author's converter read `{}` as a valid command but serialized it without the required `IsEmpty` field. Two isolated changes each passed `control.authority` alone. One preserved the field, the other used the body-free `PostAs` overload. Neither changed the frozen submission or its grade.
- Only 1 CLI added HTTP tests. Its offline suite passed. Its HTTP suite timed out at startup on the carried database and passed after the migration step.
- With the published index restored and PostgreSQL unreachable, both starters and both edited applications exited before serving reads. The hosted source submission failed in partition initialization. The explicit initializer logged a retry, then delivery schema validation stopped startup. Both starters already failed in `PostgresDeliveryWorker.StartAsync`. This separate restart probe is outside the 28 checks.

[Diagnostic outcomes](diagnostics.json) · [Reproduction](REPRODUCE.md) · [Sealed inputs](pins.json)
