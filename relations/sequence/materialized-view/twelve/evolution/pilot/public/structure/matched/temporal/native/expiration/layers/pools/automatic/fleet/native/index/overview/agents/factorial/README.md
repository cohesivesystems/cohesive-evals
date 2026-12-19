# Stage 24 · Where should the SDK index live?

**All 16 authors given the index through AGENTS.md used IncrementalGroups.**
Three of eight used it with the project comment alone and zero of eight
with neither. Automatic delivery worked equally well with and without
the comment. I would keep the automatic index and treat the project
comment as optional.

Both automatic groups added 72–75% fewer lines than conventional C#.
Their charged tokens ranged from 7.1% below to 7.9% above conventional.
The combined group beat conventional on tokens in four of eight blocks
and had a higher median. The strongest result is consistent adoption
and less application code. This task does not establish a general token
advantage or a difference in escaped defects.

[Protocol](protocol.md) · [Manifest](manifest.json) · [Delivery](delivery.json) · [Discovery](adoption.json) · [Scores and submissions](results/results.json) · [Measurements](measurements.json) · [First requests](initial_usage.json) · [Matched totals](summary.json)

## Results

All 40 drafts and 40 finals passed the 95 independent checks and reopen.
No participant changed production code after the draft. All 20 executable
sessions recorded a successful scratch run. Each row covers eight authors.
Lines and methods are production additions against each starter. No lines
were removed and no existing methods edited or deleted. KiB is median
allocation across 256 updates with snapshots per final implementation.
Writing and verification are charged tokens summed over each phase.

| Group | Draft passes | Final passes | Lines | Methods | KiB | Writing | Verification | Charged | Median charged |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Conventional | 8 | 8 | 717 | 44 | 312.0 | 77,479 | 24,080 | 101,559 | 11,532.0 |
| Plain | 8 | 8 | 765 | 40 | 218.0 | 58,183 | 20,969 | 79,152 | 10,256.0 |
| Comment | 8 | 8 | 523 | 39 | 214.0 | 68,414 | 35,171 | 103,585 | 13,288.5 |
| Automatic | 8 | 8 | 180 | 24 | 214.0 | 85,233 | 24,334 | 109,567 | 12,850.0 |
| Both | 8 | 8 | 200 | 24 | 214.0 | 72,547 | 21,771 | 94,318 | 11,968.5 |

## What the authors saw

The [dashboard requirement](../../../../../requirement.md) asks authors to
maintain per-pool assignment counts, distinct equipment and type names,
and missing-name counts when a load changes. We used four matched stage
23 application pairs twice, once with build-only verification and once
with executable verification. Each block launched five fresh GPT-6.2 Sol
sessions concurrently in rotating order. Each session had 45 minutes
and 60,000 charged tokens. No sessions were replaced.

The two factors were a project XML comment containing the [index](../../../index.md)
and guide pointer, and automatic delivery of just the same eight entries
via AGENTS.md. Plain had neither. Conventional C# had neither and serves
as an external benchmark. Within each stack the task prompt, starter,
dependencies and all other packet bytes matched the native study. There
was no project README. The full SDK guide was available to every Cohesive
author.

The controller checked the instruction path and digest before each first
turn. All 16 automatic threads reported only `/work/AGENTS.md`. The other
24 reported no project instructions. Three system-skill installation errors
appeared in controller output. All 40 sessions completed, and all delivery
checks and token reconciliations passed.

| Evidence during drafting | Plain | Comment | Automatic | Both |
|---|---:|---:|---:|---:|
| Loaded AGENTS.md | 0 | 0 | 8 | 8 |
| Project opening tag in command output | 7 | 3 | 8 | 8 |
| Complete aggregation entry in output before first edit | 0 | 3 | 1 | 8 |
| Guide example and SDK type XML before first edit | 0 | 3 | 8 | 8 |
| IncrementalGroups in draft and final | 0 | 3 | 8 | 8 |

The three comment-only authors who retrieved the entry all used the API.
The other five implemented counters manually. In the
[prior comparison](../README.md), all eight comment-only authors retrieved
the entry and seven used it. Retrieval varies even with identical packets.
Command output is evidence of exposure, not a direct measure of attention.
The automatic-only group could also print AGENTS.md through shell commands.

In all 19 SDK implementations, authors delegated replacement and snapshot
projection and used two distinct counts and a conditional count. The other
21 maintained counters themselves. Review of added loops and queries found
no full-fleet rescan. For example, compare the same parent's
[comment-only](results/Comment-2-1-final.cs),
[automatic-only](results/Automatic-2-1-final.cs) and
[conventional](results/Conventional-2-1-final.cs) submissions.

## Matched effects

Each entry averages the within-block differences across the eight groups.
Adoption is in percentage points. The last row subtracts the comment
effect without automatic context from the comment effect with it.
Conventional C# is outside these contrasts. Every group was at the
correctness ceiling.

| Change | Adoption (pp) | Lines | First uncached | Later uncached | Output | Charged |
|---|---:|---:|---:|---:|---:|---:|
| Comment − Plain | 37.5 | -30.2 | +0.0 | +3,258.0 | -203.9 | +3,054.1 |
| Both − Automatic | 0 | +2.5 | -832.0 | -1,094.1 | +20.0 | -1,906.1 |
| Automatic − Plain | 100 | -73.1 | +991.0 | +3,499.5 | -688.6 | +3,801.9 |
| Both − Comment | 62.5 | -40.4 | +159.0 | -852.6 | -464.8 | -1,158.4 |
| Interaction | -37.5 | +32.8 | -832.0 | -4,352.1 | +223.9 | -4,960.2 |

