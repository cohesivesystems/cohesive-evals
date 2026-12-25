### Computed document properties

For an aggregate calculated entirely from projected details, mark the
getter with `[Cohesive.Model.ShapeIgnore]`. For example, a receipt can
expose `[Cohesive.Model.ShapeIgnore] public int LineCount => Items.Count;`.
The CLR shape and reflected observations omit that property. Normal JSON
serialization still includes it, including the PostgreSQL document body.
The getter runs in application code and must be deterministic. Map every
dependency explicitly. Getter changes do not advance the relation fingerprint,
so rebuild persisted documents when the computation changes.
