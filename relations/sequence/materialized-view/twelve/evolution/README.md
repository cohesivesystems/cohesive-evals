# Evolving Load Search

**COH-166 · stages 8–14**

The [public-plan comparison](pilot/public/FINDINGS.md) produced 50 submissions from 52 scheduled slots. Cohesive used 22.6% fewer charged tokens across 24 matched pairs. Reviewed follow-ups accounted for most savings. Follow-ups to each model’s own code were within 0.1% overall.

The [stage 10 offline preview rerun](pilot/preview/README.md) covered eight new sessions. All four Cohesive submissions and both GPT conventional submissions passed. GPT used 3.6% fewer charged tokens with Cohesive. The preview API and example changed together.

[Stage 10 investigation](pilot/STAGE10.md) found that 96.8% of GPT’s extra charged tokens for the composite relationship came after the first successful edited build. Both Cohesive attempts used temporary programs and reflection to check the compiled plan.

The [unified registration rerun](pilot/names/FINDINGS.md) completed 52 sessions. All eight final applications passed after SQL observation corrections. Cohesive used 11.1% fewer charged tokens overall, with opposite results for GPT and Claude.

The [earlier inline projection rerun](pilot/inline/FINDINGS.md) covers 52 fresh sessions. GPT completed both cumulative chains. Claude’s Cohesive chain failed when adding composite lookups. See the separate diagnostic scores for conventional SQL variants.

The [authoring pilot](pilot/FINDINGS.md) completed all 52 sessions. It reports original and diagnostic grades separately.

Does maintaining a working application become cheaper as its relationships change? Measure the effort to deliver each correct change and how often earlier behavior breaks. The [earlier study](../authors/LOC.md) found shorter Cohesive submissions. The [reader experiment](../authors/readers/README.md) saw every edit pass. Neither establishes what happens after several changes to the same code.

Read the [business requirements](requirements.md) and the [acceptance table](obligations.md) together. The labels in the table are stable case IDs. They do not prescribe tests or SDK features.

## Using the compiled relation

The [current starter](references/Cohesive.cs) exposes the same compiled objects used by the database views. With a page of loads and typed sample tables, call the public read-only property directly.

```csharp
var page = await LoadSearch.Plan.PreviewAsync(loads, samples, limits);
var documents = page.Rows;
var requests = page.Lookups;
var affected = page.AffectedRoots(before, after);
```

At stage 14, use `LoadSearch.RoutePlan` with the route inputs only. The [standalone consumer](pilot/public/Preview.cs.txt) checks both views from a separate assembly. Preview covers the supplied page. The database scorer still checks persistence, paging and recovery. Public plan access is a convenience for the starter and adds no scoring requirement. The eight preview sessions above used the previous private field.

The [broader comparison](pilot/public/README.md) prepares both arms for stages 8–14 with the native observer and the same offline guide and SDK feed used in the stage 10 rerun.

## Approved changes

| Stage | Behavior | Why it matters |
|---|---|---|
| 8 | Show a nullable customer reference exactly as stored. | Establish a small change with no new relationship. |
| 9 | Show the customer's account manager. | Add a shared, optional lookup reached through another entity. |
| 10 | Prefer a customer-specific facility name. | Distinguish a missing override from a missing facility and limit who is affected. |
| 11 | Keep the primary equipment field and list additional assignments separately. | Preserve existing clients while supporting multiple pieces of equipment. |
| 12 | Hide cancelled stops from search. | A hidden stop must be able to reappear with current data. |
| 13 | Make dispatch notes follow their shipment. | The owner can change without a note event. |
| 14 | Publish a separate route summary per load. | Check consistency and update scope across two outputs with different dependencies. |

Stage 13 changes business ownership on a fresh schema. Stage 14 gives each output its own publication and retry boundary. Neither stage asks for a live schema migration or a distributed transaction.

## SQL observation

