# Indexed Load Search setup

The sequence uses [SDK commit 90f30c6b](https://github.com/cohesivesystems/cohesive/commit/90f30c6b76508fb2ea66ec524404e3a97407c6e2)
from the first input onward. The frozen v0.1 runner and its package feed remain unchanged.
The [setup patch](cohesive.patch) updates the sequence baseline, dependency pins and locks.
The separate [step 1 solution](../../references/01-equipment-optional/cohesive.patch)
enters only after that task. The prior SDK upgrade at step 3 is no longer needed.

To rebuild, export a clean archive of the SDK commit and apply [packaging.patch](packaging.patch)
at its root. This removes the task-specific getting-started guide and its README links
from the package without changing library code. As in the [materialized feed](../../materialized-view/sdk/README.md), remove the `## Maintaining a nested document index` section through the line before the next heading in `src/Cohesive.Relations/README.md`. Both feeds use the same two archives. With .NET SDK 10.0.402, run from the archive root:

```sh
for project in Cohesive Cohesive.Relations; do
  dotnet pack "src/$project/$project.csproj" -c Release -o ./feed \
    -p:Version=0.1.0-eval.90f30c6b \
    -p:RepositoryCommit=90f30c6b76508fb2ea66ec524404e3a97407c6e2 \
    -p:ContinuousIntegrationBuild=true -p:NuGetAudit=false
done
```

The [qualification helper](../../qualify.py) verifies each vendored package against
its SHA-256 before use. NuGet archives can differ in metadata on rebuild. Repinning
requires new package hashes, lockfiles, qualification and measurement evidence.
