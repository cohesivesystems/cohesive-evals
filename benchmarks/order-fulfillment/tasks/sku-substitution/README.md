# Reservation SKU substitution

[Task](task.md) · [Independent checks](substitution.py) · [Comparison](../../campaigns/sku-substitution-01/README.md) · [Issue #311](https://github.com/cohesivesystems/cohesive-evals/issues/311)

The warehouse redirects an existing reservation to a designated substitute. The quantity stays fixed. The old stock must be returned, replacement stock consumed and the reservation updated together. The initial pack-demo reservation is already on the target SKU. Participants need a different order to test a successful transfer.

The [shared panel](../pack-extension/match_panel.py) supplies the starter, warehouse seed, PostgreSQL restore, controller, HTTP client and separate test runner. Both arms include the same [snapshot example](snapshot.cs) in the existing executable tests. The task packet appends the Cohesive architecture constraints from pack extension. Neither the checks nor the SQL positive control are copied into author workspaces.

Qualification requires the starter tests to pass, the new route to return 404 and a reference transaction to satisfy 38 observations with the starter's real reads and shipping command. The control simulates the POST only. For submitted patches, all requests go to the application. The evaluator checks access, reservation cardinality, maximum order size, both inventory balances, concurrent retries and competing orders. A deferred PostgreSQL trigger aborts a credit at commit. A sequence proves the credit was attempted. After restart, the evaluator retries and checks current balances, shipping and replay. Concurrent requests sample contention without forcing one particular interleaving.

## Replay

Use the private pack-297 inputs, pinned images and execution server described in the [pack panel](../pack-extension/README.md). Build the same 28 package closure from e910d9f6 as 0.1.0-eval.e910d9f6 into .benchmark-runs/substitution/release/packages with the adjacent manifest. The CLI directories come from the archived pack-extension-04 comparison. Use a disposable checkout for new qualifications, which write the freeze. The public fingerprints cannot reconstruct private model traces or database archives.

From the repository root run the following commands. Only the run step starts paid sessions.

```sh
task=benchmarks/order-fulfillment/tasks
runner="$task/pack-extension"
export PYTHONPATH="$PWD:$task/driver:$runner:$task/sku-substitution:benchmarks/sdk-discovery"
export PACK_SDK=substitution
python3.13 -m unittest discover -s "$task/sku-substitution"
python3.13 -m unittest discover -s "$runner"
cli=.benchmark-runs/compact-cli
python3.13 "$runner/match_panel.py" stage "$cli/tools/Cohesive.Sdk.Cli" "$cli/compact/tools/Cohesive.Sdk.Cli"
python3.13 "$runner/match_panel.py" qualify
python3.13 "$runner/match_panel.py" run
python3.13 "$runner/match_panel.py" report
python3.13 "$runner/discovery_cost.py"
unset PACK_SDK
```

## Async snapshot comparisons

For new tests, await the second read into a local before comparing arrays.

```csharp
var before = await Snapshot(http);
await TryCommand(http);
var after = await Snapshot(http);
Checks.That(before.SequenceEqual(after), "Unexpected changes");
```

On .NET 10 an inline `before.SequenceEqual(await Snapshot(http))` can select a span overload and fail with CS4007. For a new starter that needs to support that expression, copy only [SnapshotComparison.cs](comparison/SnapshotComparison.cs) into the test project. It supplies an exact string-array overload that delays span conversion until both arguments are evaluated. It also accepts an optional equality comparer. The overload is confined to test code and has the same span comparison semantics. Other element types should use the local variable pattern.

This follow-up file was tested separately after the freeze. Including it changes the starter fingerprint. Run the compiler regression with `dotnet run --project benchmarks/order-fulfillment/tasks/sku-substitution/comparison` on .NET 10. It exercises a real asynchronous boundary, order, length, case and an explicit comparer.