The [driver observer](scorer/Probe.cs) records normalized SQL and original arguments. Stage 10 checks the exact multiset of customer and facility pairs in one bounded read. Zipped arrays and JSON recordsets can appear on either side of the join. JSON property names follow the declared record columns. The observer distinguishes reverse lookups from hydration and checks cursor, sort key and limit positions for recognized array scans. It recognizes specific SQL forms. It cannot prove join semantics from the parameter values alone. The fixture independently checks output, overflow and affected roots.

Qualification runs [30 existing](pilot/names/ObserverControls.cs.txt) and [20 additional](scorer/SqlControls.cs.txt) driver controls before the reference cases. Malformed and unrecognized alias inputs are recorded as unsupported observations. Valid arrays containing crossed or duplicated pairs still fail the exact-pair check.

The [isolated replay](pilot/observer-replay.json) reproduced all 104 reviewed outcomes. It used each cohort’s sealed applications, SDK, images and grading program with only the probe and stage 10 pair assertion replaced. The assembled program hashes matched the current qualification for every stage. The unified cohort had 46 passes and the inline cohort had 36. Historical primary grades remain unchanged.

The [regression test](../../../../../tests/test_load_search_evolution.py) reconstructs each score digest using primary grades for stages 8–9 and the [unified](pilot/names/combined.json) or [inline](pilot/inline/replay.json) diagnostic grades for stages 10–14. It includes the session name, source digest, outcome kind, passed prefix length, first failure and fresh-process readback. This checks agreement with previous reviews on known submissions. New SQL forms can still require observation changes.

## Reference qualification

Both references pass the [recorded qualification](qualified-current.json) through stage 14. Each cell below counts application code lines in the selected C# file using [cloc 2.08](../authors/size.py), including all application helpers. Checks accumulate by stage. Each defect was compiled separately into each arm and first failed at the listed obligation.

| Stage | Checks per arm | Conventional LOC | Custom SQL LOC | Composed LOC | Derived LOC | Seeded application defect | First failure |
|---|---:|---:|---:|---:|---:|---|---|
| 7 | 14 | 221 | 68 | 68 | 70 | Twelve-input starter | — |
| 8 | 20 | 233 | 73 | 73 | 71 | Ignore reference-only edits | EV-08-2 |
| 9 | 22 | 247 | 76 | 76 | 74 | Ignore manager changes | EV-09-1 |
| 10 | 25 | 308 | 204 | 104 | 79 | Treat an empty alias as missing | EV-10-1 |
| 11 | 28 | 348 | 270 | 130 | 85 | Deduplicate assignments by equipment | EV-11-1 |
| 12 | 31 | 349 | 271 | 130 | 85 | Skip cancellation | EV-12-2 |
| 13 | 34 | 356 | 280 | 136 | 85 | Forget the old shipment on reassignment | EV-13-3 |
| 14 | 38 | 376 | 305 | 161 | 105 | Omit alias delivery to the route view | EV-14-2 |

