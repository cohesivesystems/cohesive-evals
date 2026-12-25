# Materialized Load Search

[COH-166](https://linear.app/cohesive-ari/issue/COH-166) asks how much code an application must own to keep a search document current across two stores. Start with three entities. The first extension tests the cost of adding another dependency after recovery already works.

**Example.** A dispatcher renames a Facility used by five Loads. With a page size of two, all five documents must change, including the last one. An unrelated Load must stay untouched. If one Load visits that Facility twice, both Stops must change in the same document.

## Matched agent pilot

[Results and frozen submissions](pilot/README.md) cover 24 independent GPT and Claude attempts. Each model passed five of six stages per stack. Both missed the initial Cohesive setup and the conventional Facility fan-out check. Both passed fan-out and recovery on the supplied Cohesive reference without changes. These trials measure separate checkpoints. In the [eight-run discovery follow-up](pilot/discovery/README.md), both models passed stages 1 and 2 on both stacks with an SDK quickstart available to the Cohesive authors.

## Lean/Rust qualification

The [Lean/Rust reference](lean-rust/README.md) passes all six stages (MV-01 through MV-15) on PostgreSQL and MongoDB. The scorer detects the truncated Stop binding at MV-02, the dropped Stop with no matching Facility at MV-04, a missing previous owner on a Stop move at MV-07, truncated Facility dependencies at MV-09 and MV-11, premature progress at MV-12 and MV-13, and an ignored Carrier rename at MV-15. This is separate from the six-stage C# comparison below.

## Reference qualification

Both references passed all 15 obligations on PostgreSQL 17 and MongoDB 8. The scorer detected ten application defects and two injected storage faults at the intended checks. The [recorded results](qualified.json) include every stage, input fingerprints and image IDs.

The [conventional implementation](references/Conventional.cs) uses keyset pagination, a batched Stop query, a MongoDB lookup and a left join for Carriers. Indexed source queries find the owners of changed Facilities and Carriers. The application stores documents and a generation cursor in PostgreSQL. A page and its cursor commit together. One transaction switches publication and removes the old generation.

The [Cohesive implementation](references/Cohesive.cs) declares optional relationships from typed parents. The Stops mapping declares `OrderBy(i => i.Sequence)` on the child collection. The [in-memory mapper](https://github.com/cohesivesystems/cohesive/pull/651) shares that declaration and the ordinal identity tie-breaker. The [SDK](https://github.com/cohesivesystems/cohesive/pull/692) reads flat PostgreSQL records, supplies the MongoDB limit including the overflow row, orders the nested collection and persists the public Document directly. The adapter owns the reverse index, page cursor, publication and transactions.

Compared with [the previous reference](https://github.com/cohesivesystems/cohesive-evals/blob/5c7d3e0f00b83296d51a450a17f7b53b1ce11f5a/relations/sequence/materialized-view/references/Cohesive.cs), the source file went from 108 to 59 physical lines across all six stages. The conventional file remains 199 lines. These counts include directives and whitespace and exclude shared fixtures and library code. Both implementations use the physical Stop column `sequence` (previously `seq`) to exercise the SDK's snake_case convention.

Both implement the [same contract](Contract.cs). The stage selects cumulative C# compilation symbols, so each checkpoint builds independently from one source file per condition. At stage 5 the conventional implementation begins persisting progress between pages. Cohesive supplies that behavior from the first backfill. Both use the source indexes in the shared fixture. The conventional reference assumes serialized delivery and no writes during a rebuild, as specified below.

### Reproduce

Use Python 3.11 or later, .NET SDK 10 and Docker. From this directory run the following commands with a new output path.

```sh
docker pull postgres:17.10-alpine3.24
docker pull mongo:8.0
python3 qualify.py /tmp/load-search-qualification
```

Add `--stage 5` for just the recovery checkpoint, including its earlier checks. The [runner](qualify.py) verifies the SDK manifest, restores with the two condition-specific lockfiles and uses NuGet.org for uncached dependencies. It starts disposable services on loopback. Each build runs in its own database. The output contains per-case source copies, build and execution logs, observations and a final report. A failed qualification writes failure.json. Setup, compiler, runtime and unsupported instrumentation failures cannot earn mutation credit.

### What the scorer observes

* The [fixture](scorer/Fixture.cs) computes the expected projection from its own records. The [scorer](scorer/Program.cs) compares the complete published key set, persisted JSON and public reads. The [change cases](scorer/Cases.cs) also backfill a second view and compare both against the same independent projection.
* [Driver probes](scorer/Probe.cs) observe Npgsql command parameters and MongoDB find filters. A PostgreSQL trigger records committed root writes and injects a storage exception on a selected root. A fresh process reads with the source tables hidden and MongoDB unavailable. A separate restart test delivers Facility renames through new connections.
* After an owner disappears, a stale Stop event can cause a point lookup of that missing owner. It cannot recreate a document or write unrelated roots. The initial scorer required zero lookups in this case. The conventional reference exposed this overly strict expectation during development.
* Instrumentation covers the two reference schemas, their SQL patterns and MongoDB key filters. Other storage layouts and query strategies require an observation adapter before grading. The current runner executes trusted references and mutations in process with the scorer. Agent submissions require isolation and removal of future stages and private checks.

### Application defects and storage self-checks

The [obligation catalog](scorer/obligations.json) associates each named check with a stable ID, stage and qualification target. Reordering test methods does not change verdict IDs. The [runner](qualify.py) checks coverage against this catalog. Every negative control must fail its target. The [report](qualified.json) also records collateral failures.

**Ownership matters for interpreting these results.** A conventional author writes the reverse lookup loop and chooses when to advance progress. The Cohesive application delegates both decisions to the adapter. Its public delivery and backfill calls expose neither cursor. This removes two opportunities for application mistakes on this path. It does not establish a lower observed defect rate or rule out SDK defects.

| Stage | Conventional application defect | Cohesive control |
| --- | --- | --- |
| 1 | Truncate the Stop query | Replace the bounded table binder with a custom reader returning one Stop |
| 2 | Drop Stops without Facilities during projection | Drop those Stops on public read |
| 3 | Refresh only the new owner | Discard the prior Stop image |
| 4 | Stop the reverse lookup after one page | Storage self-check truncates the persisted owners before delivery |
| 5 | Advance progress before committing a page | Storage self-check advances the cursor after the failed page rolls back |
| 6 | Ignore Carrier renames | Ignore Carrier renames |

The [application mutations](scorer/defects.py) modify temporary source copies. The [storage self-checks](scorer/StorageFaults.cs) run through the independent fixture connection against the disposable database. The separate [SDK test fixture](https://github.com/cohesivesystems/cohesive/blob/90f30c6b76508fb2ea66ec524404e3a97407c6e2/src/Cohesive.Tests/Storage/Conformance/RootedViewTestFaults.cs) owns the injection SQL and guards the storage version and cursor. The scorer checks exactly which owners were removed. An unsupported schema, unexpected cursor or ineffective injection fails qualification. The scorer still observes storage operations by table name. The self-checks’ application source hashes must equal the passing reference hashes. They measure the scorer's ability to detect corrupted state and are excluded from the application defect count.

## Shared task contract

Give conventional C# and Cohesive.Relations the same task text, source schema, drivers, connection factories, operation signatures and limits. Supply a disposable database host and change delivery harness. Each solution owns its application queries, mapping, persistence and maintenance logic. Both may use idiomatic libraries in their pinned environment. Include all solution-specific setup and SQL in the comparison.

* PostgreSQL holds Load(Id, Reference) and Stop(Id, LoadId, Sequence, FacilityId). MongoDB holds Facility(Id, Name). IDs are stable, globally unique within each entity type and nonempty ASCII strings. Sequence is an integer. Multiple Stops may share a sequence or Facility.
* Persist one PostgreSQL search document per existing Load. Return Id, Reference and Stops ordered by Sequence then ordinal Id. Each Stop contains Id and Sequence. Stage 2 adds nullable FacilityName. A missing Facility leaves the Stop present. A Load without Stops has an empty array.
* The harness initializes storage, requests a backfill, reads by Load ID and, from stage 3, delivers committed changes one at a time. Each delivery supplies before and after images, with a missing side for insert or delete. On failure, retry the delivery and acknowledge only after success. No change capture, concurrent source writes during a scan or cross-store snapshot guarantee is assumed.
* A fresh process must read the published document with source access disabled. Before first publication, reads and supported changes report that the view is unavailable. After publication a missing Load returns no document.

## Cumulative tasks and private checks

Give the author one task at a time with its applicable public contract. Keep fixture values, probes and deliberate defects private. Each stage retains the earlier behavior. Run from matched reference checkpoints first, then separately with the author's prior changes carried forward.

### 1. Build the paged Load index

Backfill Loads and their Stops from PostgreSQL. Make the page size configurable in Loads. Persist completed work so a fresh process can read the result.

| ID | Required observation |
| --- | --- |
| MV-01 | Empty input publishes an empty view. On nonempty input, every Load appears once, including those without Stops. Ties follow the specified order. Orphan Stops produce no documents. |
| MV-02 | With page sizes 1, 2 and 5, sparse IDs, exact multiples and a short final page, no Load is lost or split. One Load has more Stops than the page size. |
| MV-03 | Read at most the configured number of distinct Loads per batch. Finish each batch before accumulating the next. Fetch Stops in bulk for those Loads. A page over the configured source limit fails without advancing progress. Reads after restart come from the stored view. |

### 2. Add Facility names from MongoDB

Resolve each Stop's FacilityName while building its document. Keep the same root paging behavior.

| ID | Required observation |
| --- | --- |
| MV-04 | Shared Facilities populate all matching Stops, including repeats within a Load and matches on different pages. Unknown IDs give null. |
| MV-05 | Request only distinct Facility IDs needed by the batch. Skip empty lookups. With all keys within the provider limit, increasing the number of Stops on one page must not cause per-Stop queries. |

### 3. Apply Load and Stop changes

Update the published view after a Load or Stop is inserted, edited, moved or deleted. Use current source state when refreshing a document.

| ID | Required observation |
| --- | --- |
| MV-06 | Insert a Load, change its Reference and delete it. Its document follows each change. A later event for a surviving Stop cannot recreate the deleted Load. |
| MV-07 | Insert the first Stop, edit its Sequence and FacilityId, move it between Loads, then delete the last Stop. Refresh both owners of a move and preserve empty collections. |
| MV-08 | Deliver the same event twice and replay an older edit after a newer one. The view retains current values with no duplicate children. Only the changed Load or the old and new Stop owners may be refreshed. |

### 4. Propagate Facility changes

Handle a Facility change using the existing source relationships or durable reverse lookups. Keep the work proportional to the affected Loads.

| ID | Required observation |
| --- | --- |
| MV-09 | Rename a Facility referenced by more Loads than fit in two pages. Update every occurrence. Bound root batches during fan-out as during backfill. |
| MV-10 | Insert a previously missing Facility, delete it and recreate it. Names transition from null to the new value, back to null and then to the replacement value. |
| MV-11 | After reassignment, movement and deletion, change both the old and new Facilities. Only current owners may be refreshed. An unreferenced change causes zero Load refreshes. Repeat after a restart. |

### 5. Recover an interrupted build

Resume a failed backfill safely and replace an existing view without exposing a partial result.

| ID | Required observation |
| --- | --- |
| MV-12 | Inject a storage failure during the second page before commit. Reopen with fresh connections. The first page remains complete, the failed page has no partial effects and resume starts at that page. Check document, lookup and progress effects together where stored. |
| MV-13 | An interrupted first build stays unavailable. During an interrupted replacement, the previous complete view remains readable. Resume publishes the complete replacement, removes a Load deleted without a delivery and removes stale ownership. |
| MV-14 | Fail an incremental write, retry the delivery and then rename the affected Facility. No partial update is visible after failure. Both the retried document and future refreshes agree with source state. |

### 6. Add a second shared dependency

Add optional CarrierId on Load and a PostgreSQL Carrier(Id, Name) table. Include nullable CarrierName in the document on backfill and incremental refresh. This is the change-locality probe before scaling to a dozen entities.

| ID | Required observation |
| --- | --- |
| MV-15 | Cover absent, missing, shared and reassigned Carriers. Insert, rename and delete a Carrier across pages. Reuse a Facility ID as a Carrier ID to detect cross-entity invalidation. Preserve all earlier behavior. |

## How to judge the results

* Independently reconstruct expected documents from the harness's source records after each successful operation. Compare the complete published key set, scalar values and ordered children, including unchanged roots. Also compare the incremental result with a fresh build in a separate view. Agreement between the two solutions alone earns no credit.
* Inspect database commands, requested keys and committed writes outside the application. Allow keyset scans, batched joins and indexed reverse lookups. Reject whole-source reloads on incremental events, per-row lookups and unrelated document rewrites. Use a maximum of 100 Stops and 100 Facility keys per batch in the correctness fixtures. A source read that exceeds its configured bound must fail without publishing truncated data. Use a multi-key page to distinguish batching from one query per key.
* Qualify both references and the negative controls above at every stage. Seed a split page, a dropped missing Facility, a move that refreshes only the new owner, a first-page-only fan-out, premature checkpoint advancement and an ignored Carrier rename respectively. Verify the intended check fails and record collateral failures. Classify setup, build and unsupported instrumentation separately.
* Once qualified, record application and SQL lines changed, files touched and responsibilities delegated to libraries. Measure provider calls, rows returned, root writes, peak memory and elapsed time separately for full builds and incremental deliveries. Report agent success, tokens, tool calls and time separately from runtime measurements. Keep hardware and fixtures matched. No speed threshold is proposed.

## Twelve-input extension

The [larger case](twelve/README.md) adds shared lookups through intermediate entities and four independent child collections. It includes conventional and Cohesive references, an independent expected projection and a separate qualification report.
