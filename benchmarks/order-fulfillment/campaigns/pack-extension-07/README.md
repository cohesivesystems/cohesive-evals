# A smaller starting point for an order command

[Issue #324](https://github.com/cohesivesystems/cohesive-evals/issues/324) · [Read and edit counts](exposure.csv) · [Replay evidence](replay.json) · [Prototype](../../tasks/pack-extension/command-host) · [Replay instructions](../../tasks/pack-extension/README.md#command-registration-probe)

**Give the author a working migration entry point and a place to register a command.** A manual port of a passing implementation added one production file and changed no existing production files. The original author touched four. This reduces the number of places where an author has to coordinate edits. It costs 53 additional starter lines. No new model sessions ran.

## Why these changes

The [20 earlier sessions](../pack-extension-06/README.md) retrieved 1,324,653 matched production source bytes before the first edit. Of those, 416,102 (31%) came from files the corresponding author never modified. Some of those reads help verify invariants. The byte count alone cannot predict token savings.

| File | Sessions with a match | Sessions editing it | Matched bytes |
|---|---:|---:|---:|
| FulfillmentBackend.cs | 20 | 20 | 258,072 |
| Program.cs | 20 | 20 | 81,475 |
| FulfillmentQueries.cs | 20 | 10 | 146,218 |
| FulfillmentPostgresMappings.cs | 20 | 0 | 97,672 |
| FulfillmentDemoIdentity.cs | 20 | 0 | 19,152 |
| RepositoryBindings.cs | 19 | 0 | 29,436 |

The counts include repeated matching blocks of at least 100 bytes using the [previous audit method](../pack-extension-06/README.md#what-the-authors-read). A match does not imply the author understood or needed the whole file.

Reviewing the 20 Program.cs diffs showed all added migration handling. In 17 that accounted for the entire change including comments. Three also registered a route. The task changes no schema, yet the evaluator invokes the offline entry point twice. The [migration patch](../../tasks/pack-extension/command-host/migration.patch) runs normal initialization and exits before serving. This change can be tested independently. Future tasks with schema changes still need an actual upgrade.

## What the author sees

Start with [OrderState.cs](../../tasks/pack-extension/command-host/OrderState.cs) and [OrderCommands.cs](../../tasks/pack-extension/command-host/OrderCommands.cs). They contain 65 and 40 nonblank lines respectively. State definitions moved verbatim. The host exposes the shared domain, partition, prepared command policy and a fresh order details read. The rest of the application remains accessible. An author can inspect mappings for schema changes or look up an SDK method when needed.

The [reference port](../../tasks/pack-extension/command-host/ExtendPack.cs) declares the query, three transitions, process and route together. Registration begins with these two lines inside the partial Map method.

```csharp
var pack = new ExtendPack(Domain);
var extendPack = Prepare(pack.Command, pack.ByOrder.Reference);
```

The host checks the fixed demo actor, effective scope, partition, capability and grant expiry. Each command names the queries it may use. The role check, refusal precedence and response shape live alongside the command. The helper assumes string IDs, state-only writes, a ten-second timeout and up to five attempts for confirmed conflicts. The original submission allowed twelve attempts and checked the demo actor with a resource partition check. This port also checks the scope and grant. The fixture exercises one fixed identity. It cannot establish correctness for arbitrary caller policies.

This prototype supports one partial Map implementation. Additional commands can share that method with one registration call per command. Multiple independent implementations of that partial method would not compile.

## What changed in the replay

I chose original-layout repeat 2 from [the earlier trials](../pack-extension-06/trials.csv) because it already kept the query and two transitions in the command. It was the cheapest original trial. This is a feasibility check on a favorable case.

| Measurement | Saved submission | Manual port |
|---|---:|---:|
| Starter production LOC | 913 | 966 |
| Existing production files edited | 3 | 0 |
| New production files | 1 | 1 |
| Net production LOC added | 111 | 104 |
| Total production LOC | 1,024 | 1,070 |
| Net test LOC added | 149 | 149 |
| Application checks | 38/38 | 38/38 |
| Added tests | Passed | Passed |

The seven-line reduction in the command equals the size of the migration change. The full application grew by 46 lines. The proposed 105-line reading path excludes tests, task instructions and SDK examples. The experiment has not measured any reduction in actual reading or tokens.

The [probe](../../tasks/pack-extension/command_probe.py) checks the archived starter, database and participant patch hashes and retains SDK a8bfd322. It stages only the two starter files and two patches. With no solution present the application returned 404 at the first new-route assertion after two migrations. The separate simulated positive control passed all 38 checks. Both starter and port test suites passed. The port reuses the original participant tests with one stock handle reference updated. The real HTTP command passed all 38 checks on a separate restore including contention, forced rollback, restart and shipping. The earlier grades remain unchanged.

## Next measurement

Give both arms the same migration entry point. Compare the current application with the command host and state file on the same SDK. Use five randomized pairs, recording actual pre-edit reads, remaining input, output, charged tokens, implementation and total LOC, existing files edited, completion and independent checks. A useful result would reduce whole-session cost at equal correctness. Earlier navigation experiments showed why early input alone can be misleading.
