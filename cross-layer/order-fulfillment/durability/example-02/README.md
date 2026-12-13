# Named ASP.NET policies and a runnable SDK example

[Issue #205](https://github.com/cohesivesystems/cohesive-evals/issues/205) follows the [four-turn pilot](../example-01). We compared the updated package guides alone with the same guides plus a [runnable echo service](DURABLE-EXAMPLE/Program.cs). [Results by trial](results.md) link to the original submissions and grades. [Session summaries](sessions.json) include input, output, shell activity and missing lengths.

## Findings

**All 12 submissions passed all 11 independent recovery cases and both native activity checks.** The earlier missing-resolver startup failure did not recur. Ten submitted suites passed. The two failures were both in the Claude guides-only group.

| Model | Median charged tokens, guides → example | Median uncached input | Finished below budget | Median seconds |
| --- | ---: | ---: | ---: | ---: |
| Claude | 104,361 → 93,305 (−10.6%) | 81,824 → 68,767 | 0/3 → 3/3 | 217 → 278 |
| GPT | 100,609 → 95,280 (−5.3%) | 74,732 → 69,801 | 1/3 → 2/3 | 494 → 529 |

All six example sessions referenced the example directory and provided submission notes. Two guides-only sessions provided notes. The median number of bytes recorded for inspection fell from 89,149 to 48,750 for Claude and from 41,227 to 32,199 for GPT. Both models generated more output tokens at the median and took longer. The fastest token result for GPT was [guides trial 2](guides-gpt2). The example's advantage varied across turns. GPT example trial 3 recorded over 1 MB of mixed command output. Seven GPT command lengths are unavailable. The controller logged a connection reset during GPT example trial 2, but its completion, counters, frozen artifacts and all grades reconciled.

### Authorization review

Review of the [twelve patches](results.md#individual-observations) found that 11 declared both requirements and used `AddCohesiveAuthorization`. All six guides-only submissions adopted it. [Claude example trial 3](example-claude3/submission.patch) explicitly omitted operation requirements while keeping identity authorization. The example did not guarantee adoption.

Nine submissions registered ASP.NET policies with unconditional assertions under the local-identity contract. [GPT guides trial 1](guides-gpt1/submission.patch) checked the local identity and [trial 2](guides-gpt2/submission.patch) checked grants. These are source observations. Only the separate echo smoke check exercises denied callers. An authorization comparison would need distinct trusted callers and independent allow and deny checks on both routes.

### Submitted suite failures

- [Claude guides trial 1](guides-claude1/tests.json) admitted 12 different orders against shared stock before two interruptions. The first request returned HTTP 500. [Issue #206](https://github.com/cohesivesystems/cohesive-evals/issues/206) tracks this workload outside the sequential independent-intent contract. Its cause remains open.
- [Claude guides trial 3](guides-claude3/tests.json) counted eight existing identities after admitting seven. The next 992 admissions left the total at 999, so the first overflow request was still within capacity. A [diagnostic replay](capacity-recheck.json) changed only `var existing = 8;` to `var existing = 7;` in the test program and passed. The results table keeps the original failure.

## SDK change

[SDK PR #679](https://github.com/cohesivesystems/cohesive/pull/679) adds opt-in binding from service requirements to registered ASP.NET policies with the same name. Hosts can call `AddCohesiveAuthorization().AddPolicy(...)` once during composition. The route still rejects missing names. Explicit route resolvers take precedence. The host remains responsible for authenticating users and granting access. The adapter still checks the service identity and grants separately through the configured service runtime.

The [evaluation prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-b62428bd) applies the SDK commit to the prior dependency revision, keeping the previously pinned core and Durable Task packages. The [manifest](dependency-manifest.json) identifies the source and package. The [patch](adapter.patch) updates only the production reference and the two corresponding restore locks. The sample and both conditions use this adapter.

## Example qualification

The [smoke run](smoke.json) used the pinned Docker SDK, offline packages and a fresh Durable Task scheduler. The sample issues signed local cookies for three synthetic identities, projects authenticated permissions into the Cohesive operation context, and requires echo.write and echo.read separately. The reader's POST returned 403. A caller with both permissions then received 202 on the same identity with different text. The writer's GET returned 403. The authorized caller retrieved the expected string with HTTP 200. Polling can return 202 before completion.

This is a local example with no exposed sign-in route. It does not model production login, repository effects or compensation. The fulfillment benchmark specifies a single host-provided identity. Its recovery score cannot establish whether a second caller would be denied.

## Design

All twelve sessions were fresh. Each model received three independent turns in each condition. Within provider, the dispatches differ only by the two files in DURABLE-EXAMPLE. The example was discoverable in the workspace without a prompt change. For each provider, two sequences started in opposite conditions and switched conditions after each turn. Workspaces, databases and schedulers were disposable. Authoring and grading overlapped, so elapsed time includes contention and tool waits.

Each author had 45 minutes or 100,000 uncached input plus output tokens. The controller stops at the first usage report crossing the budget. Frozen work is graded even at cutoff. [Shell instrumentation](../example-01#reading-the-traces) retains coarse categories and byte counts. An example reference is evidence of discovery. It cannot prove the author ran the example. Each median is computed independently. Three observations per configuration do not establish a model ranking or a causal effect. Both groups use the new SDK, so this comparison cannot isolate the adapter's effect from the previous pilot.

The [recovery protocol](../matched-02#what-the-scores-mean) includes the control, eight crash points, terminal failure and capacity. Native evidence checks for separate completed activities on fulfillment and compensation. Submitted suites are graded separately and exercise different scenarios.

## Reproduction

Use the [matched prerequisites](../matched-02#reproduction) and the archived adapter. To rebuild the package, check out SDK tag `eval-sdk-b62428bd`, set trial to the absolute path of this directory and use the original 3fa9fad4 evaluation dependencies.

```sh
dotnet pack src/adapters/Cohesive.Adapters.AspNet -c Release -o /tmp/policy-feed \
  -p:Version=0.1.0-eval.b62428bd -p:DirectoryBuildTargetsPath="$trial/pinned.targets" -p:NuGetAudit=false
```

From the [driver directory](../../full-stack/driver), set provider to claude or the Linux exec server path and use a fresh out path. The first command after argument setup consumes a model turn. Append `--example` to the argument list for the example condition. In that workspace, run `dotnet run --project DURABLE-EXAMPLE` with the supplied scheduler.

```sh
set -- cohesive "$provider" "$out" --package-guides --service-retention --observer --fixed-core --policies
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
```

For offline verification set PYTHONPATH to the repository root. Run `python3.13 matched_report.py` and `python3.13 -m unittest test_matched_durability test_claude_author`. These reconcile frozen dispatches, patches, command outcomes, token counters, native evidence and reported aggregates without dispatching models.
