# Cancellation with SDK signature lookup

**The author used the new tool without a prompt hint and skipped the scratch reflection project.**
The session finished 412 tokens below the cap. [Report](report.json) · [Frozen patch](remainder/cohesive-mcp/submission.patch)

| Measure | Compact MCP | With SDK lookup |
|---|---:|---:|
| Input growth | 39,667 | 40,285 |
| Output | 15,398 | 19,303 |
| **Total charged** | **55,065** | **59,588** |
| Shell commands / MCP calls | 33 / 8 | 30 / 18 |
| Seconds | 374 | 439 |

Output accounts for 3,905 of the 4,523 extra tokens. Input growth rose by 618. The author used nine scoped
checks across two model refreshes. Trace counters do not isolate the cost of each tool.

## What changed

- Four `sdk` calls returned 3,535 text characters in total. The author found `PostgresLocalTransition`,
  `PostgresQueryReader` and `PostgresPersistenceRegistration`. The transaction scope `PostgresLocalTransaction`
  has no public members in the index. Its empty result looks the same as an unknown type.
- Three shell commands still returned XML documentation for transactions, schema setup and transition choices
  ([trace](remainder/cohesive-mcp/events.jsonl.gz) lines 31, 34 and 36). No scratch reflection build appeared.
- A generated case exposed a mistaken test expectation for shipping after cancellation. The state and
  `NotShippable` outcome matched, but admission rejected the command before the domain body ran. The author
  corrected the test from `DomainRejected` to `AdmissionRejected` during the session (lines 73–82).

The patch reconstructed exactly. [Submitted tests](remainder/cohesive-mcp/submitted-tests.json) passed on a clean
restore, including Assurance, Simulation and PostgreSQL. Independent checks passed all 310 primary observations,
18 eligibility checks, forced commit failure with restart and duplicate retry, and 3,452 inherited lifecycle
comparisons with 64 seeded fuzz sequences. No post-session repairs.

## Trial design

One fresh Cohesive + MCP session compared with the [compact listing session](../growth-03/README.md).
The [pins](inputs.json) were committed at `eaf8c49` before dispatch. Both ran alone with identical prompts,
source, application SDK and exporter (`d819b591`), database, author image, model, CLI and growth budget.
The development server changed from `3c4931c8` to [20440c34](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-20440c34).
The agent could discover `sdk` through the tool list and server instructions. No extra task hint or repair turn.

The [launch audit](launch-audit.json) compared container options after normalizing mounts and verified all 65
server files against the published tool. The [admission check](admission.json) exercised five known SDK lookups
and checked the existing balance query separately from authoring. This comparison cannot isolate an average
treatment effect or tell us what this author would have done without the tool.

## Reproduce

Recompute the report using only archived evidence.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
python3.13 "$d/growth.py" sdk-report /tmp/growth-04.json
cmp /tmp/growth-04.json "$d/evidence/growth-04/report.json"
```

For a fresh turn, use the [same prepared tree and binary](../growth-02/README.md#reproduce) through the inputs
comparison. Keep the signature tool outside the participant's source and package feed.

```sh
gh release download eval-sdk-20440c34 -R cohesivesystems/cohesive -D "$scratch/sdk-feed"
python3.13 "$d/../mcp/mounts.py" "$scratch/sdk-tools" "$scratch/sdk-feed"
root="$scratch/ready/remainder"
python3.13 "$d/author_session.py" cohesive-mcp "$root" "$binary" "$scratch/sdk-run" \
  "$scratch/ready/tools/cohesive-mcp" "$scratch/sdk-tools/host-only/cohesive-mcp.json" \
  --stage "$root" --author-image "$(jq -r .image "$scratch/ready/inputs.json")" --sdk-lookup --growth-budget
```

Use the [same grading and supplementary controls](../growth-01/README.md#reproduce) on clean restores.
For admission, use the [previous query regression](../growth-02/README.md#reproduce) with the new tool
manifest as the base for refresh and pass `--sdk-query` in place of `--query`.
