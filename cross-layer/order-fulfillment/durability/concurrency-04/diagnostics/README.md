# Why Temporal .NET authors had more room for tests

[Issue #216](https://github.com/cohesivesystems/cohesive-evals/issues/216) compares the 12 Cohesive and Temporal .NET submissions with the six conventional Durable Task submissions. The [individual measurements](measurements.md) link to the patches. The [original scores](../results.md) stand.

## The difference comes from input during the turn

| Mean tokens per turn | Cohesive | Temporal .NET | Temporal minus Cohesive |
| --- | ---: | ---: | ---: |
| Opening uncached input | 2,593 | 2,139 | −454 |
| Later uncached input | 80,645 | 45,905 | −34,741 |
| Output | 19,687 | 37,472 | +17,785 |
| Charged | 102,925 | 85,516 | −17,410 |

Temporal authors spent about 35,195 fewer tokens on uncached input. They used about half that difference for additional output. The gap held for both models. Claude saved 19,994 charged tokens and GPT saved 14,826. All six Cohesive turns hit the 100,000-token limit. Only [GPT 2](../temporal-dotnet/gpt2/session.json) did so on Temporal. We observe spending up to the interrupt, so we cannot estimate the cost to finish the truncated work.

A shorter opening prompt alone could address little of this gap. The clearest difference in the command records is how much material the authors brought back into context.

- Claude averaged 28 shell calls on Cohesive and 12 on Temporal. Inspection, SDK and example calls returned 98,233 versus 26,670 bytes per turn. The [Cohesive workspace](../../concurrency-03/cohesive/claude2/dispatch.json) includes 24 package guides, two example files and 67 packages. [Temporal](../temporal-dotnet/claude2/dispatch.json) has four packages. Available files only enter context when read.
- GPT averaged 51 versus 34 shell calls. The same lookup categories returned 170,085 versus 60,300 observed bytes. Build and run commands added 86,335 versus 4,965. Across the three GPT turns, five Cohesive and twelve Temporal command lengths were missing. We cannot assign token costs to specific files or treat missing lengths as empty output.
- Temporal authors wrote substantially more application and test code. GPT also spent 24,736 versus 5,657 output tokens on reported reasoning. Subtracting that component leaves about 18,139 versus 12,219 output tokens, including commands and prose. Claude's controller does not break down reasoning.

The conventional Durable Task comparison helps separate the engine from the starter. Claude spent even less there (74,964) than on Temporal (80,914), with similarly low inspection volume. GPT spent more (100,572) and saw more shell output. This weakens a general claim that the Temporal engine itself saves tokens. The assignments also differ in caller authorization, observer integration and available examples. The trials ran at different times and have only three observations per model and stack.

## What made the suites executable

The grader builds each submitted executable and runs it against fresh services. The [same test instructions](../../../full-stack/driver/matched_durability.py) require the author to start the application, arrange failures and run assertions. All six Temporal authors used standalone projects without package or project references. They reused the application's crash markers and one-shot failure switches, killed and restarted the process, and issued concurrent requests. All five passing conventional Durable Task suites used those switches too. Its [GPT 3 submission](../../concurrency-03/conventional/gpt3/tests.json) lacked the project.

Cohesive's packet explicitly delegates crash injection to a separate evaluator host. That host is absent from the participant suite. A participant can still test recovery over HTTP. [Claude 3](../../concurrency-03/cohesive/claude3/submission.patch) killed the app after acknowledgement and verified completion after restart without a database dependency. [GPT 2](../../concurrency-03/cohesive/gpt2/submission.patch) used PostgreSQL locks to control work in flight.

The other four [Cohesive outcomes](../../concurrency-03/diagnostics) have different remedies. Claude 1 and GPT 3 supplied no project. Claude 2 stopped with process helpers and no executable scenarios. GPT 1 supplied substantial tests, but offline restore could not resolve a logging dependency. Adding just the shared framework reference made that [unchanged suite pass](../../concurrency-03/diagnostics/framework.json). That fix directly explains one failure. The cutoff and larger input burden are plausible contributors to the other three. The recorded command categories cannot establish exactly when an author began test work.

## Isolated crash selector check

In disposable copies, the [replay tool](../../../full-stack/driver/suite_diagnostics.py) verifies the original starter, applies the frozen submission and redirects only production reads of EVAL_CRASH_POINT to an unset variable. Each original test executable is rebuilt from unchanged source against fresh services. The original six passed. All six detected the missing crash marker.

- [Claude 1](claude1.json), [GPT 1](gpt1.json), [GPT 2](gpt2.json) and [GPT 3](gpt3.json) stopped at the first missing marker.
- [Claude 3](claude3.json) reported all eight missing markers while failure injection, scarce stock and capacity still passed.
- [Claude 2](claude2.json) reported six missing markers before a host startup error (exit 134). Its [fresh repeat](claude2-repeat.json) reported exactly eight missing markers and exited 1. The startup error did not recur. Its cause is unknown.

This establishes that each suite actively depended on the selector. It cannot establish that the hooks reduced authoring time, that the hooks were correctly placed or that each suite would catch a real lost write. Independent recovery and native effects grades remain separate.

## Recommended experiment

Vary two inputs independently on Cohesive. First, offer a compact index pointing to the runnable example and targeted API lookups, with short build and run output by default. Second, provide a buildable offline recovery project with the shared framework reference, process lifecycle helpers and no business assertions. Cross both changes with the original setup. Keep the external observer, caller checks and token limit fixed. Measure later uncached input, first test build, suite completion and independent grades. Test whether suites catch a deliberately broken recovery behavior before treating completion as coverage.

## Measurement definitions

The [table](measurements.md) reports opening and later uncached input, output including any reported reasoning, and charged tokens (uncached input plus output). Means and differences round independently. Commands count recorded shell calls. Lookup combines inspect, SDK and example categories. Execute combines build and run. Visible includes all categories including mixed commands, after truncation. These three volume columns use bytes. Missing counts calls without lengths. Labels are heuristic and a mixed command can also build or run code. Production and tests count added C# lines under src and tests from Git numstat, including comments and blank lines. Added lines describe the submitted patch and exclude unchanged starter code.

## Reproduction

Use the [parent prerequisites](../README.md). From the driver directory with the repository root on PYTHONPATH, print the table offline with the first command. The second runs one fresh Docker replay without a model call. Substitute claude1 through claude3 or gpt1 through gpt3 and choose a new destination for each replay.

```sh
python3.13 -c 'from suite_diagnostics import report; print(report(), end="")'
python3.13 suite_diagnostics.py claude2 "$(mktemp -d)/result.json"
```
