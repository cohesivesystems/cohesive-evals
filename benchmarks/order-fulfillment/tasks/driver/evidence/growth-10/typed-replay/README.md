# Fully typed eligibility replay

The [frozen submission](../ranked/cohesive-mcp/submission.patch#L129) reads candidate lines and groups them in .NET. The [replay](implementation.patch#L55) sums lines by order and SKU, joins the stock row once per SKU and groups again by order. Both totals and the all-SKU check execute in PostgreSQL. The final ordinal tie-break and 50-order cutoff remain in .NET for identical UTF-16 ordering.

```csharp
var demand = assigned.Join(query.Source<PickingLine>(), (order, line) => order.OrderId == line.OrderId)
    .Select((order, line) => new { order.OrderId, order.Priority, order.Location, order.Remaining, line.Sku, line.Quantity })
    .GroupBy(l => new { l.OrderId, l.Priority, l.Location, l.Remaining, l.Sku })
    .Select(g => new
    {
        g.Key.OrderId, g.Key.Priority, g.Key.Location, g.Key.Remaining, g.Key.Sku,
        Required = g.Sum(l => (long)l.Quantity)
    });

return demand.LeftJoin(query.Source<PickingStock>(), (d, s) => d.Location == s.Location && d.Sku == s.Sku)
    .Select((d, s) => new { d.OrderId, d.Priority, d.Remaining, d.Required, Available = s == null ? 0 : s.Units })
    .GroupBy(d => new { d.OrderId, d.Priority, d.Remaining })
    .Where(g => g.Sum(d => d.Required) == g.Key.Remaining && g.All(d => d.Required <= d.Available))
    .Select(g => new PickListEntry(g.Key.OrderId, g.Key.Priority));
```

This uses [Cohesive #656](https://github.com/cohesivesystems/cohesive/pull/656). Unlike the [earlier decimal replay](../../growth-08/typed-replay/README.md), integer widening needs neither manual range evidence nor a second join to the original lines. This is a post-session implementation. The original 37,730 growth tokens and all author evidence stay with the submitted implementation.

## Observed execution

| Initial location A request | [Frozen plan](frozen-plan.json) | [Replay plan](typed-plan.json) |
|---|---:|---:|
| Candidate lines | 208 | 208 |
| PostgreSQL aggregate nodes | 0 | 2 |
| Rows returned to .NET | 208 lines | 104 eligible orders |
| Orders returned over HTTP | 50 | 50 |

The plans contain the actual parameterized commands from separate restored runs of the ranked workload. PostgreSQL logged them with `auto_explain` (JSON, analyze on, timing off, minimum duration zero). We retained the first pick-list statement for A from each run. The outer SQL limit is a reader guard. Neither query stops at 50. Row counts describe this fixture only and do not establish a latency improvement.

## Qualification and reconstruction

[Ranked](ranked.json) passed 15 checks over 120 orders. [Exclusions](exclusions.json) passed seven checks. [Retained cancellation](cancellation.json) passed 310 checks and [offline verification](offline.json) made 3,452 comparisons. All four result files match the original byte for byte. Separate reruns of the frozen ranked and exclusion checks and the [original token report](../report.json) also matched.

The [submitted commands](submitted-tests.json) passed on a cold restore. The replay adapts the [offline fixture](implementation.patch#L106) to call the production relation in memory. Each sample ticket supplies its own stock snapshot because the examples assign different quantities to the same SKU. The ticket inputs, expected page, assurance checks, HTTP integration script and independent oracles are unchanged.

1. From #171’s qualified MCP workspace, verify the source against [dispatch.json](../ranked/cohesive-mcp/dispatch.json) and apply the frozen submission patch.
2. Download [eval-sdk-c59c6ab5](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-c59c6ab5). Use [sdk_release.upgrade](../../../sdk_release.py) with previous revision `1271e64a` and the [manifest hashes](manifest.json). This replaces installed packages and regenerates the application lock.
3. Apply [implementation.patch](implementation.patch) to that upgraded copy. It includes the test project pins and test lock. Run [ranked qualification](../../../../ranked/qualify.py) with `--migration-arg=--migrate` and again with `--exclusions` on a separate restore. Retain the same cancellation repair, offline verification and submitted commands as the original.
