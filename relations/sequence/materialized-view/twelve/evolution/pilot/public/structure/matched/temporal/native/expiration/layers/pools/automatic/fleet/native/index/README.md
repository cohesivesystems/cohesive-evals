# Stage 24 · SDK capability index

[Protocol](protocol.md) · [Index](index.md) · [Sealed inputs](manifest.json) · [Previous comparison](../README.md)

In the previous run, six of eight Cohesive draft sessions returned the
project opening tag in command output. None returned the grouped-count
guide section or used the API. This repeat places the eight entries from
the [package README](https://github.com/cohesivesystems/cohesive/blob/19081b040ce58f2ae08c6b6631edc36787f82c6e/src/Cohesive.Relations/README.md#sdk-capability-index)
in a comment at the top of the supplied Cohesive project. They cover
joins, history, collections, projection, counts, preview, binding and
publication. The host supplies this comment. Installing the package
does not rewrite a consumer's project.

## The timing of discovery

**Five of eight Cohesive authors used IncrementalGroups, up from zero
of eight on the same SDK without the project index.** In this run the
five authors whose draft commands returned the grouped-count entry
all went on to retrieve the stock example and SDK XML before the first
recorded edit. The other three received the entry only during
verification, after writing their own aggregation code. None switched.

| First recorded entry exposure | Sessions | Guide example retrieved | API used in final | Added lines, Cohesive / matched C# |
|---|---:|---:|---:|---:|
| Draft | 5 | 5 | 5 | 120 / 429 |
| Verification | 3 | 0 | 0 | 271 / 251 |

[Discovery observations](adoption.json) · [Paired results](summary.json) · [Submissions and scores](results/results.json) · [Measurements](measurements.json)

Only two drafts returned the guide section heading. Three more
searched from the API name below that heading. The original heading
measure is retained. Supplementary flags check for the two stock example
calls together, the type's XML documentation and whether these appeared
before the first recorded file change. These observations measure what
tools returned. They cannot tell us whether an author read every line.

The contrast is visible even for the same starter. For parent 3 the
[first Cohesive author](results/Cohesive-3-1-final.cs) used 21 lines to
declare the counts and forward replacements. The [second author](results/Cohesive-3-2-final.cs)
wrote 87 lines, including the frequency tables. They also had different
verification conditions. Authors chose which files to inspect, and the
previous cohort ran separately. Neither comparison isolates a causal
effect of early exposure.

## Matched effort

The 16 fresh GPT-6.2 Sol sessions covered four stage 23 starter pairs
twice, with one build-only and one executable verification turn per
starter. The original 45-minute and 60,000 charged-token limits applied.
No attempts were replaced. A controller warning about installing skills
appeared in the last wave. All sessions completed, both checkpoints
were sealed and all eight executable sessions recorded a successful
scratch run. No production draft changed during verification.

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Drafts passing all 95 checks and reopening | 8/8 | 8/8 |
| Finals passing all 95 checks and reopening | 8/8 | 8/8 |
| Median allocation per 256 updates and snapshots | 304 KiB | 214 KiB |
| Methods added | 39 | 31 |
| Existing methods edited or removed | 0 | 0 |
| Draft uncached input | 86,716 | 65,141 |
| Draft output | 9,926 | 6,975 |
| Verification uncached input | 22,490 | 21,233 |
| Verification output | 7,312 | 7,172 |
| Total charged tokens | 126,444 | 100,521 |
| Median per session | 15,206.5 | 11,872 |
| Production lines added | 680 | 391 |
| Production lines removed | 0 | 0 |

Cohesive used **20.5% fewer charged tokens** and **42.5% fewer production
lines**. Token use was lower in all eight pairs, including the three
hand-written Cohesive solutions. The shorter starters and reading
patterns can contribute to that difference. Cohesive accounts for 391
application lines, excluding the shared SDK and the supplied comment.
The five SDK users added 21–26 lines each, versus 78–106 for the
hand-written Cohesive solutions.

| Parent / repeat | Verification | First entry | Tokens, C# / Cohesive | Added lines, C# / Cohesive |
|---|---|---|---:|---:|
| 2 / 1 | Executable | Draft | 22,779 / 15,493 | 98 / 26 |
| 3 / 1 | Build | Draft | 16,823 / 10,515 | 81 / 21 |
| 1 / 1 | Executable | Draft | 12,776 / 11,861 | 81 / 22 |
| 4 / 1 | Build | Verification | 11,862 / 11,566 | 83 / 106 |
| 2 / 2 | Build | Draft | 16,047 / 11,134 | 83 / 26 |
| 1 / 2 | Build | Verification | 14,366 / 13,661 | 89 / 78 |
| 4 / 2 | Executable | Draft | 13,705 / 11,883 | 86 / 25 |
| 3 / 2 | Executable | Verification | 18,086 / 14,408 | 79 / 87 |

Source review confirmed five implementations forwarding replacements
and snapshots to the SDK. The other eleven maintained counts in the
application. No implementation scanned the entire fleet. All five SDK
finals allocated 214 KiB each. Hand-written finals ranged from 158 to
336 KiB. The consumer loop excludes publication, delivery and seeding.

The next question is whether a task-independent project overview can
reach authors before they start writing, including those who skip the
project file during drafting. A concurrent comparison of the same index
in two locations would separate placement from cohort variation.

## Local qualification

The original C# starters, prompts, contracts, schemas, guide, lockfiles,
SDK assemblies and XML documentation match the previous cohort byte for
byte. The complete conventional packets are unchanged. The documented
SDK revision supplies the index only. The execution pin remains
[3f23f69c](https://github.com/cohesivesystems/cohesive/commit/3f23f69cb0821521a031bbd70ff2ad182fd65d7d).

Each of the four distinct Cohesive starters was built twice offline using
the pinned .NET SDK image and identical working paths. The before and
after Release assemblies matched byte for byte in all four cases. The
[previous control results](../references.json) apply unchanged because
the hidden grader supplies its own project and the driver, source
references, starters, feeds and database images are unchanged.

## Reproduction

Prepend this directory to the native counts study module path. Use
index_study.py with the same six positional arguments as the earlier
controller, pointing previous at the native counts run and output at a
fresh directory. Reuse the native counts feed. Run prepare and compare
packets/manifest.json with the seal before validate. The controller
checks packet hashes and rejects any drift from the expected comment.
Run check_index.py for offline checks. The discovery collector retains
only per-phase flags. No command text or raw transcripts are required
to read the report.

After a separately authorized run, use live, grade and export in order.
Copy the exported results folder beside this report. Run index_results.py
on the run directory and check_index.py here. Draft flags cover the
implementation turn. Final flags cover verification, and apiInSource
refers to the respective sealed file. The example and edit timing fields
were added during the run to supplement the original heading measure.
