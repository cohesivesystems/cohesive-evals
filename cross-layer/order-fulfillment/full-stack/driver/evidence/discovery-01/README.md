# Can authors find and use a compiling SDK example?

## Protocol before dispatch

Compare access to [one offline example](../../COHESIVE-EXAMPLE.md) within each of the two native arms. The only addition is a file at the application root. The prompt does not mention it. The example uses the existing inventory limit and supplies no solution to either request. Conventional has no Cohesive SDK, so it is outside this question.

Run eight fresh turns from the [prepared workspaces](../environment-01/README.md). Hold the SDK at 75fecb77, CLI at 0.169.0, model at gpt-6.2-sol, budget at 60,000 uncached input plus output tokens and deadline at 45 minutes. Match task, starting application, starter tests, tool inventory, database and author image exactly within pairs. Each task has an independent qualified parent. No code, tests or data flow between authors.

| Batch | Cancellation · Cohesive | Cancellation · MCP | Picking · Cohesive | Picking · MCP |
|---|---|---|---|---|
| 1 | Guide | Control | Control | Guide |
| 2 | Control | Guide | Guide | Control |

Use separate disconnected containers. Each cell gets one turn. Alternate exposure order across task and arm to reduce systematic timing bias. Keep capped turns and report overshoot. No candidate repairs.

- Check exposure separately from observed use. A file listing alone does not count as reading the example.
- Review completed actions for SDK documentation, reflection or package inspection and semantic calls. Record returned text characters, including guide reads, separately from token usage. Record errors on decision kinds and property status. Count the first run of task-specific tests and the first passing invocation by elapsed time and cumulative usage at the next controller boundary. Exclude running the example by itself.
- Reconstruct each patch and run the submitted suite on a fresh restore. Separate missing suites, build failures, setup errors and named assertions. Reuse the 310 cancellation checks, 15 picking checks, retained cancellation and bounded offline release comparisons. Record inferred migration commands separately.

This is one pair per task and arm. Compare each pair descriptively. No framework ranking, causal estimate or change to the SDK, controller, prompts or MCP defaults.
