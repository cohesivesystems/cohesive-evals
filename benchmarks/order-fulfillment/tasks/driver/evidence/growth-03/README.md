# Cancellation with compact MCP discovery

**The fresh session finished 1,430 tokens below the previous run (2.5%).**
Both requested 100 definitions and passed the same checks. [Report](report.json) · [Frozen patch](remainder/cohesive-mcp/submission.patch)

| Measure | Previous MCP | Compact MCP |
|---|---:|---:|
| Workspace response characters | 35,115 | 14,330 |
| Input growth at the following update | 13,542 | 4,988 |
| Input growth at all other updates | 28,083 | 34,679 |
| Output tokens | 14,870 | 15,398 |
| **Growth budget used** | **56,495** | **55,065** |
| Shell commands / MCP calls | 24 / 7 | 33 / 8 |
| Seconds | 349 | 374 |

The 8,554-token difference immediately after discovery was mostly offset by 6,596 more input tokens
elsewhere and 528 more output tokens. Updates can include other work. The [fixed-export comparison](../growth-02/README.md#post-session-workspace-comparison)
isolates response size. These two authors produced different models, so the fresh responses differ from that comparison.

Both sessions read all three guides. The new author used eight shell commands to build and query a temporary
reflection project, returning 20,380 characters including build errors ([trace](remainder/cohesive-mcp/events.jsonl.gz)
lines 29, 31, 34, 37, 39, 51, 53 and 55). It looked up transaction types, transition builders and rejection
enum members. A targeted SDK signature lookup is worth testing. One pair cannot establish a typical token saving.

The new author added an overflow-checked restock transition and validated it alongside the cancellation transition,
balance query and submission process. The previous author reused inventory Release. Both credit stock only on Applied.

The untouched patch reconstructed exactly. The [submitted suites](remainder/cohesive-mcp/submitted-tests.json)
passed on a clean restore, including Assurance, Simulation and PostgreSQL. Independent checks passed all 310
primary observations, 18 eligibility checks, injected commit failure with restart and duplicate retry, and
3,452 inherited lifecycle comparisons including 64 seeded fuzz sequences.

## Trial design

One fresh Cohesive + MCP turn, [pinned before dispatch](inputs.json) at `e28ca59`.
Use the [previous cancellation run](../growth-02/README.md) as the comparison.
The application and exporter use SDK `d819b591`. Only the development server moves to
[3c4931c8](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-3c4931c8).
The prompt, sources, dependency locks, initial database, model, CLI, author image and budget
match the prior dispatch byte for byte. The [launch check](launch-audit.json) matched all 53 mounted
server files to the package and compared container settings after normalizing mount paths.
The previous session ran alongside two other authors. This one ran alone.

## Reproduce

Audit the frozen dispatch, trace counters, stop, checks and evidence hashes without calling a model.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
python3.13 "$d/growth.py" compact-report /tmp/growth-03.json
cmp /tmp/growth-03.json "$d/evidence/growth-03/report.json"
```

For a fresh turn use the [growth-02 preparation](../growth-02/README.md#reproduce) through the inputs comparison.
Keep its `scratch` and `binary` paths. Extract the new tool separately so the author and exporter still use the original packages.

```sh
gh release download eval-sdk-3c4931c8 -R cohesivesystems/cohesive -D "$scratch/compact-feed"
python3.13 "$d/../mcp/mounts.py" "$scratch/compact" "$scratch/compact-feed"
root="$scratch/ready/remainder"
python3.13 "$d/author_session.py" cohesive-mcp "$root" "$binary" "$scratch/compact-run" \
  "$scratch/ready/tools/cohesive-mcp" "$scratch/compact/host-only/cohesive-mcp.json" \
  --stage "$root" --author-image "$(jq -r .image "$scratch/ready/inputs.json")" --growth-budget
```

Use the [same grading and supplementary controls](../growth-01/README.md#reproduce) on clean restores.
