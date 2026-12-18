# Does seeing the relation help with repair?

**The two conditions tied on correctness.** Both found every fault, left both clean files alone and passed every database replay. All six readers given `explain` opened both continuation pages. All twelve readers still consulted SDK XML and wrote commands mentioning reflection.

[Protocol frozen before dispatch](PROTOCOL.md) · [Task](../blind/task.md) · [Answers and grades](results.json) · [Reproduce](REPRODUCE.md)

We paired fresh GPT 6.2 Sol sessions on each of six archived Load Search inputs. Source-only readers had the code, local build inputs and SDK XML. The other readers also received the first page of `cohesive explain LoadSearch` in the prompt, with the remaining pages mounted read-only. Both had 45 minutes or 60,000 uncached input plus output tokens. The intervention measures exposure to a known definition. Discovery and re-export were outside this comparison.

| Outcome | Source only | With explain |
|---|---:|---:|
| Exact diagnosis | 6/6 | 6/6 |
| Correct predictions | 24/24 | 24/24 |
| Faulty files repaired | 4/4 | 4/4 |
| Clean files unchanged | 2/2 | 2/2 |
| Passed all 16 PostgreSQL and MongoDB checks | 6/6 | 6/6 |
| Exact diagnosis with strict line locations | 4/6 | 4/6 |
| Submitted assertions passed | 6/6 | 6/6 |
| Isolated faults detected by submitted assertions | 17/24 | 17/24 |

On both ordering faults, both readers cited the Stops collection declaration, two lines above the scored Sequence field. They predicted the original ID order and restored sequence ordering. The strict location scores stand. See the [v3](../blind/inputs/3/parent.cs#L57-L60) and [v4](../blind/inputs/3/candidate.cs#L71-L74) inputs.

## Where the effort went

Charged tokens by input. Each count links to the submitted source. The v3 and v4 layouts are the parent and candidate from the original study.

| Input | Confirmed faults | Source only | With explain | Difference |
|---|---|---:|---:|---:|
| v3 · 1 | Move, rollback | [25,963](source/1/gpt-parent.cs) | [23,135](explain/1/gpt-parent.cs) | −2,828 |
| v3 · 2 | Clean | [22,509](source/2/gpt-parent.cs) | [40,691](explain/2/gpt-parent.cs) | +18,182 |
| v3 · 3 | Order, arrival | [47,673](source/3/gpt-parent.cs) | [31,561](explain/3/gpt-parent.cs) | −16,112 |
| v4 · 1 | Clean | [34,653](source/1/gpt-candidate.cs) | [60,156](explain/1/gpt-candidate.cs) | +25,503 |
| v4 · 2 | Arrival, move | [19,105](source/2/gpt-candidate.cs) | [21,694](explain/2/gpt-candidate.cs) | +2,589 |
| v4 · 3 | Order, rollback | [33,547](source/3/gpt-candidate.cs) | [30,560](explain/3/gpt-candidate.cs) | −2,987 |
| **Total** | | **183,450** | **207,797** | **+24,347** |

Three pairs went each way. The median paired change was −120 tokens rounded. The total was 13.3% higher with the explanation. The two clean files added 43,685 tokens together, while the four faulty files used 19,338 fewer. On the clean v4 input, a scratch reflection probe failed to load dependencies, producing a 107,098-byte shell response. That reader reached the budget with a valid answer and unchanged source. We kept the first reported overage of 156 tokens. Shell bytes do not translate directly to billed tokens.

## What the reader could verify

The [first page](pages/3-parent/0.json) exposed ID-only stop order directly. On every fixture the next two pages contained [four traversals identified by hash](pages/3-parent/14.json) and 14 [unresolved references](pages/3-parent/26.json) in total. They could not explain whether a missing facility remained a dependency, which owners a move refreshed or whether a delivery committed atomically. The snapshot contains only the relation. The [handwritten wrapper](../blind/inputs/3/candidate.cs#L88-L97) can split a single delivery into two writes.

We counted exact continuation JSON in shell output. Commands mentioning XML totaled 30 versus 24, and all readers issued commands mentioning `System.Reflection`. Three per condition mentioned `GetILAsByteArray`. These last two indicators were added after inspecting the transcripts and do not show whether each probe succeeded. One source-only and two treatment shell results had no recorded output.

**Next test.** Give readers a short, source-linked account of dependency keys, before/after owner resolution and the adapter's commit boundary. Mark wrapper behavior as unknown where the export ends. Use unseen cases where readers must discriminate between similar implementations. One pair per known file and perfect repair scores leave little room to detect an improvement here.
