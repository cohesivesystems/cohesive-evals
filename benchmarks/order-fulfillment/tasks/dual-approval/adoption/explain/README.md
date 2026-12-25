# Can a reader see the rule in 2 KB?

[Strategy #327](https://github.com/cohesivesystems/cohesive-evals/issues/327) · [SDK #1003](https://github.com/cohesivesystems/cohesive/pull/1003) · [Evidence](evidence.json)

All ten questions about exported declarations were answerable from the first page for the supplied ID. The largest answer used 1,983 bytes. A second run produced identical evidence. Byte counts include CLI JSON and its newline. Finding an ID, JSON-RPC framing and any source reads cost extra.

| Export and question | First page | Observed answer |
|---|---:|---|
| Load Search v3 and v4, trials 1–2 | 1,928 B each | Order stops by sequence, then ordinal ID. |
| Load Search v3 and v4, trial 3 | 1,904 B each | Order by ordinal ID alone. Mapping Sequence does not sort by it. |
| Partner service | 1,179 B | The approval grant is `fulfillment.approve`. Reviews require `fulfillment.read`. The reviews query itself is absent. |
| Approval process | 1,983 B | ReadCommitted, two transitions and a direct edge from proposer equality to Forbidden. |
| Recovery transition | 742 B | NeedsReview and an empty recovery key are required. Store the supplied key. |
| Recovery interaction | 635 B | Reconcile ambiguity, reuse prior disposition and retain evidence for one day. |

Following every continuation took two additional calls per relation and one for the approval process. Editing one declared source in a scratch copy marked the answer stale and identified that file. The grader also rejects a disconnected refusal, missing facts, oversized pages and a silently changed input.

## Scope

The [Load Search archive](../../../../../../relations/sequence/materialized-view/twelve/authors/blind/README.md) and [approval submission](../gpt/public.json) were known during development. This is a regression check. The exporter exposes the existing private relation in a scratch assembly and uses the frozen approval exporter for the later application. The application SDK stays at `1a401cce`. Only the reader uses `8975fb98`. Expectations come from reviewing the authored declarations. Python reads CLI replies and never interprets the exported IR.

The reader cannot establish whether a handwritten event filter skips work, whether a worker is installed or how an absent query runs. It has incomplete reference coverage for these snapshots. These checks measure answer availability for known IDs. A separate comparison against source-only authors is needed to measure discovery, unnecessary edits and repairs.

## Reproduce

Follow [approval reconstruction](../REPRODUCE.md#regrade-without-provider-access) through the GPT submission. Use the original exporter template, Docker SDK image and local NuGet cache including MongoDB.Driver 3.5.2. Run from the repository root.

```sh
export PYTHONPATH="$PWD:$PWD/$f/driver:$PWD/$f/mcp:$PWD/$u:$PYTHONPATH"
gh release download eval-explain-8975fb98 -R cohesivesystems/cohesive -D "$scratch/reader"
python3.13 "$m/explain/qualify.py" "$scratch/reader" "$scratch/base/template" \
  "$scratch/gpt/submitted/cohesive" "$scratch/answers.json"
cmp "$m/explain/evidence.json" "$scratch/answers.json"
python3.13 -m unittest discover -s "$u" -p test_explain.py
```

A missing dependency, build or exporter failure stops setup. Incorrect facts or pagination fail assertions. The report is written only after all checks pass.

[Next maintenance task](commitment-pause/README.md) · Pause new partner commitments while finishing previously accepted work.
