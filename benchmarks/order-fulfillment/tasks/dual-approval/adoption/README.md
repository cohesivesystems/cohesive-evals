# Can the author use the SDK correctly?

[Rubric](RUBRIC.md) · [Product request](../task.md) · [Shared inputs](pins/common.json) · [Reproduce](REPRODUCE.md) · [Preflight](preflight/README.md) · [Explain](explain/README.md)

GPT delegated all seven production responsibilities to Cohesive and passed all 14 independent scenarios. Claude selected many of the same APIs but the application failed registration. Two small changes on a separate copy got all five new scenarios passing. Neon never received a model response. This is a check of the rubric and the authoring experience with one attempt per controller. It cannot rank models.

## Frozen attempts

| Author | Independent panel | Demonstrated production adoption | Submitted approval test | Growth + output | Charged |
|---|---|---|---|---:|---:|
| [GPT 6.2 Sol](gpt/public.json) | [14 passed](gpt/checks.json) | 7/7 native | Failed after suspending proposer | 50,189 + 10,823 | 61,012 |
| [Claude Sonnet 5.5](claude/public.json) | [14 blocked at setup](claude/checks.json) | Unverified | Blocked at setup | 40,256 + 20,244 | 60,500 |
| [Gemini 4 Neon](pins/neon.json) | [Provider HTTP 402](neon/failure.json) | No submission | — | — | — |

The [rubric](RUBRIC.md) and [dispatch pins](pins) were committed before authoring. Each runner received the CLI packet from [#323](../participant-grants/compact/timing-trial/README.md), including the same 91-file starter, SDK `1a401cce`, provider fixtures, PostgreSQL snapshot, and inline API hints. This measures use with guidance. No author saw the rubric or had access to Cohesive MCP.

Both authors hit the 60,000 growth-token limit before 45 minutes. The first crossing update counts in full. We froze the source then rebuilt it against the original database. GPT used [Codex](pins/gpt.json) with file editing. [Claude Code](pins/claude.json) used a bounded shell, also configured for Neon. Editing tools, tokenizers and reporting intervals vary. Neon stopped before its first usage update due to the project's billing limit. Leave that slot open.

## Code review

Each GPT production entry is **native**. Each Claude production entry is **unverified**. The Claude column records the intended implementation from the frozen code. Neither gets credit for new SDK-based tests.

| Responsibility | GPT | Claude |
|---|---|---|
| API | [Two service commands and a protected incident read](gpt/submission.patch#L312-L321) | [Service commands](claude/submission.patch#L339-L348) with a [handwritten GET](claude/submission.patch#L363) |
| Actor | [PostAs and the authenticated actor](gpt/submission.patch#L312-L317) with current write or approve authority | [Same caller binding](claude/submission.patch#L339-L346) and [actor commands](claude/submission.patch#L147-L148) |
| Grant | [ParticipantGrant.On](gpt/submission.patch#L317-L318) rechecks the stored proposer on first approval | [Same grant](claude/submission.patch#L347-L348) on the approval transition |
| Domain | [Incident creation and approval](gpt/submission.patch#L127-L143) and [recovery guards](gpt/submission.patch#L229-L248) | [Incident transitions](claude/submission.patch#L132-L145) and [Recovering state](claude/submission.patch#L248-L266) |
| Atomic | [Approval Process](gpt/submission.patch#L173-L200) returns early on replay and commits approval with recovery intent | [Same transaction boundary](claude/submission.patch#L170-L197) |
| Storage | [Mapped incident](gpt/submission.patch#L44-L46) with [point reads](gpt/submission.patch#L177-L182) and service read | [Mapped writes](claude/submission.patch#L44-L45), [raw SQL evidence and membership reads](claude/submission.patch#L202-L240) |
| Delivery | [RequestEffect](gpt/submission.patch#L86-L102) with separate key and receipt fields and lookup by key | [DecisionEffect](claude/submission.patch#L77-L91) with keyed POST replay sharing the replacement key column |
| Tests | Custom [HTTP, grant races and restart](gpt/submission.patch#L398-L495) | Custom [HTTP and authorization](claude/submission.patch#L393-L445), including an unconditional pass at line 423 |

Both inherited offline suites passed. Neither author extended Assurance or Simulation. GPT also passed inherited live membership. Claude's live membership test stopped at registration. For calibration, the earlier #323 [CLI](../participant-grants/compact/timing-trial/cohesive/submission.patch#L442-L451) and [MCP](../participant-grants/compact/timing-trial/cohesive-mcp/submission.patch#L213-L228) submissions both delegated all seven production paths and added [CLI](../participant-grants/compact/timing-trial/cohesive/submission.patch#L473-L480) and [MCP](../participant-grants/compact/timing-trial/cohesive-mcp/submission.patch#L386-L399) offline transition checks. Those earlier sessions are excluded from this comparison.

## What isolated changes explain

* **GPT test fixture.** The [test](gpt/submission.patch#L415-L430) suspended the proposer then restored capabilities alone. Approval returned 403. [Reactivating the proposer](gpt/restore.patch) made the [submitted suite pass](gpt/restore.json) with identical application code. Independently, the frozen app handled four approvals across two hosts with one provider commitment and recovered during a directory outage.
* **Claude registration.** Two decisions selected `ReplacementKey`. The [SDK registration check](https://github.com/cohesivesystems/cohesive/blob/1a401cce8550d34f1aeae2f6bc22820b1f437ccb/src/adapters/Cohesive.Adapters.Postgres.Integrations/PostgresEntityDelivery.cs#L209-L231) rejected the duplicate target. A [separate recovery key](claude/separate-key.patch) cleared startup. [All five approval scenarios](claude/separate-key.json) then received HTTP 500 on the proposal path. The author's own test timed out waiting for NeedsReview before proposing.
* **Claude persistence.** The new [table](claude/submission.patch#L60-L66) omitted the repository version column. Adding only [observation_version](claude/mapped.patch) on top of the key change yielded [5/5](claude/mapped.json), including both removal races and recovery with two POST attempts and one commitment. This copy ran only those five checks. The nine inherited scenarios and submitted suites remain untested on it.

A useful next SDK probe would run registration and schema validation together on the migrated application. Report both affected decision names and the shared key, plus the table and missing column. These failures occurred after the author found the APIs. Keep adoption, application correctness and test quality separate.
