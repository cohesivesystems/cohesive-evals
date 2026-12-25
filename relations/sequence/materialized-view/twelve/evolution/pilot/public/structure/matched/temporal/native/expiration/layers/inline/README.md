# Stage 22 · Inline ownership annotations

**The inline rule reached all eight reviewers. Exact proposed owner
predictions improved by one out of 40 in the four complete comparisons.**
The other four groups had at least one ungradable answer. These results
provide little evidence of an overall accuracy gain.

## Matched results

Each group used the same inherited stage 21 application pair and the
original [stage 22 questions](../questions.md). All 24 sessions finished.
The [protocol](protocol.md) excludes incomplete pairs from the primary
comparison. The four complete Cohesive pairs also had valid conventional
answers. They cover three of the four starter pairs.

| Exact proposed owner sets | Conventional C# | Original Cohesive | Inline Cohesive |
|---|---:|---:|---:|
| Starter 3, repeat 1 | 8 | 6 | 10 |
| Starter 2, repeat 2 | 10 | 10 | 8 |
| Starter 1, repeat 2 | 10 | 7 | 6 |
| Starter 3, repeat 2 | 6 | 7 | 7 |
| **All ten events per review** | **34/40** | **30/40** | **31/40** |
| Stable renames | 15/16 | 12/16 | 15/16 |
| Remaining six events | 19/24 | 18/24 | 16/24 |

Inline improved one paired score by four, tied once and lost two by
one and two. The rename gain is consistent with improved access to the
expiration rule. In the remaining events, reviewers still missed owners
on the old side of a move. For example, event 7 moves a version from E
to W. Returning H alone misses K, N and P on the former timeline.

The exact scorer also rejects unsorted letters and spaces. As a
post-hoc sensitivity check on the same four complete groups, removing
ASCII spaces and sorting letters without changing membership gives
37/40 conventional, 30/40 original and 33/40 inline. This preserves
duplicate letters and does not repair missing owners or invalid answers.
Official grades remain unchanged.

## All attempts

| Outcome | Conventional C# | Original Cohesive | Inline Cohesive |
|---|---:|---:|---:|
| Gradable responses | 7/8 | 7/8 | 5/8 |
| Entire response exact | 3/8 | 1/8 | 1/8 |
| Owner-window rule in command output | 0/8 | 1/8 | 8/8 |
| Exact proposed owner sets | 59/70 | 49/70 | 37/50 |
| Exact current owner sets | 70/70 | 67/70 | 50/50 |
| Current and proposed displays | 252/252 | 252/252 | 180/180 |
| Changed observations identified | 133/133 | 133/133 | 95/95 |
| Unchanged observations excluded | 63/63 | 63/63 | 45/45 |
| Charged tokens | 71,285 | 30,939 | 29,881 |

The individual observation denominators differ. Use the matched table
for comparison. Costs include uncached input and output for every
attempt. Conventional 2-1, original Cohesive 4-2 and inline 2-1 and 1-1
included string method calls in JSON. Inline 4-1 returned 17 of 18
proposed displays. No responses were repaired or replaced.

## What changed

The [generator](Annotate.cs.txt) uses InspectAsOf on Load Search and
Route Search. It reads the stored RoutePlan by reflection because it is
private in two of the four applications. Roslyn matches each invocation
to one lookup by history type, ordered partition selectors and time
selectors. It inserts the SDK description as line comments immediately
before the call, then checks syntax equivalence. The packet verifier
strips both blocks and requires byte-identical source recovery.

The [equipment description](../inspection/Search.plan.txt) includes
expiration. The [dispatch description](Route.plan.txt) covers a start-only
lookup. Both appear inside the read-only Search.cs view. The underlying
applications, original SDK.md, contracts, file lists and prompts remain
unchanged. No separate inspection file or SDK binaries are in the packets.
This tests a generated source view on four known programs, not a general
IDE integration. It does not measure human comprehension.

The [previous separate-file experiment](../inspection/README.md) had
zero of eight reviewers retrieve the rule. The [prompted study](../pointer/README.md)
had 79/80 proposed sets correct. These are historical comparisons.
Seeing text in tool output does not establish attention or understanding.

## Verification

The [manifest](reading.json), [scores](reviews.json) and [summary](summary.json)
retain all slots and matched effects. Raw transcripts stay local. Use the
same controller paths as the inspection study, with the inline, inspection
and pointer modules on PYTHONPATH. Run `python3.13 -B check_inline.py`
to reconstruct every packet hash and reconcile grades. To regenerate
the views, pass [generate.sh](generate.sh) the original reading packet
directory, implementation packet directory, absolute SDK feed directory
at 553f5a2b and a fresh build directory.
