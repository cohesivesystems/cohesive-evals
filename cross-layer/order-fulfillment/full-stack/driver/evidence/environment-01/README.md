# Shared environment pilot

## Protocol before dispatch

Run one matched pair per arm and task as an environment check before committing to a repeated experiment. Use the [fixed-SDK checkpoints](../budget-02/README.md), gpt-6.2-sol, Codex CLI 0.169.0, .NET 10.0.402, Cohesive 75fecb77, and the same 60,000 uncached input plus output and 45-minute limits. Restore the qualified parent independently on every turn. Freeze submissions without repairs.

- **Control** uses the previous bare SDK image and sources.
- **Prepared** adds the verified Ubuntu tools, loopback psql defaults and a locked executable test project. The project includes a shared framework reference. No tests, business logic, task hints or Cohesive examples are supplied. Keep the prompt, source outside the new test directory, local NuGet feed, database and semantic tools fixed.

Run one batch of three isolated arms at a time. For cancellation run control then prepared. Reverse that order for ranked picking. Compare missing tools, restore diagnostics, source edits, budget stops, submitted tests and independent grades. Run the 310 cancellation checks, the 15 ranked checks, the inherited release oracle and retained cancellation on ranked applications. Record any inferred migration separately. A setup error is not a failed assertion.

This first pair checks whether the fixture works and is discoverable. It cannot identify an effect size, separate individual environment changes or rank frameworks. Do not change the SDK, budget or MCP behavior during this pilot.
