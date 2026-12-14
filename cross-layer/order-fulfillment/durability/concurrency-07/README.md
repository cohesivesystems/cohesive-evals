# Cohesive discovery and token efficiency

[Issue #221](https://github.com/cohesivesystems/cohesive-evals/issues/221) follows the [trusted caller preview](../concurrency-06). The [results](results.md), [command volumes](volume.md) and [session records](sessions.json) cover 24 fresh turns. Each configuration has three GPT and three Claude submissions.

## Findings

**Compact documentation alone is the best candidate for a further test.** It reduced mean charged tokens from 94,938 to 87,834 (7.5%) with the same four complete passes and six suite passes. Claude accounted for most of the difference (96,405 to 83,012). GPT moved from 93,471 to 92,656. No configuration averaged under 85,000. Each had four complete passes out of six. All 24 passed authorization and the independent native effects probes.

| Configuration | Mean charged | Median charged | Under 85,000 | Participant suite | Complete |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trusted control | 94,938 | 93,338.5 | 0/6 | 6/6 | 4/6 |
| Compact documentation | 87,834 | 88,501.5 | 2/6 | 6/6 | 4/6 |
| Automatic limit | 94,404 | 89,388.5 | 3/6 | 6/6 | 4/6 |
| Both | 96,640 | 98,392.5 | 1/6 | 5/6 | 4/6 |

Pooling both settings of the other factor, compact documentation saved 2,434 tokens per turn. The cap added 4,136. The apparent documentation benefit reversed under the cap. With the filter active, observed output averaged 128,388 bytes versus 160,879 without it, while shell calls increased from 33.9 to 44.8. The largest recorded filtered response was 5,970 bytes. GPT had 16 missing lengths with the filter and 12 without it. The traces cannot tell how many calls were attempts to recover clipped text.

The [first bounded GPT turn](bounded/gpt1/session.json) jumped from 75,199 to 143,750 charged tokens in one update. The final request reported 78,232 input tokens but only 9,856 cached, compared with 76,160 cached on the preceding request. We counted the full charge. This outlier raises the bounded mean, and the median for bounded alone was below control. Neither the combined result nor the pooled median (95,405.5 with clipping versus 91,724.5 without) supports making the cap a default.

## What blocked complete passes

- The [control GPT 1](trusted/gpt1/grade.json) and [combined Claude 1](combined/claude1/grade.json) applications returned HTTP 500 after a crash following admission commit. On the same checkpoint with fresh services, [GPT](diagnostics/trusted-gpt1.json) failed once and passed once. [Claude](diagnostics/combined-claude1.json) passed twice. [Issue #222](https://github.com/cohesivesystems/cohesive-evals/issues/222) tracks this intermittent behavior.
- [Compact Claude 2](compact/claude2/grade.json) returned strings for errors where the contract requires objects. Both [replays](diagnostics/compact-claude2.json) reproduced the conflict response mismatch. This application also failed both inventory cases. [Control Claude 2](trusted/claude2/concurrency.json) returned execution failures under contention and [bounded GPT 3](bounded/gpt3/concurrency.json) missed the scarce inventory deadline.
- [Bounded GPT 1](bounded/gpt1/grade.json), [compact GPT 2](compact/gpt2/grade.json) and [combined GPT 2](combined/gpt2/grade.json) used implementation-type registrations. The fixed observer required a factory and could not start the crash tests. In [issue #224](https://github.com/cohesivesystems/cohesive-evals/issues/224) we changed only the [observer](diagnostics/registration.patch) to construct those types. All three passed all eleven cases on replay ([bounded](diagnostics/bounded-gpt1.json), [compact](diagnostics/compact-gpt2.json), [combined](diagnostics/combined-gpt2.json)). The application assembly hashes match the original caller audits. Combined GPT 2 still had a [test project restore failure](combined/gpt2/tests.json) for Microsoft.Extensions.Logging.Abstractions.

All supplemental checks are unscored. Counting only the observer correction as a sensitivity check would give 4, 5, 5 and 4 complete passes in table order. Keep the cap optional. Qualify the observer correction and investigate the intermittent recovery failure before drawing a ranking or reducing the budget.

## Why test these changes?

We compared the six earlier [Cohesive submissions](../concurrency-06/trusted) with the six [Temporal .NET submissions](../concurrency-04/temporal-dotnet). The [baseline](baseline.json) retains per-turn measurements, trace and submission hashes.

| Stack | Model | Shell calls | Observed bytes | Calls over 6,000 bytes | Missing lengths |
| --- | --- | ---: | ---: | ---: | ---: |
| Cohesive | Claude | 75 | 389,638 | 24 | 0 |
| Temporal .NET | Claude | 35 | 108,543 | 8 | 0 |
| Cohesive | GPT | 119 | 718,151 | 32 | 12 |
| Temporal .NET | GPT | 103 | 216,354 | 16 | 12 |

Across those earlier GPT calls, Cohesive commands referenced the index three times, the example seven times and the docs directory 16 times. None of the command prefixes mentioned brief.sh. SDK names appeared repeatedly, including ASP.NET (7), Processes (6), Identity (5), DurableTask (3) and Storage (3). Counts overlap and stop at the first heredoc. References can include code, so counts cannot identify a specific unresolved API or prove a file was read. Claude's controller discards command text and cannot supply the same breakdown.

The [GPT measurements](gpt-signals.json) count 23,421 bytes of recognizable compiler and restore diagnostics on Cohesive and 926 on Temporal. Recognized .NET log lines account for 22,316 and zero bytes respectively. A further 231,559 Cohesive bytes came from commands also mentioning docs or the example. These are lower bounds for recognizable patterns. A command can perform multiple tasks. The script partitions observed lines in that order and leaves other output unclassified. Each raw GPT trace was first projected through the normal redaction code and compared byte for byte with the archived projection. Only aggregate counts and projection hashes were retained. Command bytes cannot be converted directly to charged tokens.

All six Cohesive submissions added worker registration, accepted response mapping, identity-based service authorization and MapServiceAcceptedProcess. Five added AddAcceptedProcessAuthorization. All six Temporal submissions added workers and activity calls. Each Cohesive submission shared six to eight distinct trimmed lines of at least 30 characters with Echo, excluding imports and comment lines from the example. Temporal shared zero or one. This measures literal overlap in added application lines. It does not measure authorship or semantic reuse. The stronger pattern is adoption of the same APIs with application-specific code.

## Protocol

| Configuration | Expanded guides | Shell output |
| --- | --- | --- |
| trusted | Original 24 guides and index | Earlier controller defaults |
| compact | One [reference](inputs/compact/docs/AcceptedProcesses.md) and [revised index](inputs/compact/SDK-INDEX.md) | Earlier controller defaults |
| bounded | Original 24 guides and index | Automatic cap |
| combined | Compact reference and revised index | Automatic cap |

One [excluded attempt](excluded.json) at combined Claude 2 received 11 extra files from compact Claude 1 because the input directory was also used for archiving. We stopped it at 39,548 observed charged tokens without grading it. Inputs now live in a separate directory with a two-file allowlist. A clean replacement ran in a fresh workspace. All 24 scored dispatches match the expected input hashes and packets. The excluded attempt is outside the reported means.

The task, evaluator, SDK, project locks, offline packages including original READMEs, runnable restart example, optional wrapper and initial database are identical within model. No recovery test starter was added. The [filter](../../full-stack/driver/bounded_output.sh) runs only in the author container. It merges stdout and stderr and retains exit status. Commands exceeding 6,000 bytes show the first and last 2,900 bytes and a path to the full log for selective reads. For GPT the container uses the original pinned dash for command execution. Claude continues to execute Bash. The intervention changes output buffering and stream handling as well as length. Controller framing and decoding can affect observed lengths. Both shell paths were smoke-tested with a 14,010-byte command that exited 13. Both returned 5,888 bytes and retained the original full output.

The run uses the original 45-minute or 100,000 uncached-input-plus-output budget. First crossing stops the author, so the final usage update can exceed the nominal limit. All scored turns count. Later input excludes opening input and cache hits. Output includes reported reasoning. Means and differences round separately. Durability requires all eleven recovery cases, both concurrent inventory bursts and both native effects probes. Independent adds the caller audit. Complete adds participant tests. Failures before a behavioral check are classified separately. These are small, interleaved, nonrandomized samples. The controls began first. Authors and graders shared a machine. A lower mean alone is insufficient if correctness or suite completion declines.

## Reproduction

Use the [driver setup](../../full-stack/driver) with the repository root on PYTHONPATH. From the driver directory choose trusted, compact, bounded or combined for config and claude or the Linux Codex exec server path for provider. Use a fresh output directory per turn. The first invocation spends a model turn. The second grades the frozen submission.

```sh
python3.13 matched_durability.py cohesive "$provider" "$out" --experiment "$config"
python3.13 matched_durability.py cohesive "$provider" "$out" --grade-to "$out/evidence"
```

Regenerate the comparison offline with `python3.13 matched_report.py`, then `python3.13 efficiency_traces.py` and `python3.13 -m unittest discover`. Reproducing the optional GPT pattern breakdown requires the original private controller logs with `efficiency_traces.py --raw TEMPORAL_ROOT COHESIVE_ROOT`. The offline tests check the aggregate sums against the redacted public lengths.

To reproduce an unscored check, run `python3.13 efficiency_replay.py trusted/gpt1 /tmp/new-checkpoint.json` or `python3.13 efficiency_replay.py compact/gpt2 /tmp/new-observer.json` with fresh destinations. The former repeats the failed checkpoint twice and the latter runs the full recovery schedule with the observer patch. Neither invokes a model.
