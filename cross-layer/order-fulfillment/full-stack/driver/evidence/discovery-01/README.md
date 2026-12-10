# Can authors find and use a compiling SDK example?

**Keep the example for onboarding. Leave the budget provisional.** All four authors who received the file opened it. Three submitted working Assurance and Simulation checks. The fourth stopped before editing. Each group passed the same three of four independent tasks. [Audited results](report.json) · [Reproduction](REPRODUCE.md) · [Protocol](#protocol-before-dispatch)

| Task and arm | Control tokens | Guide tokens | Clean suite, control → guide | Independent result in both |
|---|---:|---:|---|---|
| Cancellation · Cohesive | 71,375 | 61,431 | Build failed → passed | 310 passed |
| Cancellation · MCP | 62,545 | 60,313 | Missing → missing | Balance returned 404 |
| Picking · Cohesive | 40,179 | 30,753 | Passed → passed | 15 passed |
| Picking · MCP | 63,031 | 37,963 | Passed → passed | 15 passed |

MCP means Cohesive with semantic tools. Counts include uncached input and output through the first update reaching 60,000. Five sessions crossed that limit. A stop preserves work already saved. Every application passed 3,452 inherited offline comparisons. All four picking applications also passed 310 retained cancellation checks each.

### What changed

- **Cancellation.** The [control suite](control/remainder/cohesive/submitted-tests.json) tried to execute a parameterless transition with only state and activation ID. The SDK also requires a Unit input. Its application passed independently. The [guided author](guide/remainder/cohesive/submission.patch) chose a quantity input, corrected enum deserialization and a repeat-cancellation assertion, then passed offline and PostgreSQL tests. The guide does not cover Unit. Neither group reproduced the earlier invalid decision or property status members.
- **Cancellation with MCP.** Both patches were empty. Each session made one semantic call. The control had already used 54,375 tokens at the last update before its call. The guided session reached 48,031 at update four, including a 29,205-token difference between the previous context and the current cached prefix at that update alone. A smaller guide cannot address that variability by itself.
- **Picking.** Both guided authors combined offline shipping properties with database and HTTP checks. The [plain control](control/ranked/cohesive/submission.patch) used a Python integration suite. The [MCP control](control/ranked/cohesive-mcp/submission.patch) explored PostgreSQL mappings and built a view joined through a Cohesive relation. The [guided MCP author](guide/ranked/cohesive-mcp/submission.patch) used direct SQL. That architectural difference complicates any attribution of discovery effort to documentation.

The two controls with nonempty patches but no submission instructions were Cohesive cancellation and MCP picking. For both we used the SQL file and test invocation observed in the transcript. Neither empty submission supplied instructions. All other migrations followed SUBMISSION.md. No repairs.

### Where the budget went

All four guided turns used fewer counted tokens. In three pairs the guided turn used **more** for input growth plus output. The opening cache and later reuse explain the reversal arithmetically. The last three numeric columns add to the counted total above. [Definitions and limitations](../transcripts/README.md)

| Task and arm | File | First test → first pass (seconds) | SDK shell / MCP characters | Initial uncached | Later prefix gap | Growth + output |
|---|---|---:|---:|---:|---:|---:|
| Cancellation · Cohesive | Control | 206 → — | 39,823 / 0 | 4,733 | 34,298 | 32,344 |
| | Guide | 152 → 177 | 43,090 / 0 | 125 | 16,108 | 45,198 |
| Cancellation · MCP | Control | — | 32,861 / 4,271 | 15,717 | 26,238 | 20,590 |
| | Guide | — | 18,095 / 16,398 | 4,837 | 29,653 | 25,823 |
| Picking · Cohesive | Control | 106 → 106 | 0 / 0 | 15,537 | 4,886 | 19,756 |
| | Guide | 106 → 129 | 5,469 / 0 | 4,657 | 2,597 | 23,499 |
| Picking · MCP | Control | 208 → 208 | 66,479 / 40,516 | 1,433 | 8,424 | 53,174 |
| | Guide | 108 → 108 | 18,274 / 13,139 | 4,761 | 3,932 | 29,270 |

Times are rounded at the next usage update. A dash means unobserved. Shell counts include entire mixed responses to [reviewed commands](review.json), so a guide read can include application code. First pass concerns one invocation. Clean suite results above include all submitted checks.

**Next calibration.** Compare candidate stop rules on archived prefixes before another live trial. Keep actual usage visible and test how sensitive the cutoff is to cache reuse. An interrupted trace cannot tell us what the author would have done with more time.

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
