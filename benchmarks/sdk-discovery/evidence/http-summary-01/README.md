# MapAtomicPost summary and transactional refusal

[SDK #949](https://github.com/cohesivesystems/cohesive/issues/949) · [Evaluation #290](https://github.com/cohesivesystems/cohesive-evals/issues/290) · [Trials](trials.csv) · [Evidence](results.json) · [Baseline](baseline.csv)

## Findings

Every CLI and MCP reader saw the new summary and the rollback example.
All ten received the summary before diagnosis. No source-only session
printed the complete new text. The previous summary appeared before
diagnosis for all ten tool-enabled readers too, including one CLI reader
who extracted the XML directly. One source-only reader did that previously.

| Configuration | Passed | Gross tokens | Charged tokens | Charged sum | Diagnosis | C# lines |
|---|---:|---:|---:|---:|---:|---:|
| Source | 3/5 | 525,300 | 35,931 | 171,286 | 38.4 s | 514 |
| Source + CLI | 5/5 | 304,589 | 23,727 | 122,063 | 25.9 s | 294 |
| Source + MCP | 5/5 | 328,385 | 27,077 | 130,907 | 30.0 s | 383 |

The table uses medians except for pass counts and charged sums. All 15
sessions recorded a diagnosis before editing or stopping. All 13 completed
submissions passed. Two source-only attempts crossed the token limit.
The source5 patch passed separate PostgreSQL and participant checks.
Source1 had no edits and reproduced the original refusal failure. Its
diagnostic ran twice with the same outcome. Neither attempt earns credit.

### Comparison with the prior rollback example

| Configuration | Median charged tokens | Change | Median charged after diagnosis | Post-diagnosis inspection attempts |
|---|---:|---:|---:|---:|
| Source | 32,301 → 35,931 | +11.2% | 18,187 → 17,741 | 2/5 → 4/5 |
| Source + CLI | 35,084 → 23,727 | −32.4% | 8,848 → 6,289 | 3/5 → 0/5 |
| Source + MCP | 32,812 → 27,077 | −17.5% | 8,454 → 4,625 | 2/5 → 0/5 |

The strongest signal is the disappearance of method-body inspection among
tool-enabled sessions. In the earlier run five readers wrote probes targeting
AtomicHttp after diagnosis. This time none of the ten attempted a method-body
probe. Their total charged tokens fell by 20.9% for CLI and 15.7% for MCP.
The change was consistent across those two interfaces, while the source-only
group used more tokens overall.

Keep the clarified summary. To estimate its effect independently of run
timing, interleave both versions within each tool configuration and retain
inspection attempts as an outcome alongside cost and correct repairs.

## Documentation change

The declarative overload previously had this summary.

> Publish a fingerprinted Service and execute its response rules under request admission.

The [new XML summary](https://github.com/cohesivesystems/cohesive/blob/01989fa3/src/adapters/Cohesive.Adapters.AspNet/Services/AtomicHttp.cs) uses the following wording.

> Publish a fingerprinted Service under request admission. A rejected strict Transition rolls back the atomic command. MapAtomicPost returns HTTP 409 with conflictCode and skips the read. For projected outcomes, read runs after commit. A failed read cannot roll back committed writes.

The callback overload leaves response policy to the caller. Its summary is
unchanged. The SDK build emitted the revised summary and the CLI and MCP
returned it intact.

## Design

The [rollback panel](../rollback-01/) supplies the historical comparison.
This repeat keeps its five successive trios of concurrent sessions in the same seeded order, model
(gpt-6.2-sol), default effort, prompts, controller, 300-second timeout and
40,000 uncached input plus output token budget. No additional example hint
appears in the prompt. Grading overlaps authoring. All arms receive the
same private feed, so a source-only reader can inspect XML directly.

The runner checks the original application digest after injecting the same
fault. It then substitutes the verified summary inside a private copy of
the 689adb2b ASP.NET package. It checks every archive payload for unexpected
changes and updates the two NuGet lock hashes. This documentation experiment
retains the original package version in isolated copies only. Do not publish
the modified package. The evidence labels the documentation revision as
01989fa3. The application binaries, 179d1e17 tool launchers, b77c7b00
rollback discovery build, service and process documents stay fixed. The
package, lock and resulting workspace snapshot hashes change. Before dispatch
the CLI and MCP must agree on the trace and eight lookups. Across panels,
the only permitted result change is the single summary.

Each distinct completed submission is graded once per application digest
within this run. The independent checks include participant tests, two
operation orders, three races, a refused inventory release, an unavailable
balance read after commit, PostgreSQL snapshots, restart and retry. The
grader checks both row versions on replay. Incomplete sessions count
toward attempts and usage. A separate diagnostic checks the saved patches
of token-capped sessions. It leaves the official scores unchanged.

## Measurements

The [baseline table](baseline.csv) adds summary visibility to the archived
rollback trials by replaying their tool logs. A complete summary in fresh
MCP lookup items or CLI output counts as visible. Other shell output is
recorded separately. A match shows that the text was available. Comprehension remains unmeasured.
The method-body indicator counts explicit .NET inspection calls in shell
commands after diagnosis. It can miss other forms of inspection and counts
attempts even if they fail. The post-diagnosis split uses the last cumulative
token counter before the diagnosis marker. C# exposure counts distinct
source and test line texts printed before diagnosis. Gross tokens include
cached inputs. Charged tokens exclude them.

A five-trial historical comparison cannot isolate a causal effect. Cache
reuse, concurrency and author choices can differ across runs. The source
arm also has the new package documentation.

## Replay

Follow the [rollback replay](../rollback-01/#replay) through preparation of
the tool directories, retaining the exact discovery DLL from that run.
Use its private inputs, a fresh output directory and the same exec-server.
The first invocation runs the controls without a model call. The second
invocation launches 15 paid trials.

```sh
export PYTHONPATH="$PWD"
out=.benchmark-runs/http-summary-replay
runner=benchmarks/sdk-discovery/repair_panel.py
python3.13 "$runner" "$out" "$PAIRED" "$tools" --http-summary
python3.13 "$runner" "$out" "$PAIRED" "$tools" --http-summary --binary "$EXEC_SERVER"
python3.13 "$runner" "$out" "$PAIRED" "$tools" --http-summary --qualify
python3.13 "$runner" "$out" "$PAIRED" "$tools" --http-summary --inspect-capped
python3.13 "$runner" "$out" "$PAIRED" "$tools" --http-summary --collect
```

Use `--follow` in a second terminal during authoring instead of `--qualify`
to overlap grading as in this panel. Wait for both processes before collection.
