# Load Search with Lean and Rust

[Mapping source](Search.lean) · [Behavioral evidence](report.json) · [Reproduction commands](../../../benchmarks/order-fulfillment/tasks/ranked/lean-rust/SUBMISSION.md#reproduce-both-probes)

Each revision runs all the earlier checks against its own public DTOs.
The customer-only consumer is an independent, unchanged Lean mapping.

| Revision | Cumulative behavioral checks | Deliberate Lean defect caught |
| --- | ---: | --- |
| Optional equipment | 6/6 | Require equipment on every load |
| Nullable equipment type | 11/11 | Project the equipment number as the type |
| Ordered stops | 16/16 | Return the owner ID as the stop ID |
| Customer region across two SQLite files | 21/21 | Compare the region argument with the customer name |
| GET pages | 28/28 | Allow a page size of 101 |
| Persist dispatch edits | 33/33 | Set only the lane and omit the note assignment |
| Page-size error control | 28/28 | Use the size error for unrelated inputs |

The visible test suite also passed at each numbered step. The [array converter](StopArrays.cs)
preserves the CLR fixture's shared empty array for record equality. It leaves
membership, sequence and order unchanged.

The [probe](probe.py) restores the original contract and visible tests
with each reference patch chain in a temporary directory. It replaces
the C# services with a [transport bridge](Bridge.cs) before building.
The [runner](Runner.cs) invokes the unchanged behavioral suites. The
in-memory bridge serializes a snapshot, launches the generic Rust mapping
command and returns the outcome through the fixture's public DTOs.
No lookup, ordering, eligibility or summary logic runs in the bridge.
A failed host, a missing case or a malformed result fails the probe.

The application resolves customer and equipment through separate indexes.
A null equipment ID preserves the load. A supplied, unresolved ID fails
the whole search. Children are grouped per load, with signed sequence
and ordinal ID ordering. Empty collections, outside owners and a child
ID shared across different loads are covered by the frozen checks.

## Customer-region filtering

The [fourth task](../tasks/customer-region.md) uses the original
[database checks](../../oracle/load-search-mapping/src/LoadSearch.Oracle/DatabaseRegionChecks.cs).
The [database bridge](DatabaseLoadSearch.cs) replaces the reference SQL
reader. It binds the two file paths at startup and sends just the argument
to one Rust process for the lifetime of the fixture service. The same
service observes a committed region edit and then a deletion. No source
rows, SQL or filter decisions pass through C# on the live read path.

The logical change is on the customer lookup in [Search.lean](Search.lean).

```lean
{ name := "Customer", via := path% customerId, input := directory,
  whereEq? := some ("region", path% region) }
```

No argument or a null argument preserves every valid load. A supplied
string requires an exact match. The frozen checks distinguish West, west,
an empty string and an unknown region, and include two loads with the
same customer. Even the last search for a nonmatching region must report
the deleted customer and return zero rows.

The separate `databases` declaration permits independent observations.
The [placement report](report.json) shows one statement for loads, equipment
and stops on operations, followed by a second for customers on directory.
The host acquires these bounded inputs anew and applies the mapping locally.
A transaction spanning both files is outside this contract.

## GET pages

[Step 5](../tasks/http-search.md) attaches the following declaration to
the existing mapping with `regional.exportSqlite databases (some pages)`.
The mapping stays at revision 4. The page binding changes the artifact digest.

```lean
def pages : Rooted.HttpPage where
  path := "/loads"
  defaultSize := 20
  maxSize := 100
  invalidQuery := ⟨400, "invalid-query"⟩
  missingRelation := ⟨422, "missing-required-relation"⟩
```

For example, `GET /loads?region=West&offset=2&pageSize=2` returns the
remaining West load, N, after Z and B. The optional `region` parameter
comes from the customer lookup. The host validates offset, page size and
text before accessing either file. The same mapping checks required
relations even when a load falls outside the page or filter.

The [HTTP grader](../http_checks.py) talks directly to the generic Rust
listener. The stock step-five scaffold builds with the visible tests.
The probe never applies the C# endpoint patch or starts Kestrel. The
frozen .NET seeder creates two fresh files for each run. The grader inserts
25 loads and deletes a customer while the listener is running. It requires
the exact 422 failure even for a region with zero matches.

The [control](../tasks/page-size-error.md) changes just
`invalidPageSize? := some ⟨400, "invalid-page-size"⟩`. Both variants rerun
the 21 retained checks and seven HTTP checks. The overbroad control defect
fails HTTP-005 alone. Page order is fixed by the SDK. HTTP-002 checks
filtering before paging, and the Lean negative case changes the maximum
size to 101, which fails HTTP-004 alone.

## Dispatch note edits

Step six keeps the exact step-five read artifact and adds one
[Lean update](Search.lean) deployed against the operations file.
The input identity selects an existing load. The projection assigns
`dispatchLane` to `lane` and `dispatchNote` to `note`. The placement
maps `note` to the physical column `dispatch_note`.

The [CLR bridge](DatabaseLoadEditor.cs) sends the public edit as JSON
and waits for the generic Rust writer's matched-row result. Each edit
runs in a fresh process. The bridge owns no SQL or edit mapping.
The [unchanged scorer](../../oracle/load-search-mapping/src/LoadSearch.Oracle/DispatchNoteChecks.cs)
reads the database independently. It checks exact Unicode and whitespace,
SQL null, empty text, untouched rows and a missing ID without insertion.
The lane-only mutation fails WRITE-001 through WRITE-003 while preserving
the other two outcomes. The separate page-size control still starts at
step five.

These are maintainer checks. They do not assign a C# treatment, measure
authoring cost, run a timed agent or measure throughput. The separate
[materialized view](../materialized-view/README.md) has its own qualification.
