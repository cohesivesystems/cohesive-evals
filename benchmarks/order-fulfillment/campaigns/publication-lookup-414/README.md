# Compact publication lookup replay

[Eval #414](https://github.com/cohesivesystems/cohesive-evals/issues/414) · [SDK #1118](https://github.com/cohesivesystems/cohesive/issues/1118) · [Publication tests #1119](https://github.com/cohesivesystems/cohesive/issues/1119) · [Per-session results](results.csv)

## Findings

Ten [#410 archives](../publication-entry-410) contain 176 named CLI or MCP lookup requests. After deduplication within each session there are 131 symbol requests. All three variants fetch every page of these symbols at ten hits per page on the identical verified 46d29bd2 package tree. The measured call counts are normalized replays. Original authors sometimes stopped early, paged six hits at a time, repeated a query or asked for invalid limits.

| Strategy | CLI responses | JSON bytes | Byte reduction |
|---|---:|---:|---:|
| Single exact lookup | 194 | 502,102 | — |
| Compact, only names first seen in the same tool action | 82 | 235,028 | 53.2% |
| Compact, session-wide groups in first-seen order | 38 | 218,920 | 56.4% |

The same-action variant requires no advance knowledge of later requests. The session-wide variant assumes perfect foreknowledge. MCP actions each contain one name, so the MCP-only author saw no call saving under same-action grouping. Both variants preserved 1,174 hits and 15 zero-hit results across these sessions. The replay checks package, version, namespace, optional status, signature multiplicity, guidance, total hits and continuation offsets. Compact lookup omits per-item summaries and related suggestions. Use single lookup for those. The byte reduction includes these omissions, grouping and shared guidance.

Metrics measure UTF-8 JSON without terminal whitespace, using CLI serialization even for symbols originating from MCP. They exclude transport envelopes and prompts. Identical invocations are memoized and charged at their response size on every occurrence. No author, token, latency or pass-rate improvement can be inferred from this replay.

## Reproduction

Build [SDK 2c9eb077](https://github.com/cohesivesystems/cohesive/commit/2c9eb07783ef44075dd453e6524c45598d8d5365) with dotnet publish src/Cohesive.Sdk.Cli -c Release. Use the #410 Python paths, Python 3.13 and the private archive root containing standard and guided. The baseline CLI is the archived standard tool. The candidate CLI uses the same locked package metadata. The script extracts names only and never executes archived shell commands.

```sh
python3.13 replay.py "$ROOT" "$PUBLISHED/Cohesive.Sdk.Cli.dll" > replay.csv
cmp results.csv replay.csv
```

## Publication test control

The [source template](https://github.com/cohesivesystems/cohesive/tree/2c9eb077/eng/templates/publication-test) was installed in a network-disabled .NET 10 SDK container. A disposable copy of the #410 application used a private rebuild of the Elastic adapter with the starter package version to preserve its dependency graph. The generated console project referenced the existing web application, restored from its offline feed and ran successfully through a loopback write, forced collector failure, retry and typed delivery assertion. The archived feed and grades were untouched. This smoke test exercises the fixture. Replace the sender with the real application and an edit for end-to-end coverage.
