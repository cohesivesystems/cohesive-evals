# Cohesive discovery and recovery test experiment

[Issue #217](https://github.com/cohesivesystems/cohesive-evals/issues/217) follows the [C# investigation](../concurrency-04/diagnostics). The [results](results.md) link to all 24 fresh submissions. The [verified session rows](sessions.json) retain charges, command summaries, stop reasons and separate grades.

## Findings

**Discovery alone produced the most complete submissions in this sample.** Three of six passed every check, including two Claude and one GPT submission. All six passed the independent checks. Both additions together produced two complete submissions. Neither the fresh controls nor the scaffold alone produced a complete submission.

- Across both settings of the scaffold, discovery raised suite passes from 1/12 to 6/12 and complete passes from 0/12 to 5/12. Later uncached input averaged 2,509 fewer tokens. Charged usage fell by just 1,227 tokens per turn. With discovery alone, the reduction in later input largely went into additional output. All six discovery-only turns still reached the limit.
- Pooling both discovery settings, the scaffold raised suite passes from 3/12 to 4/12. Complete passes fell from 3/12 to 2/12. Five of twelve scaffold recipients ran the unchanged failing placeholder. [Scaffold GPT 3](scaffold/gpt3/submission.patch) replaced the shared framework reference with a direct Npgsql dependency and [failed offline restore](scaffold/gpt3/tests.json).
- All 21 applications that compiled passed the durability checks. In [scaffold Claude 2](scaffold/claude2/callers.json) and [combined Claude 3](both/claude3/callers.json), the participant tests passed but a reader could submit work (202 instead of 403). Both authors set up a local caller. These results make the separate caller audit important even when the submitted suite succeeds.
- Across all 24 turns there were seven passing suites, five placeholders, four test build failures, three missing projects, two failed test runs and three application build failures. Twenty-two turns reached the token limit. Only Claude finished within budget, twice in the combined configuration.

Keep the index as the leading candidate for a follow-up. The scaffold did not reliably prompt authors to implement assertions. The fresh control also varied from the [earlier six Cohesive turns](../concurrency-04/results.md), which had two suite passes and six independent passes. These counts are too small to establish a durable ranking or a token savings guarantee.

## Design

Each of the four configurations has three fresh Claude and three fresh GPT turns. No prior controls were reused. The four configurations share the exact task and test instructions within each model, .NET application, offline feed, 24 guides, runnable Echo example, initial database, Durable Task scheduler, external observer, authorization checks and limits. The controller stops at 45 minutes or the first usage update reaching 100,000 uncached input plus output tokens. A final update can overshoot. Every submitted turn counts, including interrupted and uncompilable work.

| Configuration | Added discovery material | Added recovery project |
| --- | --- | --- |
| control | No | No |
| discovery | Yes | No |
| scaffold | No | Yes |
| both | Yes | Yes |

The [SDK index](inputs/discovery/SDK-INDEX.md) points to sections of the existing example and guides, shows targeted shell lookups and suggests redirecting logs and inspecting a bounded tail. Authors choose whether to use it. There is no change to tool truncation or the controller. The [test starter](inputs/scaffold/tests/Fulfillment.RecoveryTests) supplies a locked executable, shared framework reference and disposable HTTP process helper. It includes no business assertions and exits 1 until replaced. Before launch the combined inputs built offline and the placeholder exited 1. Source manifests must match the previous verified Cohesive inputs plus precisely the assigned files.

The author turns ran interleaved on one machine, with the first controls launched first. Grading used isolated services and the existing independent evaluators. Order was not randomized. Small samples, shared machine load and budget censoring limit comparisons. Discovery measures availability of the file. The redacted command categories cannot identify which authors opened it or reliably time the first participant test build.

## Reading the results

Later input excludes cached tokens and the opening uncached input. Independent requires passing all eleven recovery cases, both inventory bursts, both native effects probes and the multi-caller audit on one submission. Complete additionally requires the participant suite to pass. A suite pass measures successful execution of the submitted checks, with no minimum coverage threshold. Application build failures prevent observing behavior. A test build failure, absent project (ungraded), untouched placeholder and failed run are separate outcomes. Marginal differences pool the two equally weighted settings of the other factor. Check the individual cells for differences between models or combinations.

The first attempt to export [control GPT 2](control/gpt2/submission.patch) omitted a newly created empty file. The replay guard rejected it before grading. The exporter now preserves empty files with Git mode headers. Replaying the original frozen work then reproduced the exact file hashes and revealed an [application compilation failure](control/gpt2/grade.json). No extra author turn was used.

## Reproduction

Use the [matched setup](../matched-02#reproduction) and [controller instructions](../../full-stack/driver). From the repository root set provider to claude or the absolute Linux Codex exec server path. Choose control, discovery, scaffold or both for config. Use a fresh output directory for each turn. The first command after changing directories spends a model turn. The second grades the frozen output.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
python3.13 matched_durability.py cohesive "$provider" "$out" --experiment "$config"
python3.13 matched_durability.py cohesive "$provider" "$out" --grade-to "$out/evidence"
```

To regenerate the comparison offline from the archived evidence, run the following in the driver directory.

```sh
python3.13 matched_report.py
python3.13 -m unittest discover
```
