# Integrated SDK three-arm rehearsal

All six fresh sessions completed within 60,000 growth tokens and 45 minutes. Every frozen submission passed the independent and author-supplied checks on clean restores. The table compares the growth charge with [#153](../growth-01/README.md). The [audit report](report.json) includes full usage, tool counts, elapsed time and evidence hashes.

| Task | Condition | #153 | Integrated SDK trial | Change | Seconds | Shell / MCP calls |
|---|---|---:|---:|---:|---:|---:|
| Cancellation | Conventional | 28,861 | 25,218 | −13% | 273 | 12 / 0 |
| Cancellation | Cohesive | 46,192 | 35,061 | −24% | 313 | 24 / 0 |
| Cancellation | Cohesive + MCP | 59,128 | 57,513 | −3% | 334 | 28 / 6 |
| Ranked picking | Conventional | 19,543 | 18,042 | −8% | 153 | 11 / 0 |
| Ranked picking | Cohesive | 20,019 | 26,061 | +30% | 174 | 14 / 0 |
| Ranked picking | Cohesive + MCP | 25,534 | 30,744 | +20% | 150 | 14 / 4 |

## What the checks established

- Each cancellation submission passed 310 observations across five schedules, 18 eligibility checks and the injected commit failure. For the unpacked order with one reservation, cancellation returned 409 and left state unchanged. The balance read returned 200 with status `Submitted`, zero shipped, zero cancelled and two outstanding. The [revised request](remainder-task.md) makes this distinction explicit. The same assertions were used for #153.
- Each picking submission passed 14 complete-page checks and the carried-ledger check on 120 orders, then passed all 310 retained cancellation observations. Each of the six submissions passed 3,452 inherited offline comparisons and its own documented suite.
- Conventional and Cohesive cancellation both locked the order and wrote the stock credit in a PostgreSQL transaction. The MCP submission also evaluated its declared cancellation decision with `OfflineTransition.Prepare` before issuing the updates. Both Cohesive authors still wrote the transaction in Npgsql. [Conventional](remainder/conventional/submission.patch) · [Cohesive](remainder/cohesive/submission.patch) · [Cohesive + MCP](remainder/cohesive-mcp/submission.patch)
- The conventional and Cohesive picking submissions used inline SQL. The MCP submission used a regular PostgreSQL view. All three sorted the eligible rows in .NET with ordinal order-ID comparison before taking 50. Neither Cohesive submission used the SDK's grouped relation API for this task. [Conventional](ranked/conventional/submission.patch) · [Cohesive](ranked/cohesive/submission.patch) · [Cohesive + MCP](ranked/cohesive-mcp/submission.patch)

## Interpretation

Cancellation used fewer tokens in all three conditions. Cohesive alone had the largest decrease. The MCP cancellation turn had 2,487 tokens left. Ranked picking used more tokens in both Cohesive conditions. Both time and correctness stayed within the original limits. With one author per cell, a clarified cancellation request and SDK changes between trials, these differences cannot establish an SDK effect.

The model was gpt-6.2-sol with Codex CLI 0.169.0. Growth counts all output and positive input growth over the previous input plus output, with the opening input free. Conventional retained its original dependencies. Both Cohesive arms received the same packages, example and starting application. The MCP arm additionally received the integrated semantic server. Its exporter includes queries registered by the application. The ranked task packet remained byte-identical.

## Reproduce

The [SDK prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-c9dccdfb) contains the 27 packages and their manifest. Starting sources, database hashes, package hashes, image, execution server and task hashes are in [inputs.json](inputs.json). The input pin was committed at `0ca2838`.

Follow the [#153 recipe](../growth-01/README.md#reproduce) with tag `eval-sdk-c9dccdfb`, run `growth.py --integrated prepare`, and compare the resulting `inputs.json` with this directory. Use `--growth-budget` for all six turns. The integrated MCP server provides the original nine tools. A preflight that expected the experimental tenth tool exited before inference. The three cancellation turns overlapped, with the MCP turn starting about a minute later. Ranked picking starts from its own qualified database.

For offline evidence verification, from the repository root run

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" --integrated report /tmp/growth-05.json
cmp /tmp/growth-05.json "$d/evidence/growth-05/report.json"
```

For live regrading, use the independent HTTP grader, clean-database controls and submitted-test instructions from the [#153 reproduction](../growth-01/README.md#reproduce), with this directory's patches, per-arm migration arguments and test-command records.
