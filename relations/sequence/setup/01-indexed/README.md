# Indexed Load Search setup

The sequence uses [SDK commit dd90c209](https://github.com/cohesivesystems/cohesive/commit/dd90c20983d7e85d94ca18d5c8a6f9c231cf5be0)
from the first input onward. The frozen v0.1 runner and its package feed remain unchanged.
The [setup patch](cohesive.patch) updates the sequence baseline, dependency pins and locks.
The separate [step 1 solution](../../references/01-equipment-optional/cohesive.patch)
enters only after that task. The prior SDK upgrade at step 3 is no longer needed.

To rebuild, export a clean archive of the SDK commit and apply [packaging.patch](packaging.patch)
at its root. This removes the task-specific getting-started guide and its README links
from the package without changing library code. With .NET SDK 10.0.402, run from the archive root:

```sh
for project in Cohesive Cohesive.Relations; do
  dotnet pack "src/$project/$project.csproj" -c Release -o ./feed \
    -p:Version=0.1.0-eval.dd90c209 \
    -p:RepositoryCommit=dd90c20983d7e85d94ca18d5c8a6f9c231cf5be0 \
    -p:ContinuousIntegrationBuild=true -p:NuGetAudit=false
done
```

The [qualification helper](../../qualify.py) verifies each vendored package against
its SHA-256 before use. NuGet archives can differ in metadata on rebuild. Repinning
requires new package hashes, lockfiles, qualification and measurement evidence.
