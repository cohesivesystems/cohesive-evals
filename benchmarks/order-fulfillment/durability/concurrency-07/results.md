# Compact SDK documentation and automatic output limits

See the [design and interpretation](README.md). Each configuration has three fresh turns per model. Durability requires recovery, concurrent inventory and native effects. Independent also requires callers. Complete also requires the participant suite.

| Configuration | Model | Turns | Later input | Output | Charged | Cutoffs | Suite | Durability | Callers | Independent | Complete |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| trusted | Claude | 3 | 72,013 | 24,022 | 96,405 | 1 | 3 | 2 | 3 | 2 | 2 |
| trusted | GPT | 3 | 70,925 | 19,808 | 93,471 | 1 | 3 | 2 | 3 | 2 | 2 |
| trusted | Both | 6 | 71,469 | 21,915 | 94,938 | 2 | 6 | 4 | 6 | 4 | 4 |
| compact | Claude | 3 | 62,636 | 20,006 | 83,012 | 0 | 3 | 2 | 3 | 2 | 2 |
| compact | GPT | 3 | 68,319 | 21,599 | 92,656 | 2 | 3 | 2 | 3 | 2 | 2 |
| compact | Both | 6 | 65,478 | 20,802 | 87,834 | 2 | 6 | 4 | 6 | 4 | 4 |
| bounded | Claude | 3 | 66,430 | 25,023 | 91,821 | 0 | 3 | 3 | 3 | 3 | 3 |
| bounded | GPT | 3 | 74,057 | 20,193 | 96,988 | 1 | 3 | 1 | 3 | 1 | 1 |
| bounded | Both | 6 | 70,243 | 22,608 | 94,404 | 1 | 6 | 4 | 6 | 4 | 4 |
| combined | Claude | 3 | 72,823 | 25,832 | 99,025 | 2 | 3 | 2 | 3 | 2 | 2 |
| combined | GPT | 3 | 68,939 | 22,578 | 94,255 | 1 | 2 | 2 | 3 | 2 | 2 |
| combined | Both | 6 | 70,881 | 24,205 | 96,640 | 3 | 5 | 4 | 6 | 4 | 4 |

## Average differences

Each row subtracts the 12 turns without the factor from the 12 with it. Token columns compare means. Pass columns compare counts.

| Addition | Later input | Charged | Suite | Independent | Complete |
| --- | ---: | ---: | ---: | ---: | ---: |
| compact | -2,677 | -2,434 | -1 | +0 | +0 |
| bounded | +2,089 | +4,136 | -1 | +0 | +0 |

## Individual trials

