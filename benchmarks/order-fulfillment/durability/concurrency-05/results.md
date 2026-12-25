# Cohesive discovery and recovery tests

See the [design and interpretation](README.md). Each configuration has three fresh turns per model. Durability requires recovery, concurrent inventory and native effects. Independent also requires callers. Complete also requires the participant suite.

| Configuration | Model | Turns | Later input | Output | Charged | Cutoffs | Suite | Durability | Callers | Independent | Complete |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| control | Claude | 3 | 79,684 | 22,185 | 102,927 | 3 | 0 | 2 | 2 | 2 | 0 |
| control | GPT | 3 | 84,938 | 13,423 | 101,099 | 3 | 0 | 2 | 2 | 2 | 0 |
| control | Both | 6 | 82,311 | 17,804 | 102,013 | 6 | 0 | 4 | 4 | 4 | 0 |
| discovery | Claude | 3 | 76,540 | 24,028 | 100,938 | 3 | 2 | 3 | 3 | 3 | 2 |
| discovery | GPT | 3 | 81,962 | 18,378 | 103,079 | 3 | 1 | 3 | 3 | 3 | 1 |
| discovery | Both | 6 | 79,251 | 21,203 | 102,008 | 6 | 3 | 6 | 6 | 6 | 3 |
| scaffold | Claude | 3 | 79,013 | 22,787 | 102,859 | 3 | 1 | 3 | 2 | 2 | 0 |
| scaffold | GPT | 3 | 81,056 | 18,563 | 102,357 | 3 | 0 | 3 | 3 | 3 | 0 |
| scaffold | Both | 6 | 80,034 | 20,675 | 102,608 | 6 | 1 | 6 | 5 | 5 | 0 |
| both | Claude | 3 | 72,033 | 24,065 | 96,468 | 1 | 2 | 2 | 1 | 1 | 1 |
| both | GPT | 3 | 84,118 | 16,992 | 103,848 | 3 | 1 | 3 | 3 | 3 | 1 |
| both | Both | 6 | 78,076 | 20,528 | 100,158 | 4 | 3 | 5 | 4 | 4 | 2 |

## Average differences

Each row subtracts the 12 turns without the factor from the 12 with it. Token columns compare means. Pass columns compare counts.

| Addition | Later input | Charged | Suite | Independent | Complete |
| --- | ---: | ---: | ---: | ---: | ---: |
| discovery | -2,509 | -1,227 | +5 | +1 | +5 |
| scaffold | -1,726 | -628 | +1 | -1 | -1 |

## Individual trials

