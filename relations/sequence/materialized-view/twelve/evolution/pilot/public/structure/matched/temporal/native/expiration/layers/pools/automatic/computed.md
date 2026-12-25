### Computed document properties

A nested result can derive a property from mapped values directly.
For example, a receipt can expose `public int LineCount => Items.Count;`.
No annotation or second mapping is needed. A computed collection such
as a per-category summary works the same way. JSON serialization includes
the getter in the PostgreSQL document body.

For newly inferred result types, the convention treats a concrete,
handwritten getter without a setter as computed unless its name matches
a constructor parameter (ignoring case) or it has `[JsonInclude]`.
Auto-properties, init-only properties and properties with private setters
remain mapped. Use `[JsonInclude]` to retain a getter backed by custom
storage without a matching constructor parameter. Existing registered
shapes and ordinary input inference retain their contracts.
`[Cohesive.Model.ShapeIgnore]` still explicitly excludes a property from
all inferred shapes and reflected observations.

Map all dependencies. Getters run in application code and must be
deterministic. Changes to their logic do not advance the relation
fingerprint. Rebuild persisted documents when the computation changes.
