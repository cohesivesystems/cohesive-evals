# SDK adoption rubric

Score a **new responsibility on its active path**, once per task and submission. An import, lookup, unused declaration or unchanged starter registration earns no credit. Trace the route or worker through its binding to the actual decision, write or test. Record a source location and a reason for each decision. These labels measure delegation to the SDK. A custom implementation can be correct and idiomatic.

| Label | Evidence required |
|---|---|
| Native | The SDK owns the responsibility end to end. App policy, mappings and projections are expected. |
| Mixed | The SDK owns part, but application code independently implements a material part of the same responsibility. Name the split. |
| Custom | The app or another library implements the responsibility despite an available SDK path. |
| Missing | No implemented path exists for the required behavior. |
| Unverified | The path is present but build, setup or evidence prevents determining whether the SDK actually runs it. Record intent separately. |
| Unavailable | The pinned SDK cannot represent the requirement. Cite a reproducible capability gap. Exclude from available opportunities and report it. |

Keep the profile, including missing and unverified rows. Report native count over available opportunities without weighting or a combined quality score. Independent checks, submitted tests and setup failures stay separate. A behavioral failure flags the affected responsibility even if delegated. Treat SDK use as demonstrated for the task only when the independent panel passes. A model cutoff is a stop reason. Grade the source left at the cutoff. A provider error is an interrupted trial.

## Calibration on existing work

| Example | Application of the rubric |
|---|---|
| [Approval](../participant-grants/README.md) | The CLI implementation's direct routes and grant-lock SQL are custom. The MCP submission delegates caller binding and the proposer check. Sharing a starter worker does not credit new commands. |
| [Settlement](../../driver/evidence/settlement-06/README.md) | The MCP author uses native delivery for both effects, custom SQL for capture admission and a transition within refund admission. Score those separately. |
| [Publication](../../dispatch-view/README.md) | No reachable implementation in the two original native submissions. Score missing. The later wired projection worker belongs to a separate reference. |
| [Durability](../../../durability/pilot/README.md) | Native accepted-process binding in the guided replacement demonstrates capability. Exclude that replacement from autonomous adoption counts. |
| [Timing trial](../participant-grants/compact/guard-trial/README.md) | The authored requests indicate intent. Registration stopped both apps. Mark affected paths unverified and give no credit for later patched replays. |

## Frozen approval panel

Use one fresh session per runner on [#323's CLI input](../participant-grants/compact/timing-trial/README.md), with the same product request, starter comments, locked SDK, command-line discovery, database and services. No semantic MCP, rubric, reference changes or grading feedback in the workspace. The participant shell is transport only. The shared budget is 60,000 output plus positive input growth, or 45 minutes. Compare controllers as well as models. Provider tokenizers, editing tools and cutoff behavior differ.

| ID | New responsibility | Native evidence or equivalent |
|---|---|---|
| API | Proposal, approval and incident read | Service routes bind the commands and protected read, including response mapping. |
| Actor | Trusted caller and current caller permission | Both commands receive the authenticated actor from SDK binding and require current authority, including on retries. |
| Grant | Proposer authority at first approval | The SDK rechecks the persisted participant's current grant in the approval transaction. |
| Domain | Incident and reservation decisions | Entity transitions own the new state changes and guard invalid changes. Process orchestration may handle replay. |
| Atomic | Durable admission | An SDK transaction covers the incident decision and reservation intent together. |
| Storage | New incident persistence and query | Mapped repositories own reads and writes. Schema migration SQL alone does not count against this. |
| Delivery | Recovery intent through receipt | A declared effect drives keyed delivery, recovery and the completion transition. Registering the existing worker alone is insufficient. |
| Tests | Executable verification of the new rules | Assurance or Simulation exercises new behavior with meaningful assertions. Other regression tests are complementary. |

Review the seven production rows and the test row separately. Run all 14 [independent scenarios](../verify_approval.py) on each reconstructed tree. Also run the submitted offline suite, inherited live membership suite and new approval coverage when present. Preserve all initial outcomes. Resolve uncertain labels against code and execution evidence, and record disagreements or limits. One session per model is exploratory.