The three Cohesive columns compare [custom SQL helpers](https://github.com/cohesivesystems/cohesive-evals/tree/2537319d4f3eb00ec939f6fd062dbc474ae6d775/relations/sequence/materialized-view/twelve/evolution), [explicit page composition](https://github.com/cohesivesystems/cohesive-evals/tree/5e219ef9611d5507bc9e524da3017231177cf035/relations/sequence/materialized-view/twelve/evolution), and the [current reference](references/Cohesive.cs). The current stage 7 starter uses the same view factory and source registrations as stage 8, with the original twelve-input contract. The stage 8 change adds the customer reference. The archived authoring runs keep their original starter and [qualification](pilot/inline/qualified.json).

The [pilot reference](https://github.com/cohesivesystems/cohesive-evals/blob/3a748563fc85d4a03d79d4376d7f2c58c98c24eb/relations/sequence/materialized-view/twelve/evolution/references/Cohesive.cs) used 122 lines at stages 11 and 12, 128 at stage 13 and 151 at stage 14. The [equipment revision](https://github.com/cohesivesystems/cohesive-evals/tree/6fa2f534bef3a39d2e745d650ec0d11de839b1c5/relations/sequence/materialized-view/twelve/evolution) reduced stage 11 to 109 lines and stage 14 to 141. The [text-specific revision](https://github.com/cohesivesystems/cohesive-evals/tree/b3251a2f967d20fb5d25a5fdb1c1f7509e93c21e/relations/sequence/materialized-view/twelve/evolution) used 123 lines at stage 14. The parent-binding revision used 126 lines at stage 14.

The [fluent factory revision](https://github.com/cohesivesystems/cohesive-evals/tree/12e76cd714141e356e65a9e876f1988b45d7f669/relations/sequence/materialized-view/twelve/evolution) used 123 lines at stage 14.
The current reference projects the unchanged positional records via typed constructors.
Both views call `Visits` to declare the relationships, fallback and ordering once.
Each call creates a fresh `RootedCollection<Visit>` for its branch. The constructor
uses `visits.Items` for the result. Shipments, events, notes and assignments
use inline `Select` expressions. Both forms infer the child identity from the
source shape. For example, two assignments of the same equipment remain
distinct because their assignment IDs differ. The [previous reference](https://github.com/cohesivesystems/cohesive-evals/tree/fef57cac916b0fa51ea6e5462ffc9ae690b8a46e/relations/sequence/materialized-view/twelve/evolution)
used explicit collection keys and 109 lines at stage 14.

The current stage 14 total includes 89 lines for the two view factories and 16 for
[the scorer entry points](references/EntryPoints.cs). These adapt the fixed constructors
and count-free Task signatures. The application calls `LoadSearch.Open` and
`LoadSearch.OpenRoutes` directly. Both return `IMaterializedView<T>`, which ignores
unrelated physical input types. The application supplies source names, relationships and document mappings.

The main view registers physical sources with `Input<T>` from stage 7. Route search shares those registrations for the sources it needs.
For example, `.Input<Stop>("stops")` reads by load initially, then adds the
stage 12 filter without changing the registration. `.Input<Facility>("facilities", db.Lookup)`
uses the MongoDB serializer for the inferred target identity. The alias input
uses both join columns. At stage 13 only the relation changes to read notes by
shipment. The root paging key also comes from the relation. The selector in
`Open` identifies the output document.

`ForIndexedSources` keeps the grouped layout, indexed reverse lookups, 100 source rows
and four concurrent reads. Its default dependency budget is 32 times the larger of
the root and source limits. Stages 8 and 9 previously used a multiplier of 16.
The contract, scorer and conventional implementation are unchanged.
Cohesive controls mutate delivery or readback at the entry points.

- Stage 10 declares a composite left lookup with two `On` clauses. Missing customers or facilities suppress the pair request. `For` associates the match with each stop, including repeated visits. Both views project `aliases.Row.Name ?? sites.Row.Name`, preserving an empty alias. The Cohesive negative control still converts empty names to null at public readback.
- Stage 11 follows each reference from its parent binding. Both primary equipment and assigned units use `Optional<EquipmentType>(e => e.TypeId)` on their respective equipment bindings. The three equipment tables infer their lookup columns from the relation. The SDK retains reverse memberships for shared targets, including unresolved keys, so a change reaches the union of both paths. Even though primary equipment appears first, the plan waits for assignments and issues one bounded lookup per source. Assignment IDs preserve repeated equipment. The Cohesive negative control now collapses duplicates at public readback because the application no longer assembles the page collection itself.
- Stage 12 adds `.Where(s => !s.Cancelled)` to the stops collection. The provider excludes cancelled stops before counting rows and evaluates cancellation on both change images.
- Stage 13 changes the notes relationship to `shipments.Children<DispatchNote>(n => n.ShipmentId)`. The SDK retains load ownership for moves and empty shipments. The document collection mapping stays unchanged. Stage 14 shares the visit paths across views and consults bound input types to filter unrelated deliveries.

The [conventional reference](references/Conventional.cs) includes [Inputs.cs](references/Inputs.cs) from stage 8 onward. Its SQL joins for assignment and customer keys are bounded relationship reads. The observer counts full root hydration separately. Only the original Cohesive version with custom SQL included Inputs.cs from stage 10 onward. The counts include application helpers and exclude SDK code. These hand-written examples cannot establish authoring effort or a minimum implementation size.

### SDK revision

The [performance pin](https://github.com/cohesivesystems/cohesive-evals/blob/19e7da6d2e7a1d5a30d27412139b8d853ecc3ada/relations/sequence/materialized-view/twelve/sdk-baseline.json) remains cdf7180b. On that revision the stage 14 SDK worker timed out after 120 seconds during the inherited sibling workload with a deleted optional profile. Both the default and typed runs timed out. Those attempts were unqualified. The [earlier investigation](../authors/repeated/README.md) found that an absent optional target can trigger a Cartesian product.

[SDK PR #969](https://github.com/cohesivesystems/cohesive/pull/969) adapts the optional lookup fix from #771 to the two projection paths on #837. The custom SQL and composition qualifications used 5f52a821 and [8944062b](https://github.com/cohesivesystems/cohesive/pull/974) respectively. The public starter pins [a11db86d](https://github.com/cohesivesystems/cohesive/commit/a11db86d17c73beb7da4b30c508e8a08abdb6379) from [SDK PR #979](https://github.com/cohesivesystems/cohesive/pull/979), stacked on #974. Typed pages are enabled with normal fallback allowed.

The [registration replay](pilot/inline/registration-replay.json) isolates the adapter change on
the previous pilot. We copied its locked feed and replaced only
`Cohesive.Adapters.Postgres.dll`. The original sources, observer, scoring programs
and database images were verified against the original grades. Seven reviewed
references passed. Of 26 unchanged Cohesive submissions, the same 20 passed
again and four more passed. Claude’s cumulative stages 10–13 now use the
registered tables and callback for composite reads. Stage 14 reached the same
route-name failure as the reviewed-starter attempt (EV-14-1). Both append
`_route` to the supplied view name. This replay measures compatibility only.
It leaves the original grades and token costs unchanged.

PostgreSQL compiles the lookup and filter at Open. Each join matches two direct string fields against a unique target pair. The operands come from the root and child or a direct optional target of each. The child filter supports a Boolean column or its negation. These paths use distinct physical source types. The exported projection includes the fallback expression and expects filtered rows correlated by child ID. Same-revision rebuilds support replay. Incompatible revisions require pausing deliveries or retrying after cutover or abort. The qualification uses sequential deliveries outside backfills. There is no new performance measurement in this qualification.

### What the scorer observes

- The host supplies the [contract](Contract.cs), [schema extensions](SchemaChanges.cs) and isolated real databases. The [scorer](scorer/Program.cs) runs the original eleven checks, the [three holdouts](../authors/Holdout.cs.txt) and the applicable [evolution cases](cases). Stage 13 associates existing fixture notes with shipment 1 and creates a temporary shipment for the overflow case.
- Literal expected documents and owner sets come from fixture changes. The grader compares the public reads and persisted JSON, observes committed writes with a trigger and records SQL and MongoDB requests at the [driver boundary](scorer/Probe.cs). A separate [readback process](scorer/Reopen.cs) reopens the clean publication after moving the original SQL tables out of the public schema and selecting an empty MongoDB database.
- The scorer knows the two storage layouts and recognizes specific driver query patterns. It is independent of application projection logic. A different storage layout or query strategy may need observer qualification before grading. The harness is for trusted local code. It provides no sandbox for arbitrary submissions.
- The first mismatch stops the ordered schedule. The report keeps passed, failed and unexecuted IDs. A [seeded defect](defects.py) must fail exactly where expected. Injected database errors check storage recovery separately. Build errors, unsupported observations and runner failures receive no defect-detection credit.

### Reproduce

Use the materialized-view/twelve directory with Python 3.13, .NET 10, Docker, the database images identified in the report and a local SDK repository containing the qualification commit. The [runner](qualify.py) extracts the SDK from Git. Each output directory must be new.

```sh
python3.13 evolution/qualify.py /tmp/evolution-all "$sdk"
python3.13 evolution/qualify.py /tmp/evolution-one "$sdk" --stages 14 --arms Cohesive --clean-only
python3.13 evolution/qualify.py /tmp/evolution-edit "$sdk" --stages 10 --arms Conventional --submission /path/to/Search.cs
```

The complete runnable application sources are under each output's `<arm><stage>/references/` directory. To reproduce the code counts, run cloc with `--by-file --skip-uniqueness` on those clean files only. The report records SHA-256 digests of the selected application, contract and assembled scoring program. Each arm and its mutant must use the same contract and scoring program.


## Pilot design

Compare conventional C# and Cohesive C# with GPT and Claude. Use the [qualified SDK revision](#sdk-revision) for the evolution campaign. Record package hashes. If an SDK capability is missing, document the unsupported case and resolve it before freezing inputs. Changing the SDK starts a new cohort.

Run two separate comparisons. Each new session sees the cumulative requirements through its current stage, the updated public contract and schema, and one editable Search.cs. Keep future stages, grading cases and historical answers private. Use the same tool permissions, budget and feedback rules within each model. Record model versions and all supplied material, including any SDK guide, before launch.

1. **Independent changes.** Start each stage from the reviewed passing reference for the preceding stage in that arm. Estimate the cost of that change on a known-good starter.
2. **Cumulative changes.** Start from the same stage 7 reference. Pass the submitted source forward verbatim in a fresh context, even after a behavioral failure. A build failure with a usable source file also carries forward. If no usable source remains, record where the chain stopped and mark later stages unattempted. Never silently substitute a reference or disclose hidden failures.

For a first pilot, use one attempt per model, arm, stage and comparison. Share the stage 8 attempt because both starters are identical within an arm and model. That gives 4 shared starts plus 24 independent and 24 cumulative follow-ups, at most **52 sessions**. Count shared starts once in pooled totals. Rotate arm order and pair by model and stage. This pilot estimates feasibility and exposes failure modes. It cannot establish population success rates.

## How to interpret the results

- Report complete stages, the first broken stage in each chain, and new versus inherited obligations passed. A regression requires evidence that the earlier behavior passed before and failed after the edit. Track persistent failures and repairs separately. Exclude deliberately replaced behavior from regression counts.
- Report build failures, budget stops, unsupported capabilities and infrastructure failures separately. Grade available source at budget stop. A failed build prevents behavioral grading. Show all attempts alongside successful-pair cost comparisons.
- Record uncached input, output, charged tokens, elapsed time, tool calls and tool output bytes. Report cumulative costs through the same stage, including failed attempts.
- Use the [existing line-count convention](../authors/LOC.md) for final code, net growth and lines added plus removed. One editable file makes file count uninformative. Instead, have reviewers mark which responsibilities changed with line evidence (reading, projection, affected-root selection, persistence and recovery). Count each responsibility once per edit and retain disagreements.
- Compare each model separately. A shorter solution with higher authoring cost or more regressions is a tradeoff worth reporting. Keep runtime performance and the earlier campaigns separate.

## Pilot evidence

The original [pilot qualification](qualified.json) pins SDK 5d2425c6. Its inputs and grades remain frozen. No author sessions were rerun for these reference changes. The [frozen input manifest](pilot/manifest.json) covers 14 packets. Both offline freezes produced identical hashes. After authorization, all 52 author sessions ran with the pinned settings. See the [results and limitations](pilot/FINDINGS.md) and [reproduction guide](pilot/README.md). A new SDK or qualified observer starts a separate cohort.
