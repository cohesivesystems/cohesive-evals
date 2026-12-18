# Publication SDK comparison

[Experiment #417](https://github.com/cohesivesystems/cohesive-evals/issues/417) follows the [archived replay](../publication-lookup-414) with five [fresh pairs](order.json). Each pair runs concurrently. GPT-6.2 Sol receives the unchanged standard #410 request with 45 minutes or 40,000 uncached input plus output tokens. All ten dispatches must match the same prompt digest. Usage can overshoot on the last update.

The [pins](pins.json) retain the task, application and synthetic warehouse, inspection export with overview, controller and policy. The previous arm uses #410 binaries at 46d29bd2. The improved arm uses 2c9eb077 including compact lookup in CLI and MCP, typed fixture assertions, and the source template installed in the disposable dotnet CLI home before authoring. The read-only CLI directory also contains the improved CLI README and template source. No feature-specific instructions are added. Generated lockfiles and package snapshots differ. This measures a bundle and spontaneous adoption.

Both controls passed independent grading ([previous](previous-reference.json), [improved](improved-reference.json)). Preflight verified CLI and MCP parity on each release ([previous](previous-parity.json), [improved](improved-parity.json)). The template smoke test ran with the participant container limits and offline feed.

Report all attempts. Measure independent grades and separate test replays, net nonblank production and test LOC, token usage and SDK activity, custom inspection utilities and use of the new APIs. Preserve existing #410 activity rules, separating compact from single-symbol commands. The replay of an inspection-only executable does not count as a test pass.
