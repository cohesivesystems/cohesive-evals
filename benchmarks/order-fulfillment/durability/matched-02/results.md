# Verified durability sessions

Each row below summarizes three independent turns. Recovery requires all eleven cases. Native requires separate completed activities on both paths. Joint requires both. The submitted suite is scored separately. The [comparison notes](README.md) describe the controls.

| Stack | Model | Recovery | Native | Joint | Suite | Median charged tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Cohesive .NET | Claude | 3/3 | 3/3 | 3/3 | 3/3 | 101,535 |
| Cohesive .NET | GPT | 3/3 | 3/3 | 3/3 | 3/3 | 93,519 |
| Conventional .NET | Claude | 3/3 | 3/3 | 3/3 | 3/3 | 84,828 |
| Conventional .NET | GPT | 1/3 | 3/3 | 1/3 | 3/3 | 78,118 |
| Temporal | Claude | 3/3 | 3/3 | 3/3 | 2/3 | 53,555 |
| Temporal | GPT | 3/3 | 3/3 | 3/3 | 3/3 | 59,231 |
| Effect | Claude | 2/3 | 2/3 | 2/3 | 1/3 | 86,966 |
| Effect | GPT | 3/3 | 3/3 | 3/3 | 3/3 | 90,130 |
| Alchemy Domain | Claude | 3/3 | 3/3 | 3/3 | 3/3 | 90,192 |
| Alchemy Domain | GPT | 3/3 | 3/3 | 3/3 | 3/3 | 76,801 |

## Budget breakdown

Medians of three turns per row. Opening and later input exclude cached tokens. Each median is computed separately, so columns may not sum to the median charge. Commands count recorded shell outcomes. Nonzero exits can include ordinary probes.

| Stack | Model | Uncached input | Opening | Later | Output | Commands | Nonzero |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cohesive .NET | Claude | 80,761 | 1,913 | 78,991 | 20,915 | 31 | 0 |
| Cohesive .NET | GPT | 70,604 | 2,434 | 68,170 | 22,915 | 41 | 10 |
| Conventional .NET | Claude | 53,785 | 1,960 | 51,825 | 31,043 | 14 | 1 |
| Conventional .NET | GPT | 52,719 | 2,470 | 50,249 | 19,581 | 28 | 4 |
| Temporal | Claude | 35,032 | 2,543 | 32,489 | 18,523 | 7 | 0 |
| Temporal | GPT | 41,845 | 2,247 | 39,598 | 17,663 | 17 | 2 |
| Effect | Claude | 61,025 | 2,499 | 59,511 | 22,711 | 20 | 1 |
| Effect | GPT | 68,761 | 2,213 | 66,548 | 21,369 | 22 | 3 |
| Alchemy Domain | Claude | 66,323 | 1,558 | 64,765 | 23,869 | 19 | 1 |
| Alchemy Domain | GPT | 59,133 | 2,234 | 56,899 | 17,264 | 19 | 3 |

## Evidence by turn

