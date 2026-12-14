# Recovery observer qualification

These are unscored replays of [the efficiency comparison](../concurrency-07). The six author submissions, packages, production assembly digests and original grades are unchanged. No model was called.

New matched Cohesive turns use compact documentation with the trusted caller adapter and runnable Echo recovery example. Automatic clipping stays optional. The prior six compact turns averaged 87,834 charged tokens versus 94,938 with the expanded trusted guides. Both had four complete passes under the original observer. This is a small development sample.

## Registration compatibility ([#224](https://github.com/cohesivesystems/cohesive-evals/issues/224))

The [new test host](Program.cs) decorates the last unkeyed process host. A private keyed registration lets .NET manage construction, lifetime and disposal for implementation types and factories. Existing instance bindings are unsupported. The crash hooks, admission response hold, scheduler interceptor and independent assertions remain in place. The dispatch and staging checkpoint pin the new entry point by digest. Old dispatches without that field retain their original grader.

| Frozen submission | Prior observation | New recovery checks passed |
| --- | --- | ---: |
| [bounded/gpt1](bounded-gpt1.json) | Implementation type rejected | 11/11 |
| [combined/gpt2](combined-gpt2.json) | Implementation type rejected | 11/11 |
| [compact/gpt2](compact-gpt2.json) | Implementation type rejected | 11/11 |
| [combined/claude1](combined-claude1.json) | Intermittent 500 | 11/11 |
| [trusted/gpt1](trusted-gpt1.json) | Intermittent 500 | 11/11 |
| [compact/claude2](compact-claude2.json) | String error bodies instead of objects | 0/11 |

## Committed admission ([#222](https://github.com/cohesivesystems/cohesive-evals/issues/222))

The initial HTTP request was cut off after the scheduler acknowledged admission. In the original failures the restarted app accepted the same intent but returned HTTP 500 on the completion read. The [earlier GPT replay](../concurrency-07/diagnostics/trusted-gpt1.json) reproduced this once. That grade contains no terminal scheduler history, so it cannot distinguish an application failure from an engine failure.

With the original observer, 12 additional immediate GPT repeats and 16 Claude repeats passed in isolated databases and hubs. These exploratory runs retained only console counts. In a second check we added 50, 100, 150, 200, 250 and 300 ms between observing committed state and stopping the worker, cycling three times on [GPT](gpt-delay.json) and [Claude](claude-delay.json). All 36 delayed attempts passed without an acknowledgement before restart. The requested delay excludes marker detection and database read time. No successful retry substitutes for a failed attempt.

A future failed admission recovery now captures the committed ledger and an independent SDK history summary before teardown. The reader records scheduler status, activity counts, failed task IDs and exception types. It omits messages, request payloads and stack traces. The diagnostic is collected after assertions and cannot change the grade. A separate check using the intentional terminal failure exposed a failed activity with System.InvalidOperationException and a terminal Microsoft.DurableTask.TaskFailedException. This validates the reader only. The cause of the original intermittent failure remains open.

## Reproduction

From the [driver](../../full-stack/driver) with the repository root on PYTHONPATH and the pinned Docker images available, use fresh output paths. Substitute any of the six submission names for the full replay. The delay sweep uses the historical observer.

```sh
python3.13 efficiency_replay.py compact/gpt2 /tmp/observer-check.json --current-host
python3.13 efficiency_replay.py trusted/gpt1 /tmp/gpt-delay.json --timing
python3.13 efficiency_replay.py combined/claude1 /tmp/claude-delay.json --timing
python3.13 -m unittest test_durability_extensions.FixtureTests
```
