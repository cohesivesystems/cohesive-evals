### Reuse declarations and select effective versions

A fragment declares bindings on the receiving relation at build time. Each
view supplies its own filtered collection and context. The fragment can
return a binding, a tuple of bindings or a projection fragment.

```csharp
static RootedBinding<Basket, Offer> Offers(
    RootedChildren<Basket, Line> lines, RootedBinding<Basket, Basket> baskets) =>
    lines.Optional<Offer>()
        .On(baskets, b => b.Region, o => o.Region)
        .On(lines, l => l.Sku, o => o.Sku);

var lines = baskets.Children<Line>(l => l.BasketId).Where(l => !l.Hidden);
var offer = lines.Include(baskets.Root, Offers);
var price = lines.Optional<Price>()
    .On(l => l.Sku, p => p.Sku)
    .AsOf(l => l.OrderedAt, p => p.EffectiveFrom);
// Use price.Row.Amount ?? offer.Row.Amount inside lines.Select(...).
```

Use one or two direct text keys from a direct child and a nullable or
required Int64 instant in the same units as the required Int64 start.
Each partition must have a unique start for every version. The greatest
start at or before the instant wins. A null key, null instant or missing
predecessor preserves the child with an absent match. Preview with the
current timeline, then inspect each lookup's AsOf and EffectiveFrom.
AffectedRoots checks each change image from its start up to the next
strictly later current start, excluding that endpoint.

Register the child and history with PostgreSQL Input<T>(name). Index
history uniquely on the partition columns followed by start, and the
child on partition, instant and owner. The reader batches distinct
partition/instant pairs and limits selected winners. Historical rows
examined inside PostgreSQL do not consume the source budget. Each
distinct root/partition/instant request consumes dependency capacity.
Reverse paging queries current visible children and existing roots
directly. Deliver both images of a move and all child changes.
External readers and nested child histories are unsupported.

