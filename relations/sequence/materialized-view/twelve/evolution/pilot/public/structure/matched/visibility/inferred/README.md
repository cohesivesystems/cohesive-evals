# Inferred preview limits and empty sample tables

**All 16 drafts and all 16 final applications passed 42 checks and fresh-process readback.** Each final application was identical to its sealed draft. Cohesive changed 45.1% fewer lines and used 4.4% more charged tokens. Each stack used fewer tokens in four of eight matched pairs.

| Eight GPT sessions per arm | Conventional C# | Cohesive |
|---|---:|---:|
| First drafts passing | 8/8 | 8/8 |
| Final applications passing | 8/8 | 8/8 |
| Added plus deleted lines | 144 | 79 |
| Changed regions per application | 3–9 | 4–5 |
| Median changed members | 3 | 4 |
| Drafting tokens | 101,543 | 90,100 |
| Verification tokens | 25,326 | 42,376 |
| Total charged tokens | 126,869 | 132,476 |
| Opening uncached input | 36,144 | 29,224 |
| Total excluding opening uncached input | 90,725 | 103,252 |

Cohesive saved 11,443 tokens in drafting and spent 17,050 more in verification. Charged tokens count uncached input plus output. Excluding opening uncached input raises the gap from 4.4% to 13.8%. That sensitivity check cannot normalize caching. Smaller edits still touched more members at the median. [Session results](results/results.json) include costs, source changes and grades.

## How authors verified the change

All eight Cohesive authors ran temporary checks of both plans. Conventional authors built their applications and none ran an equivalent local example. Both arms received the same hidden assessment. The comparison includes different amounts of voluntary verification.

Seven Cohesive authors used `.EmptyRemaining()`. The eighth encountered a missing Customer table and added empty registrations individually. All eight supplied explicit limits. The task requires filtering before the page limit, so tight explicit limits can test a behavior inferred limits would leave unchallenged. The packaged check demonstrates inference works. This cohort provides no evidence of author savings from inference.

Three authors retried. One increased the explicit source limit from one to two after the Load to Customer path diagnostic and revised the sample at the same time. One added the missing tables. One corrected the temporary operator connection configuration with `Enlist=false`. All eventually succeeded without editing production code.

The [original counter](../shared/preview_usage.py) recorded nine completed `dotnet run` commands across seven authors, with two retries. Manual review of verification commands and edits identified two additional direct DLL executions by Cohesive-4-1, including a successful check after the operator setup failure. [Preview observations](preview-usage.json) separate manual annotations from the original counts. The missing Customer error falls under the original classifier's other failures.

In the [previous run](../defaults/README.md), five Cohesive authors ran previews and verification cost 34,406 tokens. This time all eight did and verification cost 42,376. The overall gap narrowed from 17.9% to 4.4%, with conventional cost rising by 12,318 tokens and Cohesive cost falling by 2,623. The small repeated sample, changing cache exposure and voluntary checks preclude attributing the difference to the API change.

The [SDK revision](https://github.com/cohesivesystems/cohesive/commit/35252c219b61497ac76c11e7c9835477e12bd47b) adds a two-argument preview and explicit opt-in for omitted sample tables. The [offline check](Shared.cs.txt) uses one dataset for Load Search and Route Search. It replaces nine empty registrations with `.EmptyRemaining()` and removes the explicit page limits. Missing tables still fail by default.

The packaged check passed both projections and change routing. Both reference applications passed all 42 checks and fresh-process readback. All eight unchanged stage 14 starters failed the intended EV-15-1 check. These are qualification results, separate from author outcomes.

## Matched comparison

Repeat the [visibility protocol](../protocol.md) with four paired starters and two trials each. The [manifest](manifest.json) fixes the same controller, model, schedules, budgets, applications, schema, task and scorer as the [default-sharing run](../defaults/README.md). Only the Cohesive.Relations assembly, XML documentation and [guide](SDK.md) change. Compare draft and final outcomes, change scope, charged tokens by phase, preview attempts, missing inputs and compile errors. Separate tool use from correctness. This comparison measures the bundled change, with voluntary verification.

## Reproduction

Use the [prior environment and paths](../defaults/README.md#reproduction) and build the SDK at the pin above. Copy the unchanged feed helper beside the new check in a fresh temporary directory. The helper reads the check relative to its own path.

```sh
CHECK=$(mktemp -d)
cp ../shared/feed.py Shared.cs.txt "$CHECK/"
python3.13 "$CHECK/feed.py" "$MATCHED" "$ORIGINAL" "$BIN" "$FEED"
python3.13 ../qualify_visibility.py "$MATCHED" "$FEED" "$MATRIX" "$CONTROLS"
python3.13 default_study.py prepare "$MATCHED" "$ORIGINAL" "$PREVIOUS" "$FEED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
python3.13 default_study.py validate "$MATCHED" "$ORIGINAL" "$PREVIOUS" "$FEED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
```

Validation requires exact frozen bytes. With author dispatch authorized, run the same command with live, grade and export in sequence. Keep transcripts and fixtures local.
Run `PYTHONPATH="../shared:$PYTHONPATH" python3.13 comparison.py` here to verify the archived comparison offline. The manual review annotations require the original local verification logs.
