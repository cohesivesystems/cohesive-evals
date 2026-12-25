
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
var stores = stock.CountOwners();
var widelyAvailable = stock.CountDistinctByOwnerThreshold(s => s.Sku, minimumOwners: 2);
stock.Replace(10, [new Stock("Food", "A", true), new Stock("Food", "A", false)]);
stock.Replace(11, [new Stock("Food", "A", false)]);
var coverage = stock.Snapshot((department, g) =>
    (department, stores: g[stores], sharedSkus: g[widelyAvailable]));
// ("Food", 2, 1)
stock.Replace(10, null);
var totals = stock.Snapshot((department, g) =>
    (department, lines: g.Count, skus: g[products], damaged: g[damaged]));
// ("Food", 1, 1, 0)

public sealed record Stock(string? Department, string? Sku, bool Damaged);
```

CountOwners counts the owners contributing rows to each group.
CountDistinctByOwnerThreshold counts non-null values supplied by at
least the specified number of owners in that group. The minimum must
be positive. A minimum of one matches CountDistinct. Duplicate lines
from one store contribute once per SKU and department. After removing
store 10 above, Food has one store and zero shared SKUs.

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

### Grouping with owner context and composite keys

To exclude rows from group membership and every measure, pass a pure
`where:` predicate to the constructor. For example, count only undamaged
stock by department with
`new IncrementalGroups<int, Stock, string?>(s => s.Department, where: s => !s.Damaged)`.
Only matching rows reach the key and measure selectors. An all-excluded
replacement removes the owner's previous contribution. A predicate failure
preserves it. Use `CountWhere` when only one measure needs a condition.

When a group combines owner metadata with a row field, declare
`IncrementalGroups<TOwner, TRow, TKey>.WithContext<TContext>`.
Supply the context once per replacement. Changing the context for the
same owner moves its contribution, even when the row list is unchanged.
The grouping selector receives the context and one row. Measures still
select directly from rows. No temporary enriched row list is needed.

```csharp
var regional = new IncrementalGroups<int, Stock, (string? Region, string? Department)>
    .WithContext<string?>((region, item) => (region, item.Department),
        where: item => !item.Damaged);
var stores = regional.CountOwners();
var order = GroupOrder<(string? Region, string? Department)>
    .By(key => key.Region).ThenBy(key => key.Department);

regional.Replace(10, "West", [new Stock("Food", "A", false)]);
regional.Replace(10, "East", [new Stock("Food", "A", false)]);
var totals = regional.Snapshot((key, g) => (key.Region, key.Department, g[stores]), order);
// ("East", "Food", 1)
regional.Replace(10, null, null);
```

A null context is valid when the selector accepts it. Null or empty rows
remove the owner without invoking the selector. Only captured keys and
measure values are kept. Use stable keys, especially when the context is
mutable. GroupOrder applies ordinal string comparison and ascending order
with nulls last to each component by default. Pass `direction:` and
`nulls:` per component using `QuerySortDirection` and `QueryNullPlacement`
from `Cohesive.Relations.IR`. List all tie breakers for deterministic order.
The comparer changes only snapshot ordering, never group identity.
