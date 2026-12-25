
### Incremental grouped counts over published rows

For a serial in-memory consumer of whole replacements, use
`Cohesive.Relations.Execution.IncrementalGroups<TOwner, TRow, TKey>`.
For example, a store sends its current list of stock lines. Two stores
can carry the same product. Removing one store must preserve products
still carried by another.

```csharp

var stock = new IncrementalGroups<int, Stock, string?>(s => s.Department);
var products = stock.CountDistinct(s => s.Sku);
var damaged = stock.CountWhere(s => s.Damaged);
stock.Replace(10, [new Stock("Food", "A", true)]);
stock.Replace(11, [new Stock("Food", "A", false)]);
stock.Replace(10, null);
var totals = stock.Snapshot((department, g) =>
    (department, lines: g.Count, skus: g[products], damaged: g[damaged]));
// ("Food", 1, 1, 0)

public sealed record Stock(string? Department, string? Sku, bool Damaged);
```

Declare measures once before the first replacement. Each handle belongs
to its instance. Replace captures the selected values and retracts the
previous contribution for that owner. Empty or null removes an owner.
Distinct counts skip null and include empty strings. The group key may
itself be null. Snapshot projects each live group in ascending key order
(ordinal strings, null last) or accepts a custom order comparer.

Use immutable keys and pure selectors. Calls must be serial. State lives
in the consumer and can be rebuilt from current publications. It retains
selected values per row and a frequency per distinct membership. There
is no automatic subscription, durable checkpoint or SQL translation.