| Submission | Recovery | Concurrent | Native | Callers | Suite | Stop | Charged |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| [control/claude1](control/claude1/submission.patch) | [build](control/claude1/grade.json) | [build](control/claude1/concurrency.json) | [unverified](control/claude1/native.json) | [build](control/claude1/callers.json) | [application build](control/claude1/tests.json) | [token-budget](control/claude1/session.json) | 104,084 |
| [control/claude2](control/claude2/submission.patch) | [passed](control/claude2/grade.json) | [passed](control/claude2/concurrency.json) | [passed](control/claude2/native.json) | [passed](control/claude2/callers.json) | [failed](control/claude2/tests.json) | [token-budget](control/claude2/session.json) | 101,529 |
| [control/claude3](control/claude3/submission.patch) | [passed](control/claude3/grade.json) | [passed](control/claude3/concurrency.json) | [passed](control/claude3/native.json) | [passed](control/claude3/callers.json) | [test build](control/claude3/tests.json) | [token-budget](control/claude3/session.json) | 103,168 |
| [control/gpt1](control/gpt1/submission.patch) | [passed](control/gpt1/grade.json) | [passed](control/gpt1/concurrency.json) | [passed](control/gpt1/native.json) | [passed](control/gpt1/callers.json) | [failed](control/gpt1/tests.json) | [token-budget](control/gpt1/session.json) | 100,727 |
| [control/gpt2](control/gpt2/submission.patch) | [build](control/gpt2/grade.json) | [build](control/gpt2/concurrency.json) | [unverified](control/gpt2/native.json) | [build](control/gpt2/callers.json) | [application build](control/gpt2/tests.json) | [token-budget](control/gpt2/session.json) | 101,520 |
| [control/gpt3](control/gpt3/submission.patch) | [passed](control/gpt3/grade.json) | [passed](control/gpt3/concurrency.json) | [passed](control/gpt3/native.json) | [passed](control/gpt3/callers.json) | [ungraded](control/gpt3/tests.json) | [token-budget](control/gpt3/session.json) | 101,050 |
| [discovery/claude1](discovery/claude1/submission.patch) | [passed](discovery/claude1/grade.json) | [passed](discovery/claude1/concurrency.json) | [passed](discovery/claude1/native.json) | [passed](discovery/claude1/callers.json) | [passed](discovery/claude1/tests.json) | [token-budget](discovery/claude1/session.json) | 100,845 |
| [discovery/claude2](discovery/claude2/submission.patch) | [passed](discovery/claude2/grade.json) | [passed](discovery/claude2/concurrency.json) | [passed](discovery/claude2/native.json) | [passed](discovery/claude2/callers.json) | [ungraded](discovery/claude2/tests.json) | [token-budget](discovery/claude2/session.json) | 101,651 |
| [discovery/claude3](discovery/claude3/submission.patch) | [passed](discovery/claude3/grade.json) | [passed](discovery/claude3/concurrency.json) | [passed](discovery/claude3/native.json) | [passed](discovery/claude3/callers.json) | [passed](discovery/claude3/tests.json) | [token-budget](discovery/claude3/session.json) | 100,318 |
| [discovery/gpt1](discovery/gpt1/submission.patch) | [passed](discovery/gpt1/grade.json) | [passed](discovery/gpt1/concurrency.json) | [passed](discovery/gpt1/native.json) | [passed](discovery/gpt1/callers.json) | [test build](discovery/gpt1/tests.json) | [token-budget](discovery/gpt1/session.json) | 105,650 |
| [discovery/gpt2](discovery/gpt2/submission.patch) | [passed](discovery/gpt2/grade.json) | [passed](discovery/gpt2/concurrency.json) | [passed](discovery/gpt2/native.json) | [passed](discovery/gpt2/callers.json) | [passed](discovery/gpt2/tests.json) | [token-budget](discovery/gpt2/session.json) | 101,155 |
| [discovery/gpt3](discovery/gpt3/submission.patch) | [passed](discovery/gpt3/grade.json) | [passed](discovery/gpt3/concurrency.json) | [passed](discovery/gpt3/native.json) | [passed](discovery/gpt3/callers.json) | [ungraded](discovery/gpt3/tests.json) | [token-budget](discovery/gpt3/session.json) | 102,431 |
| [scaffold/claude1](scaffold/claude1/submission.patch) | [passed](scaffold/claude1/grade.json) | [passed](scaffold/claude1/concurrency.json) | [passed](scaffold/claude1/native.json) | [passed](scaffold/claude1/callers.json) | [placeholder](scaffold/claude1/tests.json) | [token-budget](scaffold/claude1/session.json) | 101,262 |
| [scaffold/claude2](scaffold/claude2/submission.patch) | [passed](scaffold/claude2/grade.json) | [passed](scaffold/claude2/concurrency.json) | [passed](scaffold/claude2/native.json) | [behavior](scaffold/claude2/callers.json) | [passed](scaffold/claude2/tests.json) | [token-budget](scaffold/claude2/session.json) | 101,621 |
| [scaffold/claude3](scaffold/claude3/submission.patch) | [passed](scaffold/claude3/grade.json) | [passed](scaffold/claude3/concurrency.json) | [passed](scaffold/claude3/native.json) | [passed](scaffold/claude3/callers.json) | [test build](scaffold/claude3/tests.json) | [token-budget](scaffold/claude3/session.json) | 105,693 |
| [scaffold/gpt1](scaffold/gpt1/submission.patch) | [passed](scaffold/gpt1/grade.json) | [passed](scaffold/gpt1/concurrency.json) | [passed](scaffold/gpt1/native.json) | [passed](scaffold/gpt1/callers.json) | [placeholder](scaffold/gpt1/tests.json) | [token-budget](scaffold/gpt1/session.json) | 102,851 |
| [scaffold/gpt2](scaffold/gpt2/submission.patch) | [passed](scaffold/gpt2/grade.json) | [passed](scaffold/gpt2/concurrency.json) | [passed](scaffold/gpt2/native.json) | [passed](scaffold/gpt2/callers.json) | [placeholder](scaffold/gpt2/tests.json) | [token-budget](scaffold/gpt2/session.json) | 100,832 |
| [scaffold/gpt3](scaffold/gpt3/submission.patch) | [passed](scaffold/gpt3/grade.json) | [passed](scaffold/gpt3/concurrency.json) | [passed](scaffold/gpt3/native.json) | [passed](scaffold/gpt3/callers.json) | [test build](scaffold/gpt3/tests.json) | [token-budget](scaffold/gpt3/session.json) | 103,387 |
| [both/claude1](both/claude1/submission.patch) | [build](both/claude1/grade.json) | [build](both/claude1/concurrency.json) | [unverified](both/claude1/native.json) | [build](both/claude1/callers.json) | [application build](both/claude1/tests.json) | [token-budget](both/claude1/session.json) | 100,212 |
| [both/claude2](both/claude2/submission.patch) | [passed](both/claude2/grade.json) | [passed](both/claude2/concurrency.json) | [passed](both/claude2/native.json) | [passed](both/claude2/callers.json) | [passed](both/claude2/tests.json) | [completed](both/claude2/session.json) | 91,052 |
| [both/claude3](both/claude3/submission.patch) | [passed](both/claude3/grade.json) | [passed](both/claude3/concurrency.json) | [passed](both/claude3/native.json) | [behavior](both/claude3/callers.json) | [passed](both/claude3/tests.json) | [completed](both/claude3/session.json) | 98,139 |
| [both/gpt1](both/gpt1/submission.patch) | [passed](both/gpt1/grade.json) | [passed](both/gpt1/concurrency.json) | [passed](both/gpt1/native.json) | [passed](both/gpt1/callers.json) | [placeholder](both/gpt1/tests.json) | [token-budget](both/gpt1/session.json) | 106,360 |
| [both/gpt2](both/gpt2/submission.patch) | [passed](both/gpt2/grade.json) | [passed](both/gpt2/concurrency.json) | [passed](both/gpt2/native.json) | [passed](both/gpt2/callers.json) | [passed](both/gpt2/tests.json) | [token-budget](both/gpt2/session.json) | 103,620 |
| [both/gpt3](both/gpt3/submission.patch) | [passed](both/gpt3/grade.json) | [passed](both/gpt3/concurrency.json) | [passed](both/gpt3/native.json) | [passed](both/gpt3/callers.json) | [placeholder](both/gpt3/tests.json) | [token-budget](both/gpt3/session.json) | 101,565 |