| Submission | Recovery | Concurrent | Native | Callers | Suite | Stop | Charged |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| [trusted/claude1](trusted/claude1/submission.patch) | [passed](trusted/claude1/grade.json) | [passed](trusted/claude1/concurrency.json) | [passed](trusted/claude1/native.json) | [passed](trusted/claude1/callers.json) | [passed](trusted/claude1/tests.json) | [completed](trusted/claude1/session.json) | 90,608 |
| [trusted/claude2](trusted/claude2/submission.patch) | [passed](trusted/claude2/grade.json) | [behavior](trusted/claude2/concurrency.json) | [passed](trusted/claude2/native.json) | [passed](trusted/claude2/callers.json) | [passed](trusted/claude2/tests.json) | [completed](trusted/claude2/session.json) | 93,836 |
| [trusted/claude3](trusted/claude3/submission.patch) | [passed](trusted/claude3/grade.json) | [passed](trusted/claude3/concurrency.json) | [passed](trusted/claude3/native.json) | [passed](trusted/claude3/callers.json) | [passed](trusted/claude3/tests.json) | [token-budget](trusted/claude3/session.json) | 104,770 |
| [trusted/gpt1](trusted/gpt1/submission.patch) | [behavior](trusted/gpt1/grade.json) | [passed](trusted/gpt1/concurrency.json) | [passed](trusted/gpt1/native.json) | [passed](trusted/gpt1/callers.json) | [passed](trusted/gpt1/tests.json) | [completed](trusted/gpt1/session.json) | 92,841 |
| [trusted/gpt2](trusted/gpt2/submission.patch) | [passed](trusted/gpt2/grade.json) | [passed](trusted/gpt2/concurrency.json) | [passed](trusted/gpt2/native.json) | [passed](trusted/gpt2/callers.json) | [passed](trusted/gpt2/tests.json) | [token-budget](trusted/gpt2/session.json) | 100,229 |
| [trusted/gpt3](trusted/gpt3/submission.patch) | [passed](trusted/gpt3/grade.json) | [passed](trusted/gpt3/concurrency.json) | [passed](trusted/gpt3/native.json) | [passed](trusted/gpt3/callers.json) | [passed](trusted/gpt3/tests.json) | [completed](trusted/gpt3/session.json) | 87,343 |
| [compact/claude1](compact/claude1/submission.patch) | [passed](compact/claude1/grade.json) | [passed](compact/claude1/concurrency.json) | [passed](compact/claude1/native.json) | [passed](compact/claude1/callers.json) | [passed](compact/claude1/tests.json) | [completed](compact/claude1/session.json) | 72,033 |
| [compact/claude2](compact/claude2/submission.patch) | [behavior](compact/claude2/grade.json) | [behavior](compact/claude2/concurrency.json) | [passed](compact/claude2/native.json) | [passed](compact/claude2/callers.json) | [passed](compact/claude2/tests.json) | [completed](compact/claude2/session.json) | 87,493 |
| [compact/claude3](compact/claude3/submission.patch) | [passed](compact/claude3/grade.json) | [passed](compact/claude3/concurrency.json) | [passed](compact/claude3/native.json) | [passed](compact/claude3/callers.json) | [passed](compact/claude3/tests.json) | [completed](compact/claude3/session.json) | 89,510 |
| [compact/gpt1](compact/gpt1/submission.patch) | [passed](compact/gpt1/grade.json) | [passed](compact/gpt1/concurrency.json) | [passed](compact/gpt1/native.json) | [passed](compact/gpt1/callers.json) | [passed](compact/gpt1/tests.json) | [token-budget](compact/gpt1/session.json) | 101,015 |
| [compact/gpt2](compact/gpt2/submission.patch) | [startup](compact/gpt2/grade.json) | [passed](compact/gpt2/concurrency.json) | [passed](compact/gpt2/native.json) | [passed](compact/gpt2/callers.json) | [passed](compact/gpt2/tests.json) | [token-budget](compact/gpt2/session.json) | 100,501 |
| [compact/gpt3](compact/gpt3/submission.patch) | [passed](compact/gpt3/grade.json) | [passed](compact/gpt3/concurrency.json) | [passed](compact/gpt3/native.json) | [passed](compact/gpt3/callers.json) | [passed](compact/gpt3/tests.json) | [completed](compact/gpt3/session.json) | 76,452 |
| [bounded/claude1](bounded/claude1/submission.patch) | [passed](bounded/claude1/grade.json) | [passed](bounded/claude1/concurrency.json) | [passed](bounded/claude1/native.json) | [passed](bounded/claude1/callers.json) | [passed](bounded/claude1/tests.json) | [completed](bounded/claude1/session.json) | 94,125 |
| [bounded/claude2](bounded/claude2/submission.patch) | [passed](bounded/claude2/grade.json) | [passed](bounded/claude2/concurrency.json) | [passed](bounded/claude2/native.json) | [passed](bounded/claude2/callers.json) | [passed](bounded/claude2/tests.json) | [completed](bounded/claude2/session.json) | 84,652 |
| [bounded/claude3](bounded/claude3/submission.patch) | [passed](bounded/claude3/grade.json) | [passed](bounded/claude3/concurrency.json) | [passed](bounded/claude3/native.json) | [passed](bounded/claude3/callers.json) | [passed](bounded/claude3/tests.json) | [completed](bounded/claude3/session.json) | 96,686 |
| [bounded/gpt1](bounded/gpt1/submission.patch) | [startup](bounded/gpt1/grade.json) | [passed](bounded/gpt1/concurrency.json) | [passed](bounded/gpt1/native.json) | [passed](bounded/gpt1/callers.json) | [passed](bounded/gpt1/tests.json) | [token-budget](bounded/gpt1/session.json) | 143,750 |
| [bounded/gpt2](bounded/gpt2/submission.patch) | [passed](bounded/gpt2/grade.json) | [passed](bounded/gpt2/concurrency.json) | [passed](bounded/gpt2/native.json) | [passed](bounded/gpt2/callers.json) | [passed](bounded/gpt2/tests.json) | [completed](bounded/gpt2/session.json) | 78,317 |
| [bounded/gpt3](bounded/gpt3/submission.patch) | [passed](bounded/gpt3/grade.json) | [behavior](bounded/gpt3/concurrency.json) | [passed](bounded/gpt3/native.json) | [passed](bounded/gpt3/callers.json) | [passed](bounded/gpt3/tests.json) | [completed](bounded/gpt3/session.json) | 68,896 |
| [combined/claude1](combined/claude1/submission.patch) | [behavior](combined/claude1/grade.json) | [passed](combined/claude1/concurrency.json) | [passed](combined/claude1/native.json) | [passed](combined/claude1/callers.json) | [passed](combined/claude1/tests.json) | [token-budget](combined/claude1/session.json) | 100,099 |
| [combined/claude2](combined/claude2/submission.patch) | [passed](combined/claude2/grade.json) | [passed](combined/claude2/concurrency.json) | [passed](combined/claude2/native.json) | [passed](combined/claude2/callers.json) | [passed](combined/claude2/tests.json) | [token-budget](combined/claude2/session.json) | 100,291 |
| [combined/claude3](combined/claude3/submission.patch) | [passed](combined/claude3/grade.json) | [passed](combined/claude3/concurrency.json) | [passed](combined/claude3/native.json) | [passed](combined/claude3/callers.json) | [passed](combined/claude3/tests.json) | [completed](combined/claude3/session.json) | 96,686 |
| [combined/gpt1](combined/gpt1/submission.patch) | [passed](combined/gpt1/grade.json) | [passed](combined/gpt1/concurrency.json) | [passed](combined/gpt1/native.json) | [passed](combined/gpt1/callers.json) | [passed](combined/gpt1/tests.json) | [completed](combined/gpt1/session.json) | 92,109 |
| [combined/gpt2](combined/gpt2/submission.patch) | [startup](combined/gpt2/grade.json) | [passed](combined/gpt2/concurrency.json) | [passed](combined/gpt2/native.json) | [passed](combined/gpt2/callers.json) | [test build](combined/gpt2/tests.json) | [token-budget](combined/gpt2/session.json) | 107,993 |
| [combined/gpt3](combined/gpt3/submission.patch) | [passed](combined/gpt3/grade.json) | [passed](combined/gpt3/concurrency.json) | [passed](combined/gpt3/native.json) | [passed](combined/gpt3/callers.json) | [passed](combined/gpt3/tests.json) | [completed](combined/gpt3/session.json) | 82,664 |
