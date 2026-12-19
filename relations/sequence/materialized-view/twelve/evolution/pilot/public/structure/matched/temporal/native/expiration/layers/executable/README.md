# Stage 22 · Executable comprehension

**All 16 reviewers who ran the applications got all 56 predictions right.**
Cohesive used 40.3% fewer charged tokens than conventional C# in the
executable conditions and used fewer in every matched pair. Both stacks
had a working offline harness. Its development cost is outside this comparison.

## Results

Eight matched groups each contained four independent GPT-6.2 Sol sessions.
The same four application pairs appeared twice. Every reviewer saw the
actual stage 21 and stage 22 implementations and the same assignment
probes and events. Earlier studies supplied only the inherited implementation
and a hypothetical change. These new read-only controls provide the baseline.

| Eight sessions each | C# read | C# execute | Cohesive read | Cohesive execute |
|---|---:|---:|---:|---:|
| Exact proposed owner sets | 76/80 | 80/80 | 80/80 | 80/80 |
| Stable rename events | 31/32 | 32/32 | 32/32 | 32/32 |
| Current owner sets | 80/80 | 80/80 | 80/80 | 80/80 |
| Current and proposed displays | 288/288 | 288/288 | 288/288 | 288/288 |
| Changed observations identified | 152/152 | 152/152 | 152/152 | 152/152 |
| Unchanged observations excluded | 72/72 | 72/72 | 72/72 | 72/72 |
| Entire review exact | 6/8 | 8/8 | 8/8 | 8/8 |
| Uncached input | 92,218 | 93,836 | 64,891 | 53,378 |
| Output | 3,424 | 7,367 | 4,697 | 7,079 |
| Total charged tokens | 95,642 | 101,203 | 69,588 | 60,457 |
| Median charged tokens | 11,900 | 11,811.5 | 9,532 | 7,388 |

All 32 sessions completed with valid structured answers. In conventional
C#, execution improved two pairs by two exact sets each and tied in six.
Three misses in the read-only condition were extra spaces inside otherwise
correct owner strings. The fourth included H incorrectly for event 6.
Ignoring the three formatting errors would give 79/80. The official score
retains the original exact-string rule.

Cohesive reached the accuracy ceiling in both conditions. Execution used
13.1% fewer charged tokens than reading on Cohesive, while conventional C#
used 5.8% more in aggregate. The SDK owner rule appeared in command output
for all eight Cohesive read-only reviewers and none of the executable ones.
The new prompt did not point to the guide. The experiment varied the
instruction to verify, tools and worked example together. It cannot attribute
the token difference to a specific API or establish a general accuracy advantage.

| Starter and repeat | C# read | C# execute | Cohesive read | Cohesive execute |
|---|---:|---:|---:|---:|
| 2-1 | 11,880 | 14,241 | 11,894 | 7,383 |
| 3-1 | 11,717 | 11,602 | 10,248 | 7,393 |
| 1-1 | 11,650 | 11,845 | 6,037 | 6,794 |
| 4-1 | 11,920 | 17,497 | 9,777 | 8,041 |
| 2-2 | 12,548 | 11,778 | 6,595 | 7,007 |
| 1-2 | 11,304 | 11,165 | 9,287 | 6,909 |
| 4-2 | 12,616 | 13,208 | 9,782 | 8,150 |
| 3-2 | 12,007 | 9,867 | 5,968 | 8,780 |

## What reviewers could execute

The [shared worksheet](Lab.cs.txt) accepts typed assignment, catalog and
history rows plus before/after images. Reviewers received a [one-row
example](Probe.cs.txt) and [identical instructions](execute.md). Each
wrote their own probe in scratch space. The [runner](run.sh) builds that
probe twice against the actual applications. It reports display names
in assignment order and distinct owner IDs for each event.

* [Cohesive](Cohesive.cs.txt) runs LoadSearch.Plan.PreviewAsync and
  AffectedRoots on the supplied samples.
* [Conventional C#](Conventional.cs.txt) loads the same samples into
  disposable PostgreSQL, calls the submitted backfill, reads the documents
  and records actual writes from ApplyAsync with a database trigger.
  It has no separate implementation of the temporal selection rule.

These are different observation mechanisms. The task covers small
equipment datasets with no primary units or MongoDB lookup keys.
The worksheet maps new event types to no owners on stage 21 as specified
in the question. It holds source rows fixed across independent events.
This tests prediction of application behavior on the supplied data.
It does not compare database performance, failure recovery, unrestricted
debugging or human comprehension.

Before dispatch, a local connection-string typo in the conventional
worksheet caused a setup failure. After correction the [qualification
receipts](checks.json) show 56 matching observations per application pair,
448 in total. All 16 executable reviewers produced complete two-stage
output in one harness invocation each. The observed arrays and the
submitted answers independently matched the original key. No retries,
truncated sessions or ungraded responses occurred.

## Evidence and reproduction

The [protocol](protocol.md), [manifest](manifest.json), [session results](reviews.json)
and [paired comparisons](summary.json) record all conditions. The controller
uses the original SDK and offline feeds. Application files remain read-only.
The conventional database shares only the network-disabled participant's
loopback. Raw transcripts and local fixtures stay outside the archive.

With the historical review controller and stage 22 modules on the Python
path, run `python3.13 -B check_executable.py` for offline reconciliation.
The [qualification driver](qualify.py) accepts the previous stage 22
implementation packet directory, locked feeds, a fresh local output
directory and trial numbers 1 2 3 4. The [live controller](executable.py)
requires the exact controller binary, qualified inputs and feed hashes.
