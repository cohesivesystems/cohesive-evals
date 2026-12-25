
### Optional expiration on a history lookup

```csharp
var price = lines.Optional<Price>().On(l => l.Sku, p => p.Sku)
    .AsOf(l => l.OrderedAt, p => p.EffectiveFrom, p => p.ExpiresAt);
```

The optional third selector names an exclusive end (long or nullable long).
Choose the latest start at or before the lookup time first. A null end is
open. At or after a finite end the lookup is missing, even if an older
version was open. The next start always supersedes the previous version.

Preview and PostgreSQL apply the same rule. For a correction at a fixed
partition and start, supply both images so the SDK refreshes the union of
their windows up to the next start. Inserts, deletes and moves can change
which predecessor wins even in a gap, so they include gaps up to the next
start on each affected timeline.
