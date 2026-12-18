# Approval replay with an SDK-derived retry interval

Both [#315 submissions](../README.md) combined a two-second request timeout with a 1.25-second retry interval and cap. This replay checks [Cohesive #985](https://github.com/cohesivesystems/cohesive/pull/985) against copies of their frozen trees. It measures whether the same implementations can run with the requested timeout. No new author session ran.

## Registration and recovery

- **Keep both explicit limits.** Both copies built. [Registration rejected each conflict](controls.json), naming the 1.25-second interval, the required 2.25 seconds and both overrides to remove.
- **Keep the two-second timeout only.** The [CLI patch](cohesive.patch) and [MCP patch](cohesive-mcp.patch) each delete two lines. The first retry becomes eligible after 2.25 seconds, and the default backoff applies on later claims. The five-second recovery deadline, test code, fixtures and original grades stay unchanged.

Each arm passed **14/14 independent checks** and **3/3 author suites**. Four concurrent approvals across two hosts yielded one new commitment per arm. Each worker recovered the lost reply during a directory outage. Both audit records survived a second incident. One POST was observed in each arm. Transport can retry.

[Results](checks.json) record differences from #315’s timeout controls, using their separately recorded reservation repeats for that comparison. The CLI deadline miss on the initial #315 control run remains in [its original evidence](../cohesive/timeout.json). This replay does not establish a reduction in timeout frequency.

The original CLI and MCP authors both tried to pass an eligibility predicate to `outstanding`. Their frozen code had already removed it. The SDK tests separately cover the new diagnostic, which points to `Requires` for predicates and reserves `outstanding` for a stored Boolean flag.

## Reproduce

Use [the #315 setup](../README.md#reproduce) through reconstruction of both frozen submissions in `$run`. The replay checks the original tree hashes, [release pins](sdk.json), registration diagnostics and resulting source trees. The original setup failures remain in the parent directory.

```sh
set -e
scratch=$(mktemp -d)
copy="$scratch/derived"
gh release download eval-delivery-timing-1a401cce -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$u/replay_approval.py" "$run" "$scratch/feed" "$copy" --timing
for arm in cohesive cohesive-mcp; do
  python3.13 "$u/verify_approval.py" "$copy/submitted/$arm" \
    "$copy/stage/evidence/$arm" "$copy/grades/$arm"
  for suite in offline membership; do
    python3.13 "$v/author_tests.py" "$copy" "$arm" --suite "$suite"
  done
  python3.13 "$v/author_tests.py" "$copy" "$arm" --suite supervised --approval-database orders_approval_verify
done
```

To check the guidance, compare CLI `snippet` with MCP `learn(example: …)` for `RetryAfter`, `RequestTimeout`, `MaximumRetryDelay` and `outstanding`. The four published snippets matched. The CLI and MCP `lookup` summaries also matched for the three timing properties on `PostgresDeliveryOptions` and the `RequestEffect` method.
