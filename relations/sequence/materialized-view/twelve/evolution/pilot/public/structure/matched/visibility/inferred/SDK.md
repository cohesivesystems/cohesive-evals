## Verify a compiled relation offline

### Share samples across plans

For a small offline example, add the rows you care about and call
`.EmptyRemaining()` to supply empty tables for every other input in each plan.
Pass just roots and samples. No connection or manual limits are needed.

```csharp
var samples = new RootedSamples().Add(stores).Add(lines).EmptyRemaining();
var full = await receipts.PreviewAsync(baskets, samples);
var shortList = await directory.PreviewAsync(baskets, samples);
```

Finish registration before previewing. Each plan selects its own tables.
Empty tables still record missing lookups, so you can test later inserts.
Omit `.EmptyRemaining()` to catch forgotten inputs and use `.Add<Price>()`
for a single empty table. Duplicate registrations fail. Unused tables
produce no lookups. `RootedSamples.Strict()` rejects unused tables.

Preview sizes the root budget to the page and estimates row and dependency
budgets from the sample size, capped at 100,000 each. For large fan-outs or
boundary tests pass explicit `RootedPageLimits` as the third argument.
`SourceRows` limits both matching rows per table and rows per derived path.
Two baskets referencing one store can produce two Store path rows.

### Follow a relationship through a page

* **Two keys.** Chain two `.On(binding, parentKey, targetKey)` calls on
  `Optional<T>()` to request exact ordered pairs. Use the resolved optional
  bindings when both rows must exist. A foreign key on the root can still
  have a value when its target is missing. End with `.For(lines, l => l.Id)`
  to associate each result with the child that requested it. For a nullable
  string, `price.Row.Label ?? product.Row.Label` keeps an empty label.
* **Multiple paths.** Register a physical type once with `Input<T>`. Follow
  each path from its own parent with `Optional<T>(...)`. For paths sharing a
  lookup key, acquisition combines distinct requested keys. The source row
  limit applies to the matching rows across that union. Two children sharing
  one target still produce two children. `Select` uses child identity for
  default ordering and as a tie-breaker after `OrderBy`.
* **Changes.** A missing optional target still has a lookup when its key was
  requested. A later insert can therefore reach the root. A downstream pair
  that requires the missing row is requested only once both parents resolve.
  Inspect `page.Lookups` by root and source. Use `page.AffectedRoots(old, next)`
  to check both sides of a move. A remaining path can still reach a root
  after another path is removed. Preview shows logical requests. Count
  physical queries separately with an instrumented provider.

Use `PreviewAsync` on the same relation you pass to `Open`. It runs derived
acquisition (including filters and composite joins), child correlation and
projection against immutable sample rows. Each `Add<T>` registers a whole
table. Call it once per physical row type. Pass all rows together with
`.Add(first, second)` or `.Add(rows.ToArray())`. Repeating `Add` for the same
type throws, even after an empty registration. Use `.Add<Product>()` only
when that table is empty. No connection is needed.

```csharp
using Cohesive.Relations.Authoring;

var baskets = RelationQuery.Expression().Rooted<Basket>(b => b.Id);
var lines = baskets.Children<Line>(l => l.BasketId);
var price = baskets.Optional<Price>()
    .On(baskets.Root, b => b.Region, p => p.Region)
    .On(lines, l => l.Sku, p => p.Sku)
    .For(lines, l => l.Id);
var plan = baskets.Project(b => new Receipt(b.Id,
    lines.Select(l => new Entry(l.Id, price.Row.Amount))))
    .BuildRelation(new("Receipts"));

var west = new Price("west", "p", "5");
var east = west with { Region = "east" };
var samples = new RootedSamples()
    .Add(new Line("1", "a", "p"), new Line("2", "b", "p"))
    .Add(west);
var page = await plan.PreviewAsync(
    new[] { new Basket("a", "west"), new Basket("b", "east") },
    samples, new RootedPageLimits(2, 100, 1000));

var missing = page.Rows.Single(r => r.Id == "b").Items.Single().Amount; // null
var requests = page.Lookups.Where(l => l.Source == typeof(Price)); // both pairs
var insert = page.AffectedRoots(null, east); // ["b"]
var move = page.AffectedRoots(west, east);   // ["a", "b"]

record Basket(string Id, string Region);
record Line(string Id, string BasketId, string Sku);
record Price(string Region, string Sku, string Amount);
record Entry(string Id, string? Amount);
record Receipt(string Id, IReadOnlyList<Entry> Items);
```

