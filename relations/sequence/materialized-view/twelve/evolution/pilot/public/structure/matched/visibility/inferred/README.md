# Inferred preview limits and empty sample tables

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
