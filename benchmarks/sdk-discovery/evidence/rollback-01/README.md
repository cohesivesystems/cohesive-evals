# Can a runnable rollback example reduce repair cost?

[SDK #945](https://github.com/cohesivesystems/cohesive/issues/945) · [Evaluation #289](https://github.com/cohesivesystems/cohesive-evals/issues/289) · [Trials](trials.csv) · [Evidence](results.json) · [Previous panel](../repair-panel-01/)

## Findings

All 15 repairs passed across six distinct application manifests. The example reached nine of ten tool-enabled readers before
diagnosis. One CLI reader worked from application files without a recorded
lookup. All five MCP submissions were byte-identical. Every author changed
the inventory release to a strict transition. One source-only author also
incremented the process revision from 2 to 3.

| Configuration | Pass | Example visible | Gross tokens | Charged tokens | Charged sum | Diagnosis | C# lines |
|---|---:|---:|---:|---:|---:|---:|---:|
| Source | 5/5 | — | 472,589 | 32,301 | 160,893 | 32.2 s | 440 |
| Source + CLI | 5/5 | 4/5 | 470,506 | 35,084 | 154,221 | 33.3 s | 362 |
| Source + MCP | 5/5 | 5/5 | 405,796 | 32,812 | 155,241 | 31.5 s | 484 |

Time, line counts and per-session token columns are medians. Gross includes
cached input. Charged excludes it. The CLI charged median was 8.6% above
source and MCP was 1.6% above. The sums went the other way. Two CLI runs
used under 24,000 charged tokens each. With only five observations, the
ranking depends on the statistic.

### Comparing the previous refusal trials

The [baseline CSV](baseline.csv) adds the new timing and inspection measures
to the refusal subset of #286 using its archived controller traces.
Arrows show previous to current medians or counts out of five.

| Configuration | Charged tokens | Charged after diagnosis | Method-body probes after diagnosis |
|---|---:|---:|---:|
| Source | 31,655 → 32,301 | 11,220 → 18,187 | 2 → 2 |
| Source + CLI | 27,066 → 35,084 | 5,866 → 8,848 | 0 → 3 |
| Source + MCP | 28,797 → 32,812 | 6,873 → 8,454 | 2 → 2 |

There is no clear evidence of token savings. Post-diagnosis usage rose even
for the unchanged source control. The example reached readers, but five
tool-enabled sessions still wrote inspection commands targeting AtomicHttp.
The [declarative MapAtomicPost overload](https://github.com/cohesivesystems/cohesive/blob/689adb2b/src/adapters/Cohesive.Adapters.AspNet/Services/AtomicHttp.cs)
handles transition rejection before reading a result. Its lookup summary
omits that ordering and the use of the configured conflict code.

A focused follow-up could expose those response rules at MapAtomicPost
lookup, including when a projection runs after commit. Randomize existing
and enhanced summaries in the same run. Track method-body inspection and
post-diagnosis usage alongside correctness.

## What changed

The [PostgreSQL example](https://github.com/cohesivesystems/cohesive/blob/b77c7b00/src/Cohesive.Tests/Postgres/AtomicRollbackTests.cs)
reserves one of two units and tries to confirm an already confirmed order.
Strict refusal leaves two units. Handling the refusal as data and returning
normally leaves one. The test runs both variants against the same database.

The [discovery implementation](https://github.com/cohesivesystems/cohesive/blob/b77c7b00/src/Cohesive.Sdk.Discovery/SdkLookup.cs)
embeds the strict lambda from that test. CLI and MCP show it on the first
page for Abort, AbortAtomic, Rollback, Transition and TryTransition after
checking the process package for both methods. Readers see the snippet and
explanation. The complete test runs in the SDK repository. Symbol counts
still describe real APIs, so a zero-hit Abort lookup can provide guidance.

## Controls and interpretation

The [previous refusal task](../cross-layer-01/) and frozen application
689adb2b are unchanged. The same model, Linux exec-server, lock, package feed,
pre-edit workspace, prompts, 300-second timeout and 40,000 uncached input plus
output token limit apply. The original 179d1e17 entry assemblies load the
shared discovery library built from the changes committed as b77c7b00.
The build preceded the commit and its version string includes the parent SHA.
The parity record gives its actual SHA-256. The preflight compared both
transports on the route and eight lookups, including the zero-hit cases.

Five shuffled blocks each ran one concurrent trio. Grading could overlap
authoring. Each distinct completed application manifest received participant
tests, cancellation-first, shipment-first, three races and both injected
409 cases with SQL, versions, restart and replay checks. Identical submitted
manifests share a grade within this panel. Capped sessions count toward
cost and attempts, and receive no behavioral grade.

The previous panel ran separately. Cache reuse, concurrency and sampling
can move the medians. Five trials per cell on one model support descriptive
comparisons. Voluntary discovery use also makes exposure a selected outcome.

The exposure flag requires the test name and strict confirmation code in
returned CLI output or fresh MCP guidance. This measures visibility. Source
lines count distinct C# line texts visible in shell output before diagnosis.
Post-diagnosis cost uses the last cumulative usage notification before the
successful diagnosis marker as the split. Method-body probes count subsequent
shell commands mentioning GetMethodBody, GetILAsByteArray, PEReader,
GetMethodIL or GetILBytes. They indicate attempted inspection. A search for
installed tools alone does not qualify.

## Replay

Start with the [prior inputs](../repair-panel-01/#replay) and fresh output
and tools directories. Set SDK to a checkout of b77c7b00. This build replaces
only the shared discovery DLL. A local rebuild can have different version
metadata. Both transports must use identical bytes, verified at preflight
and checked again before dispatch and collection.

```sh
export PYTHONPATH="$PWD"
out=.benchmark-runs/rollback-replay
tools=.benchmark-runs/rollback-tools
mkdir "$tools"
cp -R "$INPUTS/tools" "$tools/"
dotnet build "$SDK/src/Cohesive.Sdk.Discovery" -c Release
for tool in Cohesive.Sdk.Cli Cohesive.Adapters.Mcp.Development; do
    cp "$SDK/src/Cohesive.Sdk.Discovery/bin/Release/net10.0/Cohesive.Sdk.Discovery.dll" "$tools/tools/$tool/"
done
runner=benchmarks/sdk-discovery/repair_panel.py
python3.13 "$runner" "$out" "$PAIRED" "$tools" --rollback
python3.13 "$runner" "$out" "$PAIRED" "$tools" --rollback --binary "$EXEC_SERVER"
python3.13 "$runner" "$out" "$PAIRED" "$tools" --rollback --qualify
python3.13 "$runner" "$out" "$PAIRED" "$tools" --rollback --collect
```

Only the binary invocation launches paid trials. To overlap grading, use
`--follow` in another terminal during authoring in place of `--qualify`.
