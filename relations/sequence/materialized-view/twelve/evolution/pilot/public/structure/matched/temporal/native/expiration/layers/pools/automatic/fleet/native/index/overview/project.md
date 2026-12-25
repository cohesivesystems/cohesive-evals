# Project overview

This .NET project maintains search documents from PostgreSQL and MongoDB
using Cohesive.Relations.

## Files

- [Search.cs](Search.cs) contains application code and view definitions.
- [Contract.cs](Contract.cs) defines the records and service interfaces.
- [SchemaChanges.cs](SchemaChanges.cs) describes the relational schema.
- [Search.csproj](Search.csproj) lists the build settings and dependencies.
- [SDK.md](SDK.md) contains usage examples and offline verification guidance.

## Cohesive.Relations SDK capability index

- Join related rows with `Optional`, `Children` and `On`.
- Select effective versions and expiration boundaries with `AsOf`.
- Filter and order nested collections with `Where`, `Select` and `OrderBy`.
- Map records and DTOs with `Project` and `BuildRelation`.
- Maintain grouped counts over replacements with `IncrementalGroups`, `CountDistinct` and `CountWhere`.
- Preview sample data and trace changes with `RootedSamples`, `PreviewAsync` and `AffectedRoots`.
- Bind PostgreSQL sources and custom readers with `PostgresRootedView` and `Input`.
- Maintain a published view with `BackfillAsync`, `ApplyAsync` and `GetAsync`.
