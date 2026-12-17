# Load Search with Lean and Rust

[Mapping source](Search.lean) · [Behavioral evidence](report.json) · [Reproduction commands](../../../benchmarks/order-fulfillment/tasks/ranked/lean-rust/SUBMISSION.md#reproduce-both-probes)

Each revision runs all the earlier checks against its own public DTOs.
The customer-only consumer is an independent, unchanged Lean mapping.

| Revision | Cumulative behavioral checks | Deliberate Lean defect caught |
| --- | ---: | --- |
| Optional equipment | 6/6 | Require equipment on every load |
| Nullable equipment type | 11/11 | Project the equipment number as the type |
| Ordered stops | 16/16 | Return the owner ID as the stop ID |

The visible test suite also passed at each revision. The [array converter](StopArrays.cs)
preserves the CLR fixture's shared empty array for record equality. It leaves
membership, sequence and order unchanged.

The [probe](probe.py) restores the original contract and visible tests
with each reference patch chain in a temporary directory. It replaces
the C# services with a [transport bridge](Bridge.cs) before building.
The [runner](Runner.cs) invokes the unchanged behavioral suites. The
bridge serializes a whole snapshot, launches the generic Rust mapping
command and returns the outcome through the fixture's public DTOs.
No lookup, ordering, eligibility or summary logic runs in the bridge.
A failed host, a missing case or a malformed result fails the probe.

The application resolves customer and equipment through separate indexes.
A null equipment ID preserves the load. A supplied, unresolved ID fails
the whole search. Children are grouped per load, with signed sequence
and ordinal ID ordering. Empty collections, outside owners and a child
ID shared across different loads are covered by the frozen checks.

This is a reference qualification of the finite snapshot semantics. It
does not assign a C# treatment, measure authoring cost, run a timed agent
or measure mapping performance. Cross-database filtering, HTTP pagination
and dispatch edits are later steps in the [sequence](../README.md).
