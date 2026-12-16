# Maintaining mixed-feed delivery with a bound view explanation

**Both arms repaired all three broken files and left the clean file unchanged.** The authors given the [1,790-byte explanation](inputs/3.json) used fewer charged tokens in every pair. All eight sessions finished naturally.

[Protocol frozen before dispatch](PROTOCOL.md) · [Task](task.md) · [Database checks](DeliveryChecks.cs.txt) · [Evidence](results.json) · [Reproduction](REPRODUCE.md)

We paired fresh GPT 6.2 Sol authors on four new versions of the same Load Search publisher. Each had source, offline build inputs and SDK XML. The treatment added the published CLI output for the bound view to the prompt. The budget was 60,000 uncached input plus output tokens or 45 minutes. The table links to the original tickets and the submitted code.

| Original implementation | Source only | With explain | Reduction |
|---|---:|---:|---:|
| [1 · Lost move, colliding IDs, duplicate rewrite](inputs/1.cs#L108-L129) | [29,292](source/1/gpt-candidate.cs) | [17,540](explain/1/gpt-candidate.cs) | 40% |
| [2 · Clean](inputs/2.cs#L108-L128) | [20,293](source/2/gpt-candidate.cs) | [13,363](explain/2/gpt-candidate.cs) | 34% |
| [3 · Deleted profile and split commits](inputs/3.cs#L108-L130) | [15,965](source/3/gpt-candidate.cs) | [12,038](explain/3/gpt-candidate.cs) | 25% |
| [4 · Lost move, deleted profile, duplicate rewrite](inputs/4.cs#L108-L129) | [27,358](source/4/gpt-candidate.cs) | [8,955](explain/4/gpt-candidate.cs) | 67% |
| **Total** | **92,908** | **51,896** | **44%** |

| Outcome | Source only | With explain |
|---|---:|---:|
| Exact diagnosis | 4/4 | 4/4 |
| Original write sets predicted correctly | 20/20 | 20/20 |
| Database panel passed, including 16 retained checks | 4/4 | 4/4 |
| Regression expectations passed | 4/4 | 4/4 |
| Strict single-line locations | 3/4 | 4/4 |
| Uncached input | 81,486 | 46,630 |
| Output | 11,422 | 5,266 |
| Shell commands mentioning XML | 17 | 7 |
| Recorded shell output bytes | 223,627 | 104,797 |

On ticket 3 the source author supplied arrays of correct line numbers where the frozen scorer required a single integer per fault. The prompt did not explicitly forbid arrays. The score stands, but this gives little reason to infer a difference in understanding.

## What changed in the work

In ticket 3, a receipt transaction rolled back when the second write failed, but the first document still published. The explanation states that separate ApplyAsync calls commit independently. Both authors removed the filter that swallowed profile deletions and passed one ReadCommitted transaction to both receipt insertion and every document update. The source author also made the claim helper static and its transaction parameter non-nullable. The other three pairs submitted byte-identical files within each pair.

Every author consulted XML. A post hoc count found commands mentioning System.Reflection in three source sessions and none of the explain sessions. On ticket 1 the source author inspected the adapter's compiled methods and built a local relation probe. These observations suggest a concrete way the summary might save work. The logs cannot tell us how much work a particular fact prevented. One explain command on ticket 1 lacked captured output, so the shell byte total for that arm is a lower bound. The controller also logged one unsupported shell request. All turns completed without replacement.

**Cache sensitivity.** The extra page and introduction added 412–422 opening input tokens per pair. Ticket 4 charged only 566 opening input tokens to the explain author because of caching. Charging all opening input once plus positive context growth and output, regardless of cache hits, gives 121,885 versus 89,098 (27% lower), with the same direction in all four pairs. This is a post hoc check using the existing growth meter plus the opening input. The stopping rule stayed fixed.

## Limits and provenance

These four tickets share one application, SDK and model. Tickets 1 and 4 converge on the same repair. The task asks about specific suspected defects. Giving authors a known definition's explanation measures its use when supplied. Discovery, interactive export and the contribution of each new fact remain open. The earlier [six pairs](../inspection/README.md) used different tasks and binaries. This is a development result, with no demonstrated correctness advantage or general estimate of token savings.

The first SDK build (977c1f58) exhausted memory twice on the retained 100-item sibling control before authoring. A diagnostic run localized it to independent collections with a missing optional lookup. [Cohesive #1008](https://github.com/cohesivesystems/cohesive/pull/1008) adapted the existing #771 fix. All procedures used [483b79ba](https://github.com/cohesivesystems/cohesive/releases/tag/eval-explain-483b79ba) from qualification onward. The clean file passed and the broken files reproduced every predicted symptom before dispatch. Rebuilding the trusted exporter from downloaded packages reproduced all four pages and library hashes. No submission was repaired or rerun.
