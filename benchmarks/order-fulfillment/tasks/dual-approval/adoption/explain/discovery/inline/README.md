# Did the inline examples lead authors to use explain?

**No author ran the command in either set of eight sessions.** All four examples appeared in shell output in every new session by the seventh completed command, before the first application repair or final answer. Visibility in recorded output cannot tell us what an author noticed.

[Protocol](PROTOCOL.md) · [Task](../task.md) · [Pins](pins.json) · [Evidence](results.json) · [#334 baseline](../results.json)

The starter adds four comments beside the corresponding C# declarations. Every checkout gets the same examples, including the clean one.

```csharp
// Inspect operations and required grants with `cohesive explain partner`.
// Inspect branches and transaction requirements with `cohesive explain partner/approve-recovery`.
// Inspect guards and assignments with `cohesive explain partner-reservation/recover`.
// Inspect the retry policy with `cohesive explain partner-inventory/requests/recover`.
```

Removing the comments and restoring the prior development export reproduced all four #334 starter hashes. The 16 preflight calls returned the same facts as before. Their answers were kept outside author workspaces. The library pin (1a401cce), CLI (483b79ba), task, guide, GPT 6.2 Sol, order and per-session budget stayed fixed.

| Observed across eight sessions | [#334](../README.md) | Inline |
|---|---:|---:|
| Executed the CLI, received an explain answer or used one in a repair | 0 | 0 |
| Searched or read the raw development export | 3 | 5 |
| Exact diagnoses | 8 | 8 |
| Restored the clean application on a faulty checkout | 6/6 | 6/6 |
| Left a clean application unchanged | 2/2 | 2/2 |
| Completed shell commands | 145 | 137 |
| Uncached input | 242,908 | 264,349 |
| Output | 15,893 | 15,327 |
| Charged tokens | 258,801 | 279,676 |
| Median charge | 33,676.5 | 34,860.5 |
| Opening input + positive input growth + output | 325,734 | 347,036 |

The three planted defects failed the expected independent checks before dispatch. All eight submissions then matched the clean application byte for byte. That tree passed all 14 live scenarios once, including a lost reply across restart with one partner commit and a second incident with both audits preserved.

Both delivery authors searched the export directly, where neither did in #334. In slots 1-2 and 2-4, a search matched the single-line JSON and the shell recorded over 500,000 bytes for the enclosing command. That size includes other output and can exceed what reaches the model. Some readers also used the export to verify source hashes. A declaration summary may not substitute for those checks.

## Cost by ticket

Fresh authors occupy corresponding slots. Each cell shows #334 → inline charged tokens. All 16 sessions finished within 60,000 uncached input plus output tokens and 45 minutes each.

| Ticket | Block 1 | Block 2 | Total change |
|---|---:|---:|---:|
| Permission | 39,369 → 25,223 | 34,840 → 32,456 | −16,530 |
| Clean | 35,095 → 42,283 | 32,513 → 41,643 | +16,318 |
| Retry | 27,847 → 32,305 | 35,185 → 29,872 | −855 |
| Delivery | 27,516 → 37,265 | 26,436 → 38,629 | +21,942 |

Uncached input rose by 21,441 while output fell by 566. The total charge rose 8.1% and the cache-independent sensitivity measure rose 6.5%. Five of eight slots cost more. Timing and author variability limit attribution. The two delivery increases alone exceeded the net increase. One delivery author’s scratch test command was rejected because it included recursive cleanup. The author reran the test successfully without that cleanup and the full session was retained.

The examples reached the source-reading stage, but the repairs were all local. To test whether authors need a cross-file explanation, try a new change that requires tracing a decision through multiple declarations. Keep the command optional.

## Reproduce

Use the [parent setup](../README.md#reproduce) with a fresh scratch directory, the same pinned artifacts and the existing inline pins. Run the following in place of the parent study steps. The start step launches eight paid sessions. BASE is the private #334 archive. Omit the optional baseline argument to skip archive reconciliation and the historical growth replay.

```sh
for step in install prepare controls stage start replay; do
  python3.13 "$D/study.py" "$step" "${args[@]}" --inline || exit 1
done
python3.13 "$D/measure.py" "${args[@]}" --inline --baseline "$BASE"
python3.13 -m unittest test_approval_reader test_explain
```

Review candidate command indicators against completed commands, outputs and edits before publishing. The public records omit transcripts.
