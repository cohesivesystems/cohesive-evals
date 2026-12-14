# Named policy trials

Each configuration has three fresh turns. Medians are computed separately. See the [method and limitations](README.md).

| Provider | Condition | Recovery | Native | Suite | Completed | Charged | Uncached input | Output | Calls | Seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude | guides | 3/3 | 3/3 | 1/3 | 0/3 | 104,361 | 81,824 | 22,537 | 29 | 217 |
| Claude | example | 3/3 | 3/3 | 3/3 | 3/3 | 93,305 | 68,767 | 24,281 | 28 | 278 |
| GPT | guides | 3/3 | 3/3 | 3/3 | 1/3 | 100,609 | 74,732 | 18,769 | 43 | 494 |
| GPT | example | 3/3 | 3/3 | 3/3 | 2/3 | 95,280 | 69,801 | 20,899 | 48 | 529 |

## Individual observations

| Session | Recovery | Native | Suite | Stop | Charged | Uncached input | Output | Calls | Observed bytes | Missing lengths | Seconds |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [guides-claude1](guides-claude1) | [11/11](guides-claude1/grade.json) | [passed](guides-claude1/native.json) | [failed](guides-claude1/tests.json) | token-budget | 105,906 | 85,053 | 20,853 | 28 | 149,504 | 0 | 182 |
| [guides-claude2](guides-claude2) | [11/11](guides-claude2/grade.json) | [passed](guides-claude2/native.json) | [passed](guides-claude2/tests.json) | token-budget | 104,361 | 81,824 | 22,537 | 29 | 131,576 | 0 | 217 |
| [guides-claude3](guides-claude3) | [11/11](guides-claude3/grade.json) | [passed](guides-claude3/native.json) | [failed](guides-claude3/tests.json) | token-budget | 100,091 | 77,481 | 22,610 | 33 | 120,255 | 0 | 259 |
| [example-claude1](example-claude1) | [11/11](example-claude1/grade.json) | [passed](example-claude1/native.json) | [passed](example-claude1/tests.json) | completed | 93,533 | 69,252 | 24,281 | 29 | 100,295 | 0 | 284 |
| [example-claude2](example-claude2) | [11/11](example-claude2/grade.json) | [passed](example-claude2/native.json) | [passed](example-claude2/tests.json) | completed | 93,305 | 68,767 | 24,538 | 27 | 100,101 | 0 | 278 |
| [example-claude3](example-claude3) | [11/11](example-claude3/grade.json) | [passed](example-claude3/native.json) | [passed](example-claude3/tests.json) | completed | 84,844 | 63,670 | 21,174 | 28 | 93,242 | 0 | 229 |
| [guides-gpt1](guides-gpt1) | [11/11](guides-gpt1/grade.json) | [passed](guides-gpt1/native.json) | [passed](guides-gpt1/tests.json) | token-budget | 102,269 | 85,229 | 17,040 | 43 | 252,439 | 0 | 442 |
| [guides-gpt2](guides-gpt2) | [11/11](guides-gpt2/grade.json) | [passed](guides-gpt2/native.json) | [passed](guides-gpt2/tests.json) | completed | 75,309 | 56,540 | 18,769 | 37 | 187,125 | 1 | 494 |
| [guides-gpt3](guides-gpt3) | [11/11](guides-gpt3/grade.json) | [passed](guides-gpt3/native.json) | [passed](guides-gpt3/tests.json) | token-budget | 100,609 | 74,732 | 25,877 | 50 | 230,942 | 1 | 678 |
| [example-gpt1](example-gpt1) | [11/11](example-gpt1/grade.json) | [passed](example-gpt1/native.json) | [passed](example-gpt1/tests.json) | token-budget | 101,940 | 86,748 | 15,192 | 32 | 176,847 | 0 | 401 |
| [example-gpt2](example-gpt2) | [11/11](example-gpt2/grade.json) | [passed](example-gpt2/native.json) | [passed](example-gpt2/tests.json) | completed | 78,397 | 57,498 | 20,899 | 53 | 172,653 | 4 | 529 |
| [example-gpt3](example-gpt3) | [11/11](example-gpt3/grade.json) | [passed](example-gpt3/native.json) | [passed](example-gpt3/tests.json) | completed | 95,280 | 69,801 | 25,479 | 48 | 1,272,814 | 1 | 646 |
