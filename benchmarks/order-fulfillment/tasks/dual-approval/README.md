# Two-person partner recovery

[Issue #287](https://github.com/cohesivesystems/cohesive-evals/issues/287) · [Product request](task.md) · [Membership parent](../warehouse-membership/README.md)

[Rubric v2 and four frozen assessments](adoption/COMPARISON.md) · [Original cross-model pilot](adoption/README.md)

## Results

[Conventional](results/conventional/checks.json), [Cohesive CLI](results/cohesive/checks.json) and [Cohesive + MCP](results/cohesive-mcp/checks.json) each passed the nine inherited scenarios and five approval scenarios. Four approvals on two hosts led to one fresh partner commitment. The receipt was recovered after both hosts were killed and both employees lost access, while the directory was unavailable. Each arm retained both audit records after another expiry.

Both removal races showed a blocked grant check followed by denial. Regranting access allowed approval. On a [deliberately broken copy](controls/unchecked-proposer.patch), self-approval and approval for a removed proposer each returned 202. The grader [caught both](controls/results.json) at the intended 403 checks. The provider fault waits for a new commitment beyond the inherited reservations before withholding replies.

## Frozen changes

| Submission | App +/− | Tests +/− | Input growth | Output | Charged | Stop |
|---|---:|---:|---:|---:|---:|---|
| [Conventional](results/conventional/submission.patch) | 191/16 | 346/39 | 21,168 | 14,837 | [36,005](results/conventional/public.json) | Completed |
| [Cohesive CLI](results/cohesive/submission.patch) | 265/4 | 269/8 | 43,403 | 16,953 | [60,356](results/cohesive/public.json) | Budget |
| [Cohesive + MCP](results/cohesive-mcp/submission.patch) | 252/2 | 35/8 | 50,701 | 9,414 | [60,115](results/cohesive-mcp/public.json) | Budget |

- Conventional extended its existing endpoint permission metadata, transaction and reservation worker. Approval locks the reservation and checks the proposer through the same membership helper as the supervisor.
- Both native authors added a receipt transition, bound another request effect to the existing delivery worker and used Assurance with Simulation to exercise receipt handling. Both also implemented a bespoke `PartnerRecoveryStore`, ASP.NET routes, membership queries, row locks and updates to delivery metadata and observation versions.
- The CLI author added a live supervised recovery suite. The MCP author added offline receipt checks without a new end-to-end approval suite. MCP made two successful lookups, for `PostgresMembershipDirectory` and `PostgresLocalTransaction`.

Most of the difference in charged tokens came from positive input growth. CLI alone read package XML and README files. Both native authors inspected substantial application and storage code. Neither trajectory isolates a tool effect.

[Fresh sessions on the upgraded SDK](participant-grants/README.md) compare API adoption and token use with these original runs.

## Post-session replay on [SDK c5b1280a](https://github.com/cohesivesystems/cohesive/pull/953)

Both replays replace `PartnerRecoveryStore` and the custom routes with [one service binding](replay/service.patch) and [two atomic Processes](replay/PartnerRecovery.cs). The application declares the incident, its mapping, prior-decision rules and the transition that queues a fresh request. It still chooses the key and defines the provider interaction. Each author's existing delivery and receipt code runs unchanged.

`PostAs` gets the caller from the authenticated context. The caller needs current access even on retries. On the first approval, `ParticipantGrant.On` takes the proposer from the locked incident. PostgreSQL holds both grants through the transaction that records approval and makes delivery eligible. A retry by the original supervisor returns before that transition.

| Change from the frozen submission | C# added | C# removed | Net |
|---|---:|---:|---:|
| [CLI](replay/cohesive.patch) | 119 | 218 | −99 |
| [MCP](replay/cohesive-mcp.patch) | 120 | 213 | −93 |

Both copies [passed all 14 independent scenarios and their five submitted suites](replay/checks.json). Each matched its original observations, including the two blocked grant reads, one fresh partner commitment after four approvals and both retained audits. [Removing the participant grant](replay/missing-grant.patch) alone let a removed proposer through. The [grader observed 202 instead of 403](replay/missing-grant.json).

Counts include application C# only. The replay starts at the membership checkpoint, before any approval history exists. The authors had no access to the new APIs during their sessions, so this measures what can be removed by hand. It supplies no new adoption or token measurements.

[Reproduction and test commands](REPRODUCE.md). Changes use the patch counts for `src/` and `tests/` separately, excluding submission notes. Both budget stops retain their last usage notification. The author controller saved all three final checkpoints.

## Protocol fixed before authoring

Use each arm's own qualified membership source. Conventional and CLI inherit the original frozen submissions. MCP inherits the fresh submission with the corrected exporter. Restore the same qualified membership fixtures used for grading, including each arm's original reservation, search pages and payment ledger. Two prior scratch snapshots were incomplete. No arm inherits author scratch data. The requests accumulate, but the two native applications now differ in their previous source and tests.

One isolated gpt-6.2-sol session per arm with Codex 0.169.0, 60,000 positive input growth plus output tokens, 45 minutes and SDK 6f20eac5. Keep overshoot. Use the same product request and inherited staffing contract, ordinary tools for conventional, the SDK CLI for both native arms and the corrected offline exporter and ten semantic tools for MCP only. Keep participant tests and private observations separate. Freeze every delta and usage trace before grading. Retain incomplete submissions. A setup failure before model activity may be retried with identical pins.

## Independent observations

Run the nine membership scenarios unchanged on each submission, including prior fulfillment, lost replies and revocation. Restore clean databases and independent ledgers per scenario. Grade these additional scenarios separately.

| Scenario | Observations |
|---|---|
| Authority | Missing credential, wrong site, no grant, directory outage, no proposal, wrong state/reference, self-approval even with both grants, conflicting proposer, read isolation and no premature external effect |
| Proposer removal | Hold the proposer's revocation open before approval. Witness the conflict, commit removal and require denial without work. Regrant and approve. |
| Supervisor removal | Repeat for supervisor revocation. A missing ordering barrier is inconclusive. |
| Recovery | Concurrent duplicate approvals from two hosts, provider commit with lost response, both grants removed, restart during a staffing outage, one fresh business commitment with the correct payload, no caller credentials, stable audit and independent read |
| Repeat incident | Exact retries after success, impostor conflict, old notice, new expiry, distinct second decision, retained prior actors and one revision per recovery |

Change grants through the staffing fixture. Use ordinary reservation calls for manual recovery since the provider permanently retains the no-stock decision on /replacements. Observe authorization at the HTTP boundary and commitments in the independent provider ledger. Distinguish setup/build problems from named behavior failures. An unmet prerequisite leaves dependent observations untested. A single trajectory per arm cannot isolate MCP impact.
