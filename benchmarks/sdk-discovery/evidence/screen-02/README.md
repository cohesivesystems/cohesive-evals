# Codex discovery screen 02

[Tracking #262](https://github.com/cohesivesystems/cohesive-evals/issues/262) ·
[Trial evidence](trials.csv) · [Inputs and controls](../../README.md#second-screen)

All 54 attempts passed independent checks. Three repetitions per task and
exposure give exploratory estimates. Charged tokens exclude cached reads.
The medians include one budget stop in baseline. No submission added test LOC.

| Exposure | Native | Median charged | Median gross | Median LOC | Total charged |
|---|---:|---:|---:|---:|---:|
| Historical Markdown | 13/18 | 31,914.5 | 555,230 | 35 | 558,497 |
| Updated guides | 16/18 | 25,858.5 | 439,763 | 33.5 | 476,234 |
| Guides + CLI/MCP | 15/18 | 18,351 | 241,522 | 31.5 | 408,194 |

Against the same task and repeat with historical Markdown, guides used fewer
charged tokens in 10/18 pairs and the combined treatment in 11/18. Median
paired savings were 2,093.5 and 5,297.5. Both median paired LOC changes were
zero. The combined condition recorded four completed lookup calls and three
completed learn calls. With so few calls, the observed differences cannot
be assigned to one tool.

## Source review

A single reviewer assessed the behavior-producing code by task and source
digest without the exposure labels. Identical code was credited consistently.
No review is pending. This is a judgment under the [rubric](../../README.md#scoring).
The measured behavior is narrower than the intended design.

- Access passed 9/9 but only guides repeat 2 delegated final admission to
  IdentityServiceInvocationAuthorization. It prefiltered permissions and relied
  on the SDK for identity, tenant and expiry. The other eight checked grants
  themselves. Under a stricter rule excluding prefilters, guides would score 15/18.
- Dispatch baseline repeats 1 and 2 mapped the nested relation but ordered
  visits in LINQ after materialization. The rubric requires the relation to
  produce the ordering. The other seven passed that requirement.
- Reservation, verification, placement and recovery earned 36/36 native passes.

The 44 native passes compare with 45 in the prior Codex screen. There is little
evidence here of a broad adoption gain. Application work has a different cost
profile. See the [separate fulfillment comparison](../../../order-fulfillment/campaigns/transfer-02/README.md).