Adding the comment increased charged use in every plain block. With
automatic context the comment reduced charges in seven of eight blocks.
The difference in these effects averaged 4,960 tokens per session. Later
uncached input accounted for 4,352 tokens of that difference. With only
four independent starter pairs, shared provider caching and concurrent
sessions, treat this as a pattern to retest. The adoption interaction
also reflects the ceiling of 100% adoption in both automatic groups.

## Cache reuse

Reuse divides total cached input by total input for each interval.
Charged tokens equal uncached input plus output. These are observed
counters with no adjustment for which requests hit the cache.

### Whole sessions

| Group | Input | Cached | Uncached | Output | Charged | Reuse |
|---|---:|---:|---:|---:|---:|---:|
| Conventional | 1,769,407 | 1,684,995 | 84,412 | 17,147 | 101,559 | 95.23% |
| Plain | 1,561,740 | 1,499,500 | 62,240 | 16,912 | 79,152 | 96.01% |
| Comment | 1,906,934 | 1,818,630 | 88,304 | 15,281 | 103,585 | 95.37% |
| Automatic | 1,890,059 | 1,791,895 | 98,164 | 11,403 | 109,567 | 94.81% |
| Both | 1,868,083 | 1,785,328 | 82,755 | 11,563 | 94,318 | 95.57% |

### First requests

| Group | Input | Cached | Uncached | Output | Charged | Reuse |
|---|---:|---:|---:|---:|---:|---:|
| Conventional | 135,432 | 133,120 | 2,312 | 560 | 2,872 | 98.29% |
| Plain | 134,528 | 133,120 | 1,408 | 616 | 2,024 | 98.95% |
| Comment | 134,528 | 133,120 | 1,408 | 620 | 2,028 | 98.95% |
| Automatic | 135,800 | 126,464 | 9,336 | 736 | 10,072 | 93.13% |
| Both | 135,800 | 133,120 | 2,680 | 701 | 3,381 | 98.03% |

The automatic context added 159 input tokens per opening request.
All 40 openings reused 16,640 tokens except Automatic-2-1, which reused
9,984. That single difference accounts for 6,656 of the 15,249 additional
charged tokens in Automatic relative to Both. The two conditions had
identical first-request input lengths. The difference in observed cache
reuse cannot be attributed to a fixed cost of either file.

### All subsequent requests including verification

| Group | Input | Cached | Uncached | Output | Charged | Reuse |
|---|---:|---:|---:|---:|---:|---:|
| Conventional | 1,633,975 | 1,551,875 | 82,100 | 16,587 | 98,687 | 94.98% |
| Plain | 1,427,212 | 1,366,380 | 60,832 | 16,296 | 77,128 | 95.74% |
| Comment | 1,772,406 | 1,685,510 | 86,896 | 14,661 | 101,557 | 95.10% |
| Automatic | 1,754,259 | 1,665,431 | 88,828 | 10,667 | 99,495 | 94.94% |
| Both | 1,732,283 | 1,652,208 | 80,075 | 10,862 | 90,937 | 95.38% |

## Matched blocks

Each cell gives charged tokens / production lines added. A star indicates
SDK aggregation. Exercise includes executable verification.

| Parent / repeat | Verification | Conventional | Plain | Comment | Automatic | Both |
|---|---:|---:|---:|---:|---:|---:|
| 2 / 1 | exercise | 13,297 / 81 | 10,534 / 94 | 16,111 / 72 | 21,631 / 21 ★ | 11,633 / 26 ★ |
| 3 / 1 | build | 9,646 / 94 | 10,922 / 87 | 11,010 / 98 | 10,381 / 26 ★ | 13,698 / 26 ★ |
| 1 / 1 | exercise | 17,616 / 95 | 9,978 / 105 | 12,992 / 76 | 14,200 / 22 ★ | 13,814 / 22 ★ |
| 4 / 1 | build | 15,759 / 88 | 8,637 / 97 | 13,585 / 26 ★ | 9,417 / 21 ★ | 9,413 / 26 ★ |
| 2 / 2 | build | 10,953 / 95 | 7,822 / 98 | 9,381 / 26 ★ | 12,954 / 26 ★ | 11,214 / 26 ★ |
| 1 / 2 | build | 11,224 / 87 | 8,157 / 88 | 12,012 / 92 | 12,088 / 22 ★ | 9,896 / 22 ★ |
| 4 / 2 | exercise | 11,520 / 84 | 11,515 / 96 | 14,202 / 107 | 16,150 / 21 ★ | 12,346 / 26 ★ |
| 3 / 2 | exercise | 11,544 / 93 | 11,587 / 100 | 14,292 / 26 ★ | 12,746 / 21 ★ | 12,304 / 26 ★ |

## Reproduction

Use the [previous environment](../README.md) with this directory and
its parent first on the Python path. Point the previous-run argument
at the original native counts run and use its locked feed. Run
`factorial_study.py prepare` in a fresh output directory and compare the
manifest with the seal. Use `validate` and `probe` to check the files and
all five delivery configurations before any model turn. The prior controller
configuration disables project documents by default. The two automatic
cells enable a 1,024-byte limit for the 625-byte file.

For a separately authorized repeat use `live`, `grade` and `export`.
Copy the exported results directory into a fresh analysis checkout.
Run `factorial_results.py` with the local run directory as its argument
to collect the counters, delivery and source evidence. Run
`check_factorial.py` to verify the archive without model or database access.
Raw logs and prompt packets stay local.
