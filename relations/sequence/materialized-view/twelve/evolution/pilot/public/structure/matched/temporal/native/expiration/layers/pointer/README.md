# Stage 22 · Does pointing to the owner rule help?

**Yes. With one instruction, Cohesive reviewers predicted 79 of 80
proposed owner sets exactly, up from 50 of 80.** All eight matched
comparisons improved, by two to four correct sets each. The application
sources, contracts, questions, SDK guide and answer key stayed identical.

The [protocol](protocol.md) specified exact proposed owner sets as the
primary outcome. The sole prompt addition was

> Before answering, consult the owner refresh rule in the “Optional expiration on a history lookup” section of SDK.md.

The guide already contained the [rule](../../native/guide.md). At a fixed
partition and start, a correction affects the union of the old and new
validity windows up to the next start. An insert, delete or move can
change the predecessor even during a gap.

## Results

| Eight fresh reviews per condition | Conventional C# | Cohesive | Cohesive with pointer |
|---|---:|---:|---:|
| Valid JSON | 6/8 | 8/8 | 8/8 |
| Exact proposed owner sets | 55/60 | 50/80 | 79/80 |
| Four stable rename cases | 23/24 | 12/32 | 32/32 |
| Other six events | 32/36 | 38/48 | 47/48 |
| Exact current owner sets | 60/60 | 75/80 | 80/80 |
| Current and proposed displays combined | 216/216 | 288/288 | 288/288 |
| Changed observations identified | 114/114 | 152/152 | 152/152 |
| Unchanged observations excluded | 54/54 | 72/72 | 72/72 |
| Entire answer correct | 3/8 | 0/8 | 7/8 |
| Charged tokens across all sessions | 72,132 | 29,968 | 41,542 |

The pointer cost an additional 11,574 charged tokens across eight reviews
(38.6%). Total effort remained 42.4% below conventional C#. Charged
tokens include uncached input and output. Conventional 4-1 and 3-2
returned string method calls inside JSON. They count toward effort and
whole-answer attempts. Their individual observations remain ungraded.

Twenty of the 29 additional correct predictions came from the four
renames. The only remaining pointed error was [event 4](../questions.md).
Reviewer 1-1 included C at time 20 when deleting a version starting at
22. The expected owners were DEKLP. Every valid answer classified which
observations would change correctly, even when the predicted sets differed.

| Starter and repeat | Conventional | Cohesive | With pointer | Paired gain out of 10 |
|---|---:|---:|---:|---:|
| 2-1 | 7 | 6 | 10 | +4 |
| 3-1 | 10 | 6 | 10 | +4 |
| 1-1 | 9 | 7 | 9 | +2 |
| 4-1 | — | 6 | 10 | +4 |
| 2-2 | 10 | 6 | 10 | +4 |
| 1-2 | 10 | 7 | 10 | +3 |
| 4-2 | 9 | 6 | 10 | +4 |
| 3-2 | — | 6 | 10 | +4 |

## Interpretation and limits

The exact sentence detector found the rule in 7/8 pointed sessions and
0/8 Cohesive controls. Manual inspection of Pointed-2-1 found the full
sentence split across numbered grep lines 322 and 323. The [archive](reviews.json)
retains the automated flag. All eight pointed sessions therefore had
the rule in command output. This establishes access, not comprehension.

The results support making this behavior easier to find at the AsOf call
site. A pointer both directs attention to ownership and asks reviewers to
retrieve the guide. This comparison cannot separate those effects, or show
that reviewers would discover new documentation unaided. The fresh
Cohesive control scored 50/80 versus 57/80 in the [earlier cohort](../README.md).
Use the contemporaneous pairs for comparison. These are repeated probes
on four inherited application pairs with one GPT model. They provide no
independent measurement of human comprehension or implementation quality.

## Evidence

Each block ran three isolated read-only reviewers concurrently in shuffled
order. The [manifest](reading.json) verifies the original stage 22 packets,
including the stage 21 applications used for comprehension, and the
single prompt difference. All 24 sessions completed with zero file changes.
No retries, implementation sessions or live database tests were needed.
Raw transcripts remain local. The [summary](summary.json) gives event-level
counts and paired differences. With the original read-only controller import
paths, run `python3.13 -B check_pointer.py` to verify the packet hashes
and recompute scores and totals offline.
