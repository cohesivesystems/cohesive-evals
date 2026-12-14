# C# author measurements

See the [definitions and interpretation](README.md). Means use three turns each and round independently. A dash means unreported.

## Means

| Stack | Author | opening | later | output | reasoning | charged | commands | lookup | execute | visible | missing | production | tests |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cohesive .NET | Claude | 2,448 | 76,962 | 21,498 | — | 100,908 | 28 | 98,233 | 8,216 | 126,128 | 0 | 101 | 62 |
| Cohesive .NET | GPT | 2,738 | 84,328 | 17,876 | 5,657 | 104,943 | 51 | 170,085 | 86,335 | 343,882 | 2 | 156 | 316 |
| Temporal .NET | Claude | 1,624 | 47,220 | 32,070 | — | 80,914 | 12 | 26,670 | 70 | 36,181 | 0 | 335 | 204 |
| Temporal .NET | GPT | 2,653 | 44,589 | 42,875 | 24,736 | 90,117 | 34 | 60,300 | 4,965 | 72,118 | 4 | 463 | 540 |
| Conventional .NET (Durable Task) | Claude | 1,630 | 45,017 | 28,317 | — | 74,964 | 11 | 32,145 | 2,728 | 39,635 | 0 | 313 | 202 |
| Conventional .NET (Durable Task) | GPT | 2,655 | 66,220 | 31,697 | 15,719 | 100,572 | 35 | 99,299 | 23,871 | 138,083 | 2 | 436 | 351 |

## Individual submissions

| Stack | Author | opening | later | output | reasoning | charged | commands | lookup | execute | visible | missing | production | tests |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cohesive .NET | [Claude 1](../../concurrency-02/cohesive/claude/submission.patch) | 4,538 | 78,081 | 18,518 | — | 101,137 | 22 | 103,400 | 12,639 | 134,492 | 0 | 111 | 0 |
| Cohesive .NET | [Claude 2](../../concurrency-03/cohesive/claude2/submission.patch) | 2,436 | 75,775 | 23,312 | — | 101,523 | 34 | 97,580 | 11,719 | 120,999 | 0 | 91 | 53 |
| Cohesive .NET | [Claude 3](../../concurrency-03/cohesive/claude3/submission.patch) | 370 | 77,029 | 22,665 | — | 100,064 | 28 | 93,720 | 289 | 122,892 | 0 | 102 | 132 |
| Cohesive .NET | [GPT 1](../../concurrency-02/cohesive/gpt/submission.patch) | 2,738 | 84,564 | 18,825 | 6,752 | 106,127 | 46 | 153,676 | 80,575 | 295,429 | 2 | 106 | 452 |
| Cohesive .NET | [GPT 2](../../concurrency-03/cohesive/gpt2/submission.patch) | 2,738 | 82,455 | 20,643 | 5,733 | 105,836 | 43 | 174,236 | 68,006 | 320,409 | 2 | 169 | 497 |
| Cohesive .NET | [GPT 3](../../concurrency-03/cohesive/gpt3/submission.patch) | 2,738 | 85,966 | 14,161 | 4,487 | 102,865 | 63 | 182,344 | 110,423 | 415,809 | 1 | 193 | 0 |
| Temporal .NET | [Claude 1](../../concurrency-04/temporal-dotnet/claude1/submission.patch) | 2,252 | 48,217 | 32,865 | — | 83,334 | 8 | 17,880 | 0 | 36,505 | 0 | 337 | 199 |
| Temporal .NET | [Claude 2](../../concurrency-04/temporal-dotnet/claude2/submission.patch) | 2,253 | 43,796 | 28,744 | — | 74,793 | 8 | 30,276 | 0 | 36,193 | 0 | 348 | 175 |
| Temporal .NET | [Claude 3](../../concurrency-04/temporal-dotnet/claude3/submission.patch) | 368 | 49,648 | 34,600 | — | 84,616 | 19 | 31,855 | 210 | 35,845 | 0 | 321 | 238 |
| Temporal .NET | [GPT 1](../../concurrency-04/temporal-dotnet/gpt1/submission.patch) | 2,653 | 28,418 | 44,452 | 24,345 | 75,523 | 41 | 66,507 | 9,065 | 77,028 | 7 | 427 | 516 |
| Temporal .NET | [GPT 2](../../concurrency-04/temporal-dotnet/gpt2/submission.patch) | 2,653 | 67,758 | 31,999 | 18,320 | 102,410 | 25 | 54,507 | 2,716 | 58,202 | 1 | 464 | 540 |
| Temporal .NET | [GPT 3](../../concurrency-04/temporal-dotnet/gpt3/submission.patch) | 2,653 | 37,590 | 52,174 | 31,543 | 92,417 | 37 | 59,887 | 3,113 | 81,124 | 4 | 499 | 563 |
| Conventional .NET (Durable Task) | [Claude 1](../../concurrency-02/conventional/claude/submission.patch) | 2,260 | 43,456 | 27,154 | — | 72,870 | 11 | 31,832 | 2,788 | 38,468 | 0 | 293 | 191 |
| Conventional .NET (Durable Task) | [Claude 2](../../concurrency-03/conventional/claude2/submission.patch) | 369 | 42,336 | 26,109 | — | 68,814 | 9 | 31,561 | 5,397 | 38,286 | 0 | 298 | 181 |
| Conventional .NET (Durable Task) | [Claude 3](../../concurrency-03/conventional/claude3/submission.patch) | 2,262 | 49,259 | 31,687 | — | 83,208 | 12 | 33,042 | 0 | 42,151 | 0 | 347 | 234 |
| Conventional .NET (Durable Task) | [GPT 1](../../concurrency-02/conventional/gpt/submission.patch) | 2,655 | 51,189 | 46,813 | 25,479 | 100,657 | 45 | 154,533 | 12,625 | 174,315 | 3 | 458 | 572 |
| Conventional .NET (Durable Task) | [GPT 2](../../concurrency-03/conventional/gpt2/submission.patch) | 2,655 | 65,411 | 32,176 | 13,660 | 100,242 | 37 | 59,960 | 40,241 | 120,289 | 2 | 419 | 480 |
| Conventional .NET (Durable Task) | [GPT 3](../../concurrency-03/conventional/gpt3/submission.patch) | 2,655 | 82,059 | 16,103 | 8,017 | 100,817 | 24 | 83,404 | 18,746 | 119,644 | 1 | 432 | 0 |
