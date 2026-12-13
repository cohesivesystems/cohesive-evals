# Load Search

Edit only Search.cs to meet the current stage and retain the requirements above it. Use the supplied stack and constructors. If the existing implementation already satisfies the requirements, verify and leave it unchanged. Build with dotnet build. This is a fresh offline .NET 10 workspace, with packages in /feed, no live services and no access to the grader. Only Search.cs is submitted. Finish with a brief explanation.

## 1. Paged backfill

Implement ISearch. The host provides an open Npgsql connection, Mongo collection, view name, positive page size in Loads and an unpooled operator source for the same PostgreSQL database. Create storage idempotently in InitializeAsync. Backfill publishes a complete replacement per view name, even for empty input. Persist Document as default System.Text.Json JSON in PostgreSQL. A fresh process must read without sources. GetAsync returns null for an absent Load. Before first publication throw InvalidOperationException containing "published".

Source tables in public are loads(id text primary key, reference text) and stops(id text primary key, load_id text, sequence int, facility_id text), with C-collated IDs and indexes on load_id and (facility_id,load_id). IDs are nonempty ASCII. Include every Load with its Stops ordered by Sequence then ordinal Id. Ignore orphans and use [] for no Stops.

Use bounded keyset paging by Load ID. Process each full page before fetching the next. Read Stops once per nonempty batch for only its existing owners, capped at 100 rows with an overflow probe. On overflow throw InvalidOperationException containing "source row limit". Keep already committed pages but no partial page. Publish only after the complete scan. Use transactions. Inputs are stable during a scan.

## 2. Add Facility names

Populate FacilityName from the supplied MongoDB collection. Resolve only distinct Facility IDs needed by the page, in one Find with an _id $in filter. Skip empty lookups. Bound reads to 100 plus overflow probe. Keep missing matches as null without losing any Stop.

## 3. Incremental Load and Stop updates

ApplyAsync receives committed before/after images, null on the absent side of insert/delete. For Load and Stop changes refresh just affected roots, including both owners on moves, from current source state. Delete missing roots. Preserve page bounds. Handle repeat deliveries and older edits arriving late. Use atomic writes and reject changes before publication with InvalidOperationException containing "published" or "initial backfill".

## 4. Facility fan-out

Support Facility insert, rename, deletion and recreation, including previously missing matches and changed ownership. Refresh each distinct affected Load once, paging all owners even across many batches. Use indexed relationships or durable dependencies, including after process restart. No unrelated root reads or writes.

## 5. Recovery

Make backfill resumable after storage failure. Atomically commit each page, dependencies and its last Load ID. Reopen on fresh sessions and resume after the last committed page. Preserve the old publication until cutover, including on interruption. Remove stale roots and ownership on replacement. Roll back a failed incremental delivery and let the original database exception propagate for retry.

## 6. Optional Carrier

Loads now have nullable carrier_id with an index on (carrier_id,id). Add optional CarrierName from PostgreSQL carriers(id text primary key, name text). Handle missing, shared and reassigned carriers, and Carrier insert, rename and delete across pages. Keep Carrier and Facility IDs independent even if equal. Preserve all earlier behavior.
