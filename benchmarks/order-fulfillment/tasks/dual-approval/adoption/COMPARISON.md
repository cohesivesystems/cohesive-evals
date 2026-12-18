# Two-person approval under rubric v2

[Rubric](RUBRIC-v2.md) · [36 assessments with patch lines](assessment-v2.csv) · [Original #326 report](README.md)

**All four authors chose SDK-backed approval and delivery.** Only three applications started. The fourth failed while registering a delivery effect. The original [#326 assessment](README.md#code-review) called every affected production path unverified. V2 preserves that execution limit while recording which mechanisms the author selected.

| Frozen submission | Authored native | Verified native | Independent checks | New SDK tests | Submitted suites passed |
|---|---:|---:|---|---|---|
| [323-cli](../participant-grants/compact/timing-trial/cohesive/checks.json) · GPT | 7/7 | 7/7 | 14/14 | Yes | 3/3 |
| [323-mcp](../participant-grants/compact/timing-trial/cohesive-mcp/checks.json) · GPT | 7/7 | 7/7 | 14/14 | Yes | 2/3 |
| [326-gpt](gpt/checks.json) · CLI | 7/7 | 7/7 | 14/14 | No | 2/3 |
| [326-claude](claude/checks.json) · CLI | 5/7 | 0/7 | 14 blocked at setup | No | 1 inherited pass, 2 blocked |

All seven production opportunities were available. Claude wired five through the SDK and two through mixed paths. Its 0/7 verified score reflects **one registration failure and six blocked paths**. No independent behavioral assertion ran. [Neon](neon/failure.json) had no submission after HTTP 402 and is excluded.

## Where the implementations differ

| Responsibility | Three GPT submissions | Claude submission |
|---|---|---|
| API | Service commands and protected read | Mixed. [Service commands](claude/submission.patch#L339-L348) and [ASP.NET GET](claude/submission.patch#L363-L364) |
| Actor, grant | Authenticated actor and transactional proposer check | Same [PostAs and ParticipantGrant.On](claude/submission.patch#L339-L348) choices |
| Domain, atomic | Guarded transitions in one approval Process | Same [transaction boundary](claude/submission.patch#L171-L197) and [guarded changes](claude/submission.patch#L248-L266) |
| Storage | Repository reads and writes | Mixed. [Mapped commands](claude/submission.patch#L43-L44) but [SQL evidence and membership reads](claude/submission.patch#L202-L240) |
| Delivery | [CLI](../participant-grants/compact/timing-trial/cohesive/submission.patch#L208-L221), [MCP](../participant-grants/compact/timing-trial/cohesive-mcp/submission.patch#L103-L115) and [GPT](gpt/submission.patch#L86-L102) bind RequestEffect with lookup by key | Native, startup failure. [DecisionEffect](claude/submission.patch#L77-L91) reused the replacement decision's key column. |

Claude's handwritten GET accounts for both mixed rows. The route bypasses service binding and the query bypasses repository reads. The actor row covers only the two commands.

## Migration and test findings

All four wrote migration SQL. Three schemas supported the observed incident writes and reads. Claude's [table](claude/submission.patch#L60-L66) omitted `observation_version`. The [key-only copy](claude/separate-key.json) started but returned HTTP 500 on all five new scenarios. [Adding that column](claude/mapped.patch) yielded [5/5](claude/mapped.json) on the copy. This identifies a second integration defect without assigning a second startup cause.

- Both #323 authors used Assurance with Simulation-generated inputs for 50 passing cases each, including self-approval and duplicate receipts ([CLI](../participant-grants/compact/timing-trial/cohesive/submission.patch#L462-L506), [MCP](../participant-grants/compact/timing-trial/cohesive-mcp/submission.patch#L365-L403)). MCP's live suite timed out waiting for two direct lock waiters. The [diagnostic](../participant-grants/compact/timing-trial/cohesive-mcp/wait.json) saw one direct and two total. The original wait graph was unavailable.
- Both #326 authors added HTTP tests only. GPT's test left the proposer suspended. A [fixture-only correction](gpt/restore.patch) [passed](gpt/restore.json). Claude's new test could not start. Its [unconditional assertion](claude/submission.patch#L423) also cannot detect a regression. Both inherited offline suites passed.

## Scope

This retrospective uses the original public patches and grade files from [#323](https://github.com/cohesivesystems/cohesive-evals/pull/323) and [#326](https://github.com/cohesivesystems/cohesive-evals/pull/326). CSV line ranges refer to each `submission.patch`, counted from one. Each row cites a code decision. Execution comes from the linked checks above. The four submissions were frozen before this rubric revision.

The sessions shared task, SDK `1a401cce` and 60k growth budget. [#323's starter hashes differ](../participant-grants/compact/timing-trial/pins/sources.json). [#326](pins/common.json) reused the CLI starter. GPT ran on Codex CLI 0.169.0 in #323 and 0.177.3 in #326. No model or MCP effect can be isolated here. A useful next experiment is whether a shared preflight surfaces both integration defects early enough for authors to correct them.
