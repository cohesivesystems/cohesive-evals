# Stage 24 repeat · Incremental groups

[SDK revision](https://github.com/cohesivesystems/cohesive/commit/3f23f69cb0821521a031bbd70ff2ad182fd65d7d) · [Reference extension](Fleet.cs.txt) · [Guide addition](guide.md) · [Protocol](protocol.md)

The new Cohesive reference declares group keys, distinct equipment and
type counts, and a missing-name predicate. The SDK captures contributions,
retracts them when a load is replaced, drops empty pools and returns
ordered snapshots. Removing a load reduces the distinct count only when
no remaining contribution uses that value. The application still owns
delivery of current load documents and rebuilding the in-memory consumer.

## Matched authoring results

**None of the eight Cohesive authors used IncrementalGroups**, either
in a sealed draft or in the final submission. All 16 fresh GPT-6.2 Sol
sessions implemented the consumer themselves. The shorter reference
therefore tells us what was possible with the API. The observed author
costs measure the experience of having it available without a new prompt hint.

[Per-session results](results/results.json) · [Matched pairs](summary.json) · [Discovery indicators](adoption.json) · [Checkpoint measurements](measurements.json)

Each stack started from four [stage 23 applications](../../README.md)
twice, once per verification condition. The [original comparison](../README.md)
uses the same starters and project. This repeat retained the original
prompts, model, conditions, 60,000 charged-token and 45-minute limits.
The DLL, XML and guide changes are verified against the [seal](manifest.json).

| Measure across eight authors | Conventional C# | Cohesive |
|---|---:|---:|
| Drafts passing 95 checks and reopening | 8/8 | 8/8 |
| Finals passing 95 checks and reopening | 8/8 | 8/8 |
| Added methods | 41 | 42 |
| Existing methods edited or removed | 0 | 0 |
| Median allocation per 256 updates and snapshots | 304 KiB | 223 KiB |
| Draft uncached input | 79,703 | 50,872 |
| Draft output | 9,935 | 9,975 |
| Verification uncached input | 20,123 | 21,284 |
| Verification output | 7,676 | 7,550 |
| Total charged tokens | 117,437 | 89,681 |
| Median charged tokens | 14,157.5 | 11,704 |
| Production lines added | 671 | 740 |
| Production lines removed | 0 | 0 |

Cohesive used **23.6% fewer charged tokens** in total and fewer in
six pairs. Its authors added **10.3% more lines** overall and more in
six pairs. In the first cohort, those differences were 16.6% fewer
tokens and 1.1% more lines. These cohorts share starters and have few
independent applications. The change between cohorts cannot be attributed
to use of the SDK feature.

| Parent / repeat | Verification | Tokens, C# / Cohesive | Added lines, C# / Cohesive |
|---|---|---:|---:|
| 2 / 1 | Executable | 15,829 / 11,921 | 81 / 77 |
| 3 / 1 | Build | 18,943 / 11,487 | 80 / 99 |
| 1 / 1 | Executable | 15,037 / 12,001 | 88 / 96 |
| 4 / 1 | Build | 12,540 / 9,352 | 74 / 97 |
| 2 / 2 | Build | 13,278 / 8,944 | 85 / 93 |
| 1 / 2 | Build | 10,225 / 10,356 | 81 / 94 |
| 4 / 2 | Executable | 19,820 / 13,563 | 89 / 94 |
| 3 / 2 | Executable | 11,765 / 12,057 | 93 / 90 |

Source review found no fleet-wide scan in the 16 submissions. Each
replacement visited only that load’s old and new contributions and
snapshots iterated over pools. All finals allocated 116–324 KiB.
Compare the handwritten [conventional](results/Conventional-2-1-final.cs)
and [Cohesive](results/Cohesive-2-1-final.cs) solutions with the
[native reference](Fleet.cs.txt). The hand-written consumer allocation
difference cannot be credited to IncrementalGroups.

### Where discovery stopped

All eight Cohesive drafts had commands naming Search.cs and Contract.cs.
None of the draft or verification commands named SDK.md. Neither the new
section heading nor IncrementalGroups appeared in their recorded command
outputs. These are observable retrieval signals. They cannot establish
what an author already knew or whether the author would choose the API
after seeing it.

The unchanged prompt describes SDK.md as a relationship example.
The dashboard needs only the application document types, and the
[example](guide.md) is at the end of the SDK guide. A useful follow-up
would vary a general description of the SDK guide near the task, keeping
the API name and solution out of the prompt. Measure guide retrieval,
API adoption and correct implementation separately.

The 27,756-token difference came almost entirely from uncached input.
Draft shell output totaled 249,784 bytes for conventional authors and
155,018 for Cohesive. Starter size, navigation and caching were not
varied independently. All eight executable sessions completed a scratch
run. One in each stack first encountered a scratch compilation error.
No author changed production code after sealing the draft.

## Reference qualification

| Measure | Conventional C# | Cohesive |
|---|---:|---:|
| Inherited checks | 90/90 | 90/90 |
| Fleet checks | 5/5 | 5/5 |
| Publication reopened | Yes | Yes |
| Extension lines including leading blank | 48 | 18 |
| Allocated for 256 updates with snapshots | 324 KiB | 198 KiB |

The [single-process measurements](references.json) cover the consumer
loop after seeding 40,000 assignments across 10,000 loads. The same
16 MiB budget applies. Elapsed time is diagnostic only. This test
excludes publication, document reads and seeding. The application line
count excludes the 203-line shared SDK implementation. All eight original
starters stopped at EV-24-1 after passing the inherited checks. The
[five seeded faults](faults.json) failed at their intended obligations.

## Reproduction

Prepend this directory to the original fleet Python paths. Keep the
original packets and replace only the Relations DLL and XML in a copy
of the Cohesive feed. Use the original stage 24 run as previous and a
fresh output directory. Run qualify_fleet_counts.py for references,
controls and faults with the original six positional arguments. Then
run counts_study.py prepare and validate with the same arguments.
Use check_counts.py for offline evidence checks. The appended SDK guide
uses an unrelated stock example. The prompt, starter and other files
stay byte-identical for each slot.

For a separately authorized fresh run, use live, grade and export in
sequence. Copy the exported results folder here. Run counts_results.py
with the run output directory, then check_counts.py. The discovery
file retains only per-phase flags from the command records. The final
flags refer to the verification turn. Raw sessions stay local.