Each lookup contains a root ID, source type and ordered key fields. The second
field is null for a single key. Change matching covers only registered inputs
on this page, including missing targets. Verify physical provider bindings,
SQL limits, database indexes and transaction behavior separately.

### Filter children and check changes

Use `Children(...).Where(...)` with a direct Boolean property or its negation.
Declare one filter per child source. Excluded children do not count toward
the source row limit or drive downstream lookups. The parent remains visible.

Call `PreviewAsync` directly on the compiled plan. Skip view construction and
database setup. Each lookup exposes `Root`, `Source`, `Key.First` and `Key.Second`.
`AffectedRoots(before, after)` returns a sorted `string[]` for this page.
Use `.Length` or `.Any()` to check for matches.

This standalone example sets a one-row source limit. Only the visible line
requests a product, even though both lines reference the same SKU.

```csharp
using Cohesive.Relations.Authoring;

var carts = RelationQuery.Expression().Rooted<Cart>(c => c.Id);
var lines = carts.Children<Line>(l => l.CartId).Where(l => !l.Hidden);
var product = lines.Optional<Product>(l => l.Sku);
var plan = carts.Project(c => new Receipt(c.Id,
    lines.Select(l => new CartItem(l.Id, product.Row.Name)))).BuildRelation(new("CartPreview"));

var visible = new Line("1", "a", "p", false);
var hidden = visible with { CartId = "b", Hidden = true };
var samples = new RootedSamples()
    .Add(visible, hidden with { Id = "2" })
    .Add(new Product("p", "Pen"));
var page = await plan.PreviewAsync(new[] { new Cart("a"), new Cart("b") }, samples, new(2, 1, 32));

if (page.Rows.Single(r => r.Id == "a").Items.Single().Name != "Pen" ||
    page.Rows.Single(r => r.Id == "b").Items.Any() ||
    page.Lookups.Any(l => l.Root == "b" && l.Source == typeof(Product)) ||
    !page.AffectedRoots(visible, hidden).SequenceEqual(["a"]) ||
    !page.AffectedRoots(hidden, visible).SequenceEqual(["a"]) ||
    page.AffectedRoots(hidden, hidden with { CartId = "a" }).Length != 0)
    throw new Exception("Unexpected filtered page or change routing.");

record Cart(string Id);
record Line(string Id, string CartId, string Sku, bool Hidden);
record Product(string Id, string Name);
record CartItem(string Id, string? Name);
record Receipt(string Id, IReadOnlyList<CartItem> Items);
```

Test provider bindings separately. If opening a PostgreSQL view with an
operator data source, set both `Pooling=false` and `Enlist=false`.

## Project a record or initialize a DTO

For a simple collection, capture the child binding and put its projection
directly in a result constructor or initializer.

```csharp
var jobs = RelationQuery.Expression().Rooted<Job>(j => j.Id);
var parts = jobs.Children<Part>(p => p.JobId);
var notes = parts.Children<Note>(n => n.PartId);
var plan = jobs.Project(j => new Summary(j.Id,
    parts.Select(p => new Item(p.Id)),
    notes.Select(n => new Item(n.Id)))).BuildRelation(new("Notes"));
```

`Select` is an expression marker. Use a local binding and pass the lambda directly.
It groups and sorts by the source identity even when the result renames or omits
it. Both `Select` and `ProjectMany` use the source shape's declared string identity,
falling back to a unique `Id` or `id` only when there is no declared identity.
If inference fails or the collection needs a different grouping key, use
`parts.Select(p => p.Code, p => new Item(p.Code))`. An explicit collection key
does not change the provider's source identity or lookup requirements.

Declare a collection once in a helper, then call it on each view's own branch.
For example, a shipping summary and an invoice can share line ordering and the
fallback when a product is missing.

