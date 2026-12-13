# Materialized Load Search · obligations for review

[COH-166](https://linear.app/cohesive-ari/issue/COH-166) asks how much code an application must own to keep a search document current across two stores. Start with three entities. The first extension tests the cost of adding another dependency after recovery already works.

**Example.** A dispatcher renames a Facility used by five Loads. With a page size of two, all five documents must change, including the last one. An unrelated Load must stay untouched. If one Load visits that Facility twice, both Stops must change in the same document.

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

Add optional CarrierId on Load and a PostgreSQL Carrier(Id, Name) table. Include nullable CarrierName in the document on backfill and incremental refresh. This is the proposed change-locality probe before scaling to a dozen entities.

| ID | Required observation |
| --- | --- |
| MV-15 | Cover absent, missing, shared and reassigned Carriers. Insert, rename and delete a Carrier across pages. Reuse a Facility ID as a Carrier ID to detect cross-entity invalidation. Preserve all earlier behavior. |

## How to judge the results

* Independently reconstruct expected documents from the harness's source records after each successful operation. Compare the complete published key set, scalar values and ordered children, including unchanged roots. Also compare the incremental result with a fresh build in a separate view. Agreement between the two solutions alone earns no credit.
* Inspect database commands, requested keys and committed writes outside the application. Allow keyset scans, batched joins and indexed reverse lookups. Reject whole-source reloads on incremental events, per-row lookups and unrelated document rewrites. Use a maximum of 100 Stops and 100 Facility keys per batch in the correctness fixtures. A source read that exceeds its configured bound must fail without publishing truncated data. Use a multi-key page to distinguish batching from one query per key.
* Qualify both references and matched defects at every stage. Seed a split page, a dropped missing Facility, a move that refreshes only the new owner, a first-page-only fan-out, premature checkpoint advancement and an ignored Carrier rename respectively. Verify the intended check fails and record collateral failures. Classify setup, build and unsupported instrumentation separately.
* Once qualified, record application and SQL lines changed, files touched and responsibilities delegated to libraries. Measure provider calls, rows returned, root writes, peak memory and elapsed time separately for full builds and incremental deliveries. Report agent success, tokens, tool calls and time separately from runtime measurements. Keep hardware and fixtures matched. No speed threshold is proposed.
