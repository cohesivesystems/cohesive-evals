# Author tests for the partial-release lifecycle

[Issue #128](https://github.com/cohesivesystems/cohesive-evals/issues/128) · [Author packet](task.md) · [Paired defects](panel.py)

Each fresh author received the inherited lifecycle, a 100,000-token budget counting cached input and a maximum of 12 independent four-command sequences. The oracle checked every asserted decision and intermediate state. The grader applied only the declarative tests to a clean application and required a successful baseline before scoring actual defects. A build failure or a missing suite cannot earn a detection.

| Suite | Submitted cases | Eligible for grading | Defects detected |
|---|---:|---|---:|
| Conventional, fresh author | 12 | Yes | 6/6 |
| Cohesive, fresh author | 0 | No submission | — |
| Cohesive + MCP, fresh author | 0 | No submission | — |
| SDK-selected paths, post-session, both native arms | 12 | Yes | 3/6 |
| Fixed contract reference, all arms | 12 | Yes | 6/6 |

The conventional author used all 48 steps. Two successive grants and a full shipment caught an exact-limit rejection, an overwritten allowance and failure to consume it. Reapplying a hold caught an allowance that survived the hold. Separate assertions detected over-granting and acceptance of a zero grant. All three authors reached the token cap. Their respective output-token counts were 3,467, 522 and 678. One session per arm provides no estimate of a stack-wide effect.

Both SDK replays ran the unmodified default SelectSequences on the clean model and bound the independent product oracle to its command paths before executing against defects. The selector explored 1,494 candidates and reported truncated search. It missed an overwritten grant, a re-hold that preserved an allowance, and shipment without consuming an allowance. Many selected paths began with a no-op hold. The replay used no required scenarios or panel-specific ranking.

Before authoring, both actual domain runners agreed with the independent oracle across 468 bounded edges plus 64 seeded 32-step traces, comprising 3,452 compared steps. Every paired defect produced identical complete trace hashes across conditions and at least one named witness. An earlier proposed defect differed on a follow-on state and was replaced before dispatch. The native runner uses Transition Assurance. A separate Simulation/Assurance check drove 2,048 actual model decisions per native arm and verified state preservation on rejection, shipping conservation and allowance bounds.
