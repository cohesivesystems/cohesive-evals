# Materialized view evaluation feed

Use the eight Cohesive packages here at `0.1.0-eval.mv.2eaaa38a` with Npgsql 10.0.3 and MongoDB.Driver 3.14.1. This feed is scoped to the [materialized view tasks](../README.md). Verify with `shasum -a 256 -c SHA256SUMS` from this directory. The [manifest](SHA256SUMS) pins the exact archives.

## Provenance

[SDK commit 2eaaa38a](https://github.com/cohesivesystems/cohesive/commit/2eaaa38a6f1afc02c2533bab6963a52acefb4f0e) includes the paged PostgreSQL adapter and settlement changes. From a clean archive of that commit, apply the [sequence packaging patch](../../setup/01-indexed/packaging.patch). Remove the section headed `## Maintaining a nested document index` up to the next heading in `src/Cohesive.Relations/README.md` to exclude links to the worked solution. Neither edit changes library code.

With .NET SDK 10.0.402, run from the SDK archive root.

```sh
for project in Cohesive Cohesive.Relations Cohesive.Transitions Cohesive.Processes \
  Cohesive.Processes.Distribution Cohesive.Storage adapters/Cohesive.Adapters.Sql \
  adapters/Cohesive.Adapters.Postgres; do
  dotnet pack "src/$project/${project##*/}.csproj" -c Release -o ./feed \
    -p:Version=0.1.0-eval.mv.2eaaa38a \
    -p:RepositoryCommit=2eaaa38a6f1afc02c2533bab6963a52acefb4f0e \
    -p:ContinuousIntegrationBuild=true -p:NuGetAudit=false \
    -p:UseSharedCompilation=false -m:1 -nr:false || exit 1
done
```

Package metadata can vary on rebuild. Keep the published archives for reproduction.

## Development checks

* Compiled the [SDK example](https://github.com/cohesivesystems/cohesive/tree/2eaaa38a6f1afc02c2533bab6963a52acefb4f0e/eng/examples/load-search) in Release with its project reference replaced by an exact package reference to Cohesive.Adapters.Postgres from this feed. Ran against disposable PostgreSQL 16 and MongoDB 8.0. The example passed rollback, resume, shared rename, missing insert, unrelated change, move, deletes and rebuild parity. This checks package integration only. See the [independent qualification](../README.md#reference-qualification) for the separate evaluation.
* An initial attempt to repin the ordered sequence to the same SDK source passed step 2. The step 3 reference and steps 4–6 baselines failed to compile with CS1061 because `MapInInputOrderAsync` belongs to [open SDK PR #651](https://github.com/cohesivesystems/cohesive/pull/651). We kept the [ordered sequence pin](../../setup/01-indexed/README.md) unchanged. All 34 cases then reproduced the five committed qualification reports byte for byte.
