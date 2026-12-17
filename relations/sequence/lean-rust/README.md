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

The visible test suite also passed at each revision. The [array converter](StopArrays.cs)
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

These are maintainer checks. They do not assign a C# treatment, measure
authoring cost, run a timed agent or measure throughput. HTTP pagination
and dispatch edits are later steps in the [sequence](../README.md).
