# Materialized view evaluation feed

Use the eight Cohesive packages here at `0.1.0-eval.mv.ead1ace6` with Npgsql 10.0.3 and MongoDB.Driver 3.14.1. This feed is scoped to the [materialized view tasks](../README.md). Verify with `shasum -a 256 -c SHA256SUMS` from this directory. The [manifest](SHA256SUMS) pins the exact archives.

## Provenance

[SDK commit ead1ace6](https://github.com/cohesivesystems/cohesive/commit/ead1ace6a134c262888372e2bec1ea9aba28b4ca) from [SDK PR #692](https://github.com/cohesivesystems/cohesive/pull/692) adds typed PostgreSQL readers, optional branches and ordered page results. From a clean archive of that commit, apply the [sequence packaging patch](../../setup/01-indexed/packaging.patch). Remove the section headed `## Maintaining a nested document index` up to the next heading in `src/Cohesive.Relations/README.md` to exclude links to the worked solution. Neither edit changes library code.

With .NET SDK 10.0.402, run from the SDK archive root.

```sh
for project in Cohesive Cohesive.Relations Cohesive.Transitions Cohesive.Processes \
  Cohesive.Processes.Distribution Cohesive.Storage adapters/Cohesive.Adapters.Sql \
  adapters/Cohesive.Adapters.Postgres; do
  dotnet pack "src/$project/${project##*/}.csproj" -c Release -o ./feed \
    -p:Version=0.1.0-eval.mv.ead1ace6 \
    -p:RepositoryCommit=ead1ace6a134c262888372e2bec1ea9aba28b4ca \
    -p:ContinuousIntegrationBuild=true -p:NuGetAudit=false \
    -p:UseSharedCompilation=false -m:1 -nr:false || exit 1
done
```

Package metadata can vary on rebuild. Keep the published archives for reproduction.

## Development checks

* The [typed SDK example](https://github.com/cohesivesystems/cohesive/blob/ead1ace6a134c262888372e2bec1ea9aba28b4ca/eng/examples/load-search/LoadSearch.cs) passed on PostgreSQL 16 and MongoDB 8.0. The [independent qualification](../qualified.json) exercises these packages on PostgreSQL 17 and MongoDB 8.0.
* The [previous package and compatibility evidence](https://github.com/cohesivesystems/cohesive-evals/blob/5c7d3e0f00b83296d51a450a17f7b53b1ce11f5a/relations/sequence/materialized-view/sdk/README.md) covers the original materialized pin. The in-memory ordered workload retains its [separate pin](../../setup/01-indexed/README.md).
