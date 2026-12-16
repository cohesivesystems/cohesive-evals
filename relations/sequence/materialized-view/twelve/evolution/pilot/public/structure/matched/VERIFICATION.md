# Stage 12 verification cost

**About half of the extra 18,297 charged tokens came before the first edited build finished.** All four Cohesive authors found the same one-line filter. Each searched the SDK XML first, then built a temporary check after the application compiled. No conventional author ran a temporary program.

| Four sessions per arm | Conventional | Cohesive | Difference |
|---|---:|---:|---:|
| Through successful edited build | 43,506 | 52,541 | +9,035 |
| After that build | 4,580 | 13,842 | +9,262 |
| Total | 48,086 | 66,383 | +18,297 |

The [event analysis](verification.py) reconciles [eight records](verification.json) against the original [session totals](results/results.json). The build boundary is the first usage update following a successful build of edited code. One session edited Search.cs with sed and built it in the same command. That boundary is recoverable here even though the original file-change detector left it blank. The historical archive is unchanged.

## Where the effort went

**Finding the filter.** The packaged guide mentions filters but never shows the child predicate. Seven pre-edit XML commands produced large responses. The next model requests after these responses used 20,037 charged tokens combined. This measure includes the next model output and sometimes a batched build result. It overlaps the first row above and cannot be interpreted as removable cost.

**Checking the relation.** All four temporary programs failed to compile on their first run. Three guessed `RootedLookup.RootId`, one then tried `Owner`, and one used `.Count` on the array returned by `AffectedRoots`. All four eventually reached an operator configuration error because they also constructed a database view. Every preview program ultimately ran successfully. There were 13 run commands for four successful checks. The 9,679 tokens charged after the first run command across those sessions include retries and final reporting. They are part of the after-build total.

## Proposed guide change

Put a short entry beside the existing offline preview example. Use a domain unrelated to the task. Keep the [runnable cart example](Filter.cs.txt) available separately so authors can check the signatures without reading the full XML index.

> Filter a direct child collection with a Boolean property or its negation, for example `var lines = carts.Children<Line>(l => l.CartId).Where(l => !l.Hidden);`. Declare one filter per child source. Excluded rows do not consume the source limit or drive downstream lookups. A parent with no visible children remains in the result.
>
> Call `PreviewAsync` directly on the compiled relation with sample roots and tables. Register empty tables with `.Add<T>()`. Inspect `page.Rows` and `page.Lookups`. Each lookup exposes `Root`, `Source`, `Key.First` and `Key.Second`. Use `page.AffectedRoots(before, after).Length` or `.Any()` to check page-local changes. Preview needs no database or operator source.
>
> Test physical bindings separately. For a PostgreSQL operator data source specify both `Pooling=false` and `Enlist=false`.

The [stage-specific check](Preview.cs.txt) is for reviewers only. It uses the public plan with 100 hidden stops and one visible stop across two owners sharing a facility. It checks the alias result, absence of hidden downstream dependencies, cancellation, reactivation and a move between hidden images. The unchanged stage 11 starter with the stage 12 contract fails with `Too many rows for Stop.` Both the cart and the completed reference passed with the locked SDK in a network-disabled container. This covers one sample page. The database scorer remains responsible for SQL pushdown, persisted dependencies and publication.

## Reproduction

From the study directory, set LOCKED to the private packet root and MATRIX to the qualified public-plan output. Run with the same .NET 10 image as the pilot, with the locked Cohesive feed mounted read-only at /feed. Use a disposable directory for the console project.

```sh
work=$(mktemp -d)
cp "$LOCKED/Cohesive12/work/Contract.cs" "$LOCKED/Cohesive12/work/packages.lock.json" "$work/"
sed 's|<TargetFramework>|<OutputType>Exe</OutputType><TargetFramework>|' \
  "$LOCKED/Cohesive12/work/Search.csproj" > "$work/Search.csproj"
cp Filter.cs.txt "$work/Program.cs"
dotnet run --project "$work"
cp "$MATRIX/cohesive12/references/Cohesive.cs" "$work/Search.cs"
cp Preview.cs.txt "$work/Program.cs"
dotnet run --project "$work" --no-restore
cp "$LOCKED/Cohesive12/work/Search.cs" "$work/Search.cs"
if dotnet run --project "$work" --no-restore > "$work/control.log" 2>&1; then exit 1; fi
grep -F 'Too many rows for Stop.' "$work/control.log"
```

With the staged pilot Python environment, run `python3.13 verification.py "$LIVE" "$OUTPUT"` on the private matched session directory. Only numerical usage and outcome labels are exported.

A future test should change the guide alone, keeping the same SDK binaries and reviewed starters. Compare documentation reads, first-run success, post-build usage and overall correctness. Record whether a preview was attempted so skipping verification cannot be mistaken for easier verification. These observations do not establish how much a guide change would save.