| Stack | Session | Recovery | Native | Suite | Stop | Charged tokens |
| --- | --- | --- | --- | --- | --- | ---: |
| Cohesive .NET | [Claude 1](../claude-01/run) | [11/11](../claude-01/claude.json) | [passed](../native-history-01/claude/cohesive.json) | [passed](../claude-01/claude.json) | token-budget | 101,819 |
| Cohesive .NET | [Claude 2](../matched-02/cohesive/claude2) | [11/11](../matched-02/cohesive/claude2/grade.json) | [passed](../matched-02/cohesive/claude2/native.json) | [passed](../matched-02/cohesive/claude2/tests.json) | token-budget | 100,443 |
| Cohesive .NET | [Claude 3](../matched-02/cohesive/claude3) | [11/11](../matched-02/cohesive/claude3/grade.json) | [passed](../matched-02/cohesive/claude3/native.json) | [passed](../matched-02/cohesive/claude3/tests.json) | token-budget | 101,535 |
| Cohesive .NET | [GPT 1](../test-contract-01/run) | [11/11](../claude-01/gpt.json) | [passed](../native-history-01/gpt/cohesive.json) | [passed](../claude-01/gpt.json) | token-budget | 100,779 |
| Cohesive .NET | [GPT 2](../matched-02/cohesive/gpt2) | [11/11](../matched-02/cohesive/gpt2/grade.json) | [passed](../matched-02/cohesive/gpt2/native.json) | [passed](../matched-02/cohesive/gpt2/tests.json) | completed | 84,344 |
| Cohesive .NET | [GPT 3](../matched-02/cohesive/gpt3) | [11/11](../matched-02/cohesive/gpt3/grade.json) | [passed](../matched-02/cohesive/gpt3/native.json) | [passed](../matched-02/cohesive/gpt3/tests.json) | completed | 93,519 |
| Conventional .NET | [Claude 1](../claude-02/conventional) | [11/11](../claude-02/conventional/grade.json) | [passed](../native-history-01/claude/conventional.json) | [passed](../claude-02/conventional/tests.json) | completed | 91,802 |
| Conventional .NET | [Claude 2](../matched-02/conventional/claude2) | [11/11](../matched-02/conventional/claude2/grade.json) | [passed](../matched-02/conventional/claude2/native.json) | [passed](../matched-02/conventional/claude2/tests.json) | completed | 84,828 |
| Conventional .NET | [Claude 3](../matched-02/conventional/claude3) | [11/11](../matched-02/conventional/claude3/grade.json) | [passed](../matched-02/conventional/claude3/native.json) | [passed](../matched-02/conventional/claude3/tests.json) | completed | 66,732 |
| Conventional .NET | [GPT 1](../matched-01/conventional) | [11/11](../matched-01/conventional/grade.json) | [passed](../native-history-01/gpt/conventional.json) | [passed](../matched-01/conventional/tests.json) | completed | 90,443 |
| Conventional .NET | [GPT 2](../matched-02/conventional/gpt2) | [10/11](../matched-02/conventional/gpt2/grade.json) | [passed](../matched-02/conventional/gpt2/native.json) | [passed](../matched-02/conventional/gpt2/tests.json) | completed | 78,118 |
| Conventional .NET | [GPT 3](../matched-02/conventional/gpt3) | [10/11](../matched-02/conventional/gpt3/grade.json) | [passed](../matched-02/conventional/gpt3/native.json) | [passed](../matched-02/conventional/gpt3/tests.json) | completed | 68,371 |
| Temporal | [Claude 1](../claude-02/conventional-typescript) | [11/11](../claude-02/conventional-typescript/grade.json) | [passed](../native-history-01/claude/conventional-typescript.json) | [passed](../claude-02/conventional-typescript/tests.json) | completed | 53,555 |
| Temporal | [Claude 2](../matched-02/conventional-typescript/claude2) | [11/11](../matched-02/conventional-typescript/claude2/grade.json) | [passed](../matched-02/conventional-typescript/claude2/native.json) | [failed](../matched-02/conventional-typescript/claude2/tests.json) | completed | 48,744 |
| Temporal | [Claude 3](../matched-02/conventional-typescript/claude3) | [11/11](../matched-02/conventional-typescript/claude3/grade.json) | [passed](../matched-02/conventional-typescript/claude3/native.json) | [passed](../matched-02/conventional-typescript/claude3/tests.json) | completed | 56,870 |
| Temporal | [GPT 1](../matched-01/conventional-typescript) | [11/11](../matched-01/conventional-typescript/grade.json) | [passed](../native-history-01/gpt/conventional-typescript.json) | [passed](../matched-01/conventional-typescript/tests.json) | completed | 59,231 |
| Temporal | [GPT 2](../matched-02/conventional-typescript/gpt2) | [11/11](../matched-02/conventional-typescript/gpt2/grade.json) | [passed](../matched-02/conventional-typescript/gpt2/native.json) | [passed](../matched-02/conventional-typescript/gpt2/tests.json) | completed | 57,455 |
| Temporal | [GPT 3](../matched-02/conventional-typescript/gpt3) | [11/11](../matched-02/conventional-typescript/gpt3/grade.json) | [passed](../matched-02/conventional-typescript/gpt3/native.json) | [passed](../matched-02/conventional-typescript/gpt3/tests.json) | completed | 60,406 |
| Effect | [Claude 1](../claude-02/effect) | [10/11](../claude-02/effect/grade.json) | [failed](../native-history-01/claude/effect.json) | [passed](../claude-02/effect/tests.json) | completed | 86,966 |
| Effect | [Claude 2](../effect-repeat-01/claude2) | [11/11](../effect-repeat-01/claude2/grade.json) | [passed](../effect-repeat-01/claude2/native.json) | [failed](../effect-repeat-01/claude2/tests.json) | completed | 90,441 |
| Effect | [Claude 3](../effect-repeat-01/claude3) | [11/11](../effect-repeat-01/claude3/grade.json) | [passed](../effect-repeat-01/claude3/native.json) | [failed](../effect-repeat-01/claude3/tests.json) | completed | 78,939 |
| Effect | [GPT 1](../matched-01/effect) | [11/11](../matched-01/effect/grade.json) | [passed](../native-history-01/gpt/effect.json) | [passed](../matched-01/effect/tests.json) | token-budget | 100,078 |
| Effect | [GPT 2](../effect-repeat-01/gpt2) | [11/11](../effect-repeat-01/gpt2/grade.json) | [passed](../effect-repeat-01/gpt2/native.json) | [passed](../effect-repeat-01/gpt2/tests.json) | completed | 90,130 |
| Effect | [GPT 3](../effect-repeat-01/gpt3) | [11/11](../effect-repeat-01/gpt3/grade.json) | [passed](../effect-repeat-01/gpt3/native.json) | [passed](../effect-repeat-01/gpt3/tests.json) | completed | 78,125 |
| Alchemy Domain | [Claude 1](../claude-02/alchemy) | [11/11](../claude-02/alchemy/grade.json) | [passed](../native-history-01/claude/alchemy.json) | [passed](../claude-02/alchemy/tests.json) | completed | 95,203 |
| Alchemy Domain | [Claude 2](../matched-02/alchemy/claude2) | [11/11](../matched-02/alchemy/claude2/grade.json) | [passed](../matched-02/alchemy/claude2/native.json) | [passed](../matched-02/alchemy/claude2/tests.json) | completed | 90,192 |
| Alchemy Domain | [Claude 3](../matched-02/alchemy/claude3) | [11/11](../matched-02/alchemy/claude3/grade.json) | [passed](../matched-02/alchemy/claude3/native.json) | [passed](../matched-02/alchemy/claude3/tests.json) | completed | 80,132 |
| Alchemy Domain | [GPT 1](../matched-01/alchemy) | [11/11](../matched-01/alchemy/grade.json) | [passed](../native-history-01/gpt/alchemy.json) | [passed](../matched-01/alchemy/tests.json) | completed | 76,801 |
| Alchemy Domain | [GPT 2](../matched-02/alchemy/gpt2) | [11/11](../matched-02/alchemy/gpt2/grade.json) | [passed](../matched-02/alchemy/gpt2/native.json) | [passed](../matched-02/alchemy/gpt2/tests.json) | completed | 78,369 |
| Alchemy Domain | [GPT 3](../matched-02/alchemy/gpt3) | [11/11](../matched-02/alchemy/gpt3/grade.json) | [passed](../matched-02/alchemy/gpt3/native.json) | [passed](../matched-02/alchemy/gpt3/tests.json) | completed | 72,924 |
