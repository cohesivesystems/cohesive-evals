# Does a runnable SDK example change authoring cost?

[Issue #204](https://github.com/cohesivesystems/cohesive-evals/issues/204) follows the [30-session comparison](../matched-02#where-the-budget-went). The two models each received one fresh turn with package guides and one with those same guides plus a [runnable echo service](DURABLE-EXAMPLE/Program.cs).

## Results

Both authors with the example finished under budget and supplied submission notes. Both guide-only authors reached the token cutoff without notes. The example turns used **less uncached input, more output, more shell calls and more wall time**. Each cell has one observation. The differences include run-to-run variation and the guide-only submissions were cut short.

| Session | Charged | Uncached input | Output | Shell calls | Seconds | Recovery | Native | Suite |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| [Claude guides](guides-claude) | 102,360 | 86,738 | 15,622 | 22 | 132 | [Startup](guides-claude/grade.json) | [Unverified](guides-claude/native.json) | [Absent](guides-claude/tests.json) |
| [Claude with example](example-claude) | 98,239 | 73,869 | 24,370 | 41 | 1,362 | [11/11](example-claude/grade.json) | [Passed](example-claude/native.json) | [Passed](example-claude/tests.json) |
| [GPT guides](guides-gpt) | 100,279 | 82,951 | 17,328 | 49 | 469 | [11/11](guides-gpt/grade.json) | [Passed](guides-gpt/native.json) | [Passed](guides-gpt/tests.json) |
| [GPT with example](example-gpt) | 86,518 | 66,004 | 20,514 | 51 | 520 | [11/11](example-gpt/grade.json) | [Passed](example-gpt/native.json) | [Passed](example-gpt/tests.json) |

Claude used 12,869 fewer uncached input tokens and generated 8,748 more output tokens. Six shell calls returned 124, consistent with timeouts. The guide-only submission compiled but failed at startup before the first control. A [fresh replay](guides-claude-startup.json) of the original patch with the same database seed and a fresh scheduler confirmed the missing ASP.NET policy resolver. The [example submission](example-claude/submission.patch) retained identity authorization but omitted explicit operation requirements, as did echo. The fixed caller does not test cross-caller authorization. This run does not demonstrate that the example taught policy wiring.

GPT used 16,947 fewer uncached input tokens and generated 3,186 more output tokens. Both GPT submissions declared read and write requirements and configured ASP.NET authorization. They passed the same independent checks. Their own test suites differ.

### Observed shell output

| Session | Inspection bytes | Mixed bytes | Run bytes | All observed bytes | Calls missing lengths |
| --- | ---: | ---: | ---: | ---: | ---: |
| Claude guides | 107,556 | 945 | 35,413 | 151,746 | 0 |
| Claude with example | 73,144 | 16,302 | 2,272 | 103,304 | 0 |
| GPT guides | 60,265 | 88,439 | 54,241 | 257,172 | 1 |
| GPT with example | 38,727 | 31,740 | 46,908 | 164,222 | 2 |

Both example turns referenced the example directory. Each had one call classified as example. Neither trace proves that the author executed the sample. Inspection output fell for both providers. GPT also received less output on mixed commands. The data cannot isolate savings from reading SDK documentation, building or debugging because combined commands are common. Missing lengths are excluded from totals. The [machine-readable breakdown](sessions.json) includes all categories.

For the next comparison, add explicit read and write requirements and a policy resolver to the example, verify permitted and denied callers, then repeat paired turns with alternating launch order before changing the default.

## Method

The [matched driver](../../full-stack/driver/matched_durability.py) gave each author an independent writable copy, a fresh database and scheduler, the corrected core and retention adapter, and the evaluator-owned observer. Within each provider the dispatches match the earlier fixed-core fixture exactly except for two additional files in the example condition. There is no prompt directing authors to the example. Guide-only turns started first and the runs overlapped. Each had 45 minutes or 100,000 uncached input plus output tokens, with cutoff on the first usage report crossing the limit.

The example expands the adapter guide's stateless echo operation into an executable ASP.NET host. It configures a synthetic caller, binds the process to the durable provider, posts a message, polls for completion and checks the response. The [smoke check](smoke.json) used the offline feed and a clean scheduler. Echo has no repositories, side effects, compensation or explicit operation requirements. It does not demonstrate the ASP.NET policy resolver needed for operations with declared authorization requirements.

### Reading the traces

[Session summaries](sessions.json) reconcile the provider usage counters and count completed shell calls, nonzero exits and UTF-8 bytes by category. [Claude](../../full-stack/driver/claude_author.py) joins tool results by ID and measures the shell response after the exit header. [GPT](../../full-stack/driver/author_typescript.py) measures aggregated command output during archive filtering. Both use the same [classifier](../../full-stack/driver/shell_activity.py). Published events exclude commands and tool output. File edits delivered as separate GPT file-change events are excluded from shell counts.

Categories identify command text patterns. SDK includes explicit package or guide paths and archive reads. Example identifies the sample directory. Build includes restore and publish. Run includes tests, application execution, HTTP and database commands. Edit identifies common writes. Inspect covers remaining file and search commands. Multiple signals become mixed. Other covers unmatched commands and unknown denotes missing input. The classifier ignores text after a heredoc marker. It cannot establish which files were read or distinguish every debugging step. Output can be truncated. Byte counts cannot be converted directly into token charges. Nonzero exits can include ordinary probes.

### Reproduction

Use the [matched prerequisites](../matched-02#reproduction). In the driver directory, set provider to claude or the Linux exec server path and choose a new out directory. Each first invocation consumes a model turn. Add `--example` to both commands for the example condition.

```sh
set -- cohesive "$provider" "$out" --package-guides --service-retention --observer --fixed-core
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
```

In the example workspace with the supplied scheduler running, use `dotnet run --project DURABLE-EXAMPLE` to check echo. To regenerate the published summaries offline, set PYTHONPATH to the repository root and run `python3.13 matched_report.py` and `python3.13 -m unittest test_claude_author test_matched_durability` from the driver directory.
