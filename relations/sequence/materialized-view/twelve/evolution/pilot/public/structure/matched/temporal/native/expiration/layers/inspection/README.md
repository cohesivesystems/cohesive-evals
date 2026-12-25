# Stage 22 · Can reviewers find the owner rule unaided?

**No reviewer opened the new guide or plan description.** Making both
available alongside the application did not improve ownership predictions
under the original read-only prompt. All 24 sessions completed with valid
answers, with no changes to application code, contracts or questions.

| Eight fresh reviews per condition | Conventional C# | Original Cohesive | Revised guide + plan |
|---|---:|---:|---:|
| Exact proposed owner sets | 69/80 | 62/80 | 50/80 |
| Stable renames (events 1, 2, 5, 9) | 28/32 | 20/32 | 11/32 |
| Other proposed events | 41/48 | 42/48 | 39/48 |
| Current owner sets | 80/80 | 77/80 | 75/80 |
| Current and proposed displays | 288/288 | 288/288 | 288/288 |
| Changed observations identified | 152/152 | 152/152 | 152/152 |
| Unchanged observations excluded | 72/72 | 72/72 | 72/72 |
| Entire answer correct | 4/8 | 3/8 | 0/8 |
| Charged tokens | 71,371 | 29,741 | 30,355 |

The revised condition scored 12 fewer correct owner sets across 80
predictions, a 15 percentage point difference. Four paired scores were
lower and four tied. Nine of the 12 lost predictions involved renaming a
version without changing its dates. Every reviewer recognized which
observations would change. Predicting the actual owners was harder.

| Starter and repeat | Conventional | Original | Revised | Revised minus original |
|---|---:|---:|---:|---:|
| 2-1 | 7 | 10 | 6 | −4 |
| 3-1 | 10 | 6 | 6 | 0 |
| 1-1 | 10 | 7 | 6 | −1 |
| 4-1 | 5 | 10 | 7 | −3 |
| 2-2 | 9 | 10 | 6 | −4 |
| 1-2 | 8 | 6 | 6 | 0 |
| 4-2 | 10 | 7 | 7 | 0 |
| 3-2 | 10 | 6 | 6 | 0 |

## What reviewers saw

The [question](../questions.md) starts by naming Search.cs and Contract.cs.
All eight revised reviewers attempted a ripgrep search for those filenames.
Ripgrep was unavailable. They recovered with a filename-specific find and
read those two files with cat. None listed the directory or searched for
SDK.md or Search.plan.txt. Local command inspection confirmed the automated
retrieval flags. No owner-rule excerpt appeared in either Cohesive condition.

The [earlier pointer experiment](../pointer/README.md) scored 79/80
after explicitly directing reviewers to SDK.md. The original Cohesive
controls scored 50/80 then and 62/80 here. With only four application
pairs and two repeats, variation across fresh sessions matters. The lower
score here does not show that reading the new materials harms comprehension.
This measures discovery under a prompt naming two files. It does not test
IDE tooltips, interactive API use, or human reviewers.

A useful next control would deliver the generated explanation alongside
the relevant AsOf call in a read-only source view. Keep the underlying
source and questions unchanged. Compare against an identical viewer with
no annotation and measure whether the text reached the reviewer.

## SDK and evidence

[SDK commit 553f5a2b](https://github.com/cohesivesystems/cohesive/commit/553f5a2b3871c1c51e67b2adca9fc76a05bfd68d)
adds XML documentation to both AsOf overloads and exposes partition pairs,
time selectors and owner rules through InspectAsOf(). The [generator](generate.sh)
compiled each inherited stage 21 application against the new Relations
assembly. The [inspection program](Inspect.cs.txt) used only its public
LoadSearch.Plan. No data or running service was needed. All four generated
[descriptions](Search.plan.txt) were identical and refer only to the
existing relationship. Each revised packet adds that file and prepends
the [new documentation](guide.md) to SDK.md. No binaries were supplied.

The [protocol](protocol.md) and [manifest](reading.json) preserve the
stage 22 questions, answers, model, limits and original control hashes.
Each block ran three independent read-only sessions in shuffled order.
Charged tokens count uncached input plus output. The [scores](reviews.json)
retain all answers and retrieval flags. The [summary](summary.json)
includes per-event results. Raw transcripts remain local.

With the existing review and pointer controller import paths, run
`python3.13 -B check_discovery.py` to check archived inputs and recompute
the scores. To regenerate the plan, pass generate.sh the original reading
packet directory, implementation packet directory, absolute local feed
directory and a fresh build output directory, in that order.
