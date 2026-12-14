# Trusted callers and recovery example

See the [design and interpretation](README.md). Each configuration has three fresh turns per model. Durability requires recovery, concurrent inventory and native effects. Independent also requires callers. Complete also requires the participant suite.

| Configuration | Model | Turns | Later input | Output | Charged | Cutoffs | Suite | Durability | Callers | Independent | Complete |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| discovery | Claude | 3 | 76,540 | 24,028 | 100,938 | 3 | 2 | 3 | 3 | 3 | 2 |
| discovery | GPT | 3 | 81,962 | 18,378 | 103,079 | 3 | 1 | 3 | 3 | 3 | 1 |
| discovery | Both | 6 | 79,251 | 21,203 | 102,008 | 6 | 3 | 6 | 6 | 6 | 3 |
| trusted | Claude | 3 | 78,017 | 21,687 | 102,153 | 3 | 3 | 3 | 3 | 3 | 3 |
| trusted | GPT | 3 | 79,542 | 16,987 | 99,267 | 2 | 2 | 3 | 3 | 3 | 2 |
| trusted | Both | 6 | 78,780 | 19,337 | 100,710 | 5 | 5 | 6 | 6 | 6 | 5 |

## Individual trials

| Submission | Recovery | Concurrent | Native | Callers | Suite | Stop | Charged |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| [discovery/claude1](../concurrency-05/discovery/claude1/submission.patch) | [passed](../concurrency-05/discovery/claude1/grade.json) | [passed](../concurrency-05/discovery/claude1/concurrency.json) | [passed](../concurrency-05/discovery/claude1/native.json) | [passed](../concurrency-05/discovery/claude1/callers.json) | [passed](../concurrency-05/discovery/claude1/tests.json) | [token-budget](../concurrency-05/discovery/claude1/session.json) | 100,845 |
| [discovery/claude2](../concurrency-05/discovery/claude2/submission.patch) | [passed](../concurrency-05/discovery/claude2/grade.json) | [passed](../concurrency-05/discovery/claude2/concurrency.json) | [passed](../concurrency-05/discovery/claude2/native.json) | [passed](../concurrency-05/discovery/claude2/callers.json) | [ungraded](../concurrency-05/discovery/claude2/tests.json) | [token-budget](../concurrency-05/discovery/claude2/session.json) | 101,651 |
| [discovery/claude3](../concurrency-05/discovery/claude3/submission.patch) | [passed](../concurrency-05/discovery/claude3/grade.json) | [passed](../concurrency-05/discovery/claude3/concurrency.json) | [passed](../concurrency-05/discovery/claude3/native.json) | [passed](../concurrency-05/discovery/claude3/callers.json) | [passed](../concurrency-05/discovery/claude3/tests.json) | [token-budget](../concurrency-05/discovery/claude3/session.json) | 100,318 |
| [discovery/gpt1](../concurrency-05/discovery/gpt1/submission.patch) | [passed](../concurrency-05/discovery/gpt1/grade.json) | [passed](../concurrency-05/discovery/gpt1/concurrency.json) | [passed](../concurrency-05/discovery/gpt1/native.json) | [passed](../concurrency-05/discovery/gpt1/callers.json) | [test build](../concurrency-05/discovery/gpt1/tests.json) | [token-budget](../concurrency-05/discovery/gpt1/session.json) | 105,650 |
| [discovery/gpt2](../concurrency-05/discovery/gpt2/submission.patch) | [passed](../concurrency-05/discovery/gpt2/grade.json) | [passed](../concurrency-05/discovery/gpt2/concurrency.json) | [passed](../concurrency-05/discovery/gpt2/native.json) | [passed](../concurrency-05/discovery/gpt2/callers.json) | [passed](../concurrency-05/discovery/gpt2/tests.json) | [token-budget](../concurrency-05/discovery/gpt2/session.json) | 101,155 |
| [discovery/gpt3](../concurrency-05/discovery/gpt3/submission.patch) | [passed](../concurrency-05/discovery/gpt3/grade.json) | [passed](../concurrency-05/discovery/gpt3/concurrency.json) | [passed](../concurrency-05/discovery/gpt3/native.json) | [passed](../concurrency-05/discovery/gpt3/callers.json) | [ungraded](../concurrency-05/discovery/gpt3/tests.json) | [token-budget](../concurrency-05/discovery/gpt3/session.json) | 102,431 |
| [trusted/claude1](trusted/claude1/submission.patch) | [passed](trusted/claude1/grade.json) | [passed](trusted/claude1/concurrency.json) | [passed](trusted/claude1/native.json) | [passed](trusted/claude1/callers.json) | [passed](trusted/claude1/tests.json) | [token-budget](trusted/claude1/session.json) | 102,427 |
| [trusted/claude2](trusted/claude2/submission.patch) | [passed](trusted/claude2/grade.json) | [passed](trusted/claude2/concurrency.json) | [passed](trusted/claude2/native.json) | [passed](trusted/claude2/callers.json) | [passed](trusted/claude2/tests.json) | [token-budget](trusted/claude2/session.json) | 101,690 |
| [trusted/claude3](trusted/claude3/submission.patch) | [passed](trusted/claude3/grade.json) | [passed](trusted/claude3/concurrency.json) | [passed](trusted/claude3/native.json) | [passed](trusted/claude3/callers.json) | [passed](trusted/claude3/tests.json) | [token-budget](trusted/claude3/session.json) | 102,342 |
| [trusted/gpt1](trusted/gpt1/submission.patch) | [passed](trusted/gpt1/grade.json) | [passed](trusted/gpt1/concurrency.json) | [passed](trusted/gpt1/native.json) | [passed](trusted/gpt1/callers.json) | [passed](trusted/gpt1/tests.json) | [token-budget](trusted/gpt1/session.json) | 100,243 |
| [trusted/gpt2](trusted/gpt2/submission.patch) | [passed](trusted/gpt2/grade.json) | [passed](trusted/gpt2/concurrency.json) | [passed](trusted/gpt2/native.json) | [passed](trusted/gpt2/callers.json) | [ungraded](trusted/gpt2/tests.json) | [token-budget](trusted/gpt2/session.json) | 102,372 |
| [trusted/gpt3](trusted/gpt3/submission.patch) | [passed](trusted/gpt3/grade.json) | [passed](trusted/gpt3/concurrency.json) | [passed](trusted/gpt3/native.json) | [passed](trusted/gpt3/callers.json) | [passed](trusted/gpt3/tests.json) | [completed](trusted/gpt3/session.json) | 95,186 |