```csharp
static RootedCollection<Entry> Entries(RootedBranch<Order> orders)
{
    var lines = orders.Children<Line>(l => l.Owner);
    var product = lines.Optional<Product>(l => l.Product);
    return lines.ProjectMany(l => new Entry(l.Id, l.Rank, product.Row.Name ?? l.Product))
        .OrderBy(i => i.Rank);
}

var orders = RelationQuery.Expression().Rooted<Order>(o => o.Id);
var rows = Entries(orders);
var report = orders.Project(o => new Report { OrderId = o.Id, Rows = rows.Items })
    .BuildRelation(new("Report"));

var other = RelationQuery.Expression().Rooted<Order>(o => o.Id);
var items = Entries(other);
var summary = other.Project(o => new Summary(o.Id, items.Items)).BuildRelation(new("Summary"));
```

Use a direct string property as the grouping key. Assign it directly to reuse
the identity slot. Capture local bindings and collection fragments before calling
`Project`. The expression markers `.Row` and `.Items` are valid only inside
projection expressions. A missing optional row yields null in a field read.
`??` preserves empty strings. A collection belongs to its branch and can appear
only on the root result. Each fragment maps one level of child objects, including
children reached through multiple traversals. The compiler validates constructor
and initializer assignments and lowers the fields to the same portable assembly
as `Field` and `Collection`. No projection delegate runs on each document.

### Bind physical sources once

Use one `Input<T>` per physical type. The same registrations work for direct
traversals and for inputs consumed by filters or composite joins. For example,
if a stop belongs to an order and refers to a site stored in MongoDB, write

```csharp
var view = PostgresRootedView.ForIndexedSources<Order>(sql, "orders", roots: 50)
    .Input<Stop>("stops")
    .Input<Site>("sites", db.Lookup)
    .Open("routes", relation, d => d.Id, operators);
```

Import `Cohesive.Adapters.MongoDB` for `db.Lookup`. At Open the root identity
selects the paging column. A forward traversal uses the target identity and an
inverse traversal uses the child owner reference. SQL pairs use both columns
from the relation. External providers receive the collection name and the
inferred string selector once, then receive bounded requests. Filtered inputs
and composite key lookups require SQL. A direct table remains eligible for
batching and indexed reverse queries, including in a mixed plan.

Keep `d => d.Id` for the output document key. Manual `Compose` needs the
explicit root selector because it binds before Open.

Use `Input<T>("name")` for SQL and `Input<T>("name", provider)` for external reads.
`Table` and `Bind` register in the same per-type registry. Adding a filter or
composite join to a relation does not require replacing existing registrations.
At Open, a single-key table selector must agree with the relation. For a pair,
the relation supplies both lookup columns and supersedes the single selector.

A derived `Bind` callback uses the unique traversal ID for persisted dependencies.
Use a named `Input` when the physical source has no unique traversal, such as
an intermediate source in a manual graph. Named providers and inferred callbacks
have separate dependency identities. Rebuild when switching between them.
External readers still require one key and cannot apply SQL exclusions.

### Delivering one change stream to several views

Use the `Cohesive.Relations.Execution.IMaterializedView<TDocument>` interface when the
stream includes types the view does not consume. For example, a product change can
update order search while a shipping-only view ignores it without opening a transaction.

```csharp
IMaterializedView<OrderDocument> search = PostgresRootedView
    .ForIndexedSources<Order>(sql, "orders", roots: 50)
    .Input<Product>("products")
    .Open("orders", relation, d => d.Id, operators);
await search.InitializeAsync(ct);
await search.BackfillAsync(ct);
await search.ApplyAsync(previousProduct, currentProduct, ct);
var order = await search.GetAsync(orderId, ct);
```

Dispatch uses the generic physical type. Pass typed images, including the old image
of a move. Cancellation still applies to unrelated changes. The concrete
`PostgresRootedView` writer keeps strict routing and exposes batching and operator APIs.
Use one session at a time per connection. The caller owns connections and data sources.

`ForIndexedSources` opts into grouped dependency storage and indexed reverse lookups.
Use it only with a compatible grouped schema, indexed source keys and reliable change
delivery. Migrate existing flat stores offline and rebuild before switching writers.
Defaults are 100 rows per source, four concurrent reads and a dependency budget
of 32 times the larger of the root and source limits. Override these with
`sourceRows`, `concurrentReads` and `dependencies`. Use `For` for other layouts or
custom execution limits. The separate `Cohesive.Adapters.MongoDB` package provides
bounded string ID lookups for external sources.
