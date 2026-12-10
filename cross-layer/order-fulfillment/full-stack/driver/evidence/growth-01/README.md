# Growth-budget rehearsal

## Pinned before dispatch

One fresh gpt-6.2-sol turn per arm on [cancellation](../../../remainder/task.md), then one per arm on [ranked picking](../../../ranked/task.md). Run the three arms concurrently within each task. Use independent qualified starts from budget-02, Codex CLI 0.169.0 and the [pinned inputs](inputs.json). Both Cohesive arms have identical sources, [example](COHESIVE-EXAMPLE.md) and [SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-138e3588). Only the MCP arm has semantic tools. All arms get the prepared test project.

Stop at 45 minutes or the first update reaching 60,000. Count all output plus positive growth in each input over the previous input and output combined. Opening input is free. Record overshoot, uncached and gross usage, tool calls, instructions and elapsed time. No repairs or extra turns.

Freeze and reconstruct each patch. Grade 310 cancellation observations or 15 ranked pages with 310 retained cancellation observations, plus 3,452 inherited offline comparisons per arm. Record clean submitted-test runs separately. Distinguish setup, build and behavioral failures. These six sessions calibrate the budget. Changes in the SDK and guide prevent attributing differences from earlier sessions solely to the meter.
