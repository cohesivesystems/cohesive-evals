# Symptom-only diagnosis and repair

**Both stacks reached the ceiling on localization and repair.** GPT found all 12 seeded sites per stack before editing, including both sites in all four coupled cases per stack. It reported no defects and made no changes on the four clean controls. Every submission passed 31 independent checks plus fresh-process readback. The [structured diagnoses and scores](results/results.json) and [graded submissions](results/) are indexed by incident number.

| Outcome | Conventional C# | Cohesive |
|---|---:|---:|
| One-site cases with exact diagnosis and passing repair | 4/4 | 4/4 |
| Two-site cases with exact diagnosis and passing repair | 4/4 | 4/4 |
| Extra locations reported | 0 | 0 |
| Clean controls left unchanged | 2/2 | 2/2 |
| Faulty submissions matching the original clean application after repair | 8/8 | 8/8 |

### What the explanations reveal

I reviewed the causal text separately from the frozen location scores. The reviewers described all four mechanisms correctly. A repeated weakness was reasoning about what happens when both mistakes coexist.

In incidents 13, 14, 19 and 20, the reviewers identified the missing refresh for the old customer and facility pair. They described a previously displayed alias remaining on the old load. That is possible if the alias was already published, as incident 20 explicitly assumed. With a fresh build of this faulty code and a non-null facility name, however, the second defect prevents the alias from appearing in the first place. The old load still misses a required refresh. Its displayed name can happen to be correct. None of the four explanations explicitly reconciled these effects. This is a qualitative observation about the examples, outside the registered line score.

### Effort

| Cases per stack | Conventional diagnosis | Conventional repair | Cohesive diagnosis | Cohesive repair | Combined change |
|---|---:|---:|---:|---:|---:|
| Four one-site | 39,706 | 8,885 | 37,606 | 5,749 | −10.8% |
| Four two-site | 35,905 | 8,670 | 36,736 | 7,725 | −0.3% |
| Two clean | 24,382 | 1,607 | 22,880 | 1,185 | −7.4% |
| All ten | 99,993 | 19,162 | 97,222 | 14,659 | −6.1% |

Across the eight faulty pairs, Cohesive used 87,816 charged tokens versus 93,166 for conventional C# (5.7% fewer). It used fewer tokens in all four single-site pairs and both coupled alias pairs. Conventional used fewer in both coupled equipment pairs. Summed elapsed time on faulty cases was 180 versus 187 seconds respectively. The two-site totals differed by just 114 tokens (44,461 versus 44,575). Conventional incident 18 opened with only 172 uncached tokens versus 3,756 in its other equipment sessions. Excluding opening uncached input across all two-site sessions gives 29,887 versus 33,133. This sensitivity check does not control subsequent caching.

In all ten Cohesive inspections a shell command returned the SDK guide heading. On faulty cases, reviewers received 167 KB of shell output for Cohesive and 183 KB for conventional C#. The prior prompted study saw 70 KB and 191 KB respectively. Its prompt explicitly named three files to inspect, omitting the guide. The incidents, instructions and caching differed, so this comparison cannot isolate a guide effect.

All 40 turns completed and all 20 repair turns ran a successful build. One controller warning reported an undelivered notification. Each turn has a completion event and the token updates reconcile. No session was replaced.

### Limits

Two implementations per stack and highly localized mutations leave little room to distinguish performance. In particular, both change paths contain conspicuous conditions discarding the prior image. These results do not establish equal maintainability, nor do they test the incidence of defects during ordinary development. A more discriminating task would ask reviewers to predict the persisted state and the actual refresh set separately after a specified history, including a fresh build versus an upgrade over existing documents.

## Design

The [previous study](../README.md) supplied four candidate reports and concrete prediction tasks. Here the model received one unconfirmed dispatcher report, the unchanged stage 12 requirements and the application files. The two possible reports were “Dispatchers say some stops in Load Search show the wrong customer-facing facility name” and “Dispatchers say the extra equipment assignments in Load Search disagree with dispatch records.” The [prompt](diagnosis.md) gave no example data, failure count, implementation locations, test names or candidate causes. The requirements still describe the correct behavior, and the application code can itself give clues.

For each of the two [cumulative implementations per stack](../../chains/results/results.json), fresh sessions reviewed one single-site and one two-site variant of each report plus one clean application. The clean reports cover each symptom once per stack. Every matched pair used the same trial and incident. Neither arm received its clean source for comparison. The [schedule](manifest.json) fixes all 20 slots, alternating pair order and running four sessions at a time. Each used gpt-6.2-sol with one shared 60,000 charged-token and 45-minute budget across two turns.

| Report | Present in both faulty variants | Added in the two-site variant |
|---|---|---|
| Facility names | Discard the old customer and facility pair on an alias move | Prefer the ordinary name even when the exact pair has an alias |
| Extra equipment | Discard the old owner on assignment transfer | Display equipment ID in place of assignment ID |

The conventional changes affect owner selection and document construction. Cohesive receives incomplete change images at the application boundary and has an incorrect projection. These are independent, coexisting mistakes in two locations in Search.cs. They do not require edits to the SDK. In particular, the incorrect name precedence can hide a missed refresh from a reader of the document. The independent observer checks which roots were refreshed as well as their values.

### Qualification and scoring

All 28 local controls ran before authoring. Four clean applications passed all 31 checks and cold readback. The eight coupled variants failed EV-10-1 or EV-11-1. Correcting only the projection left EV-10-3 (only B refreshed instead of A and B) or EV-11-3 (only D instead of B and D). Correcting only the change path left the wrong names or assignment IDs. The eight single-site sessions reuse the change-only controls. The eight projection-only controls receive no model sessions. [Offline checks](../check_incidents.py) reconstruct both partial fixes per coupled case.

1. In the inspection turn the reviewer submits one physical line number and causal explanation per finding. The controller checks the packet files are unchanged and seals the diagnosis before [requesting a repair](../repair.md). The [frozen scorer](../symptoms.py) compares the complete set of reported lines against the introducing lines. Wrong locations, missing sites and extra claims are distinct. The explanatory text remains available for qualitative review.
2. The same reviewer receives no grade or hints. Only Search.cs enters the independent PostgreSQL and MongoDB grader after all sessions finish. The full suite and fresh-process readback determine success. We track byte equality to the clean application separately.
3. [Collection](../collect_defects.py) checks hashes, budgets, turn usage and scorer identity. Charged tokens count uncached input and output. Repair usage subtracts the first turn from cumulative totals. Shell output size counts returned UTF-8 bytes. The guide indicator records whether a command returned its heading, which cannot establish how much the model understood.

## Reproduction

From the defects directory in the [pilot environment](../../../../README.md), set MATCHED to the parent directory and include both directories on PYTHONPATH. Use the public-plan LOCKED inputs, trusted MATRIX, pinned BINARY and a fresh SCRATCH directory.

```sh
python3.13 check_incidents.py
python3.13 summarize_incidents.py
python3.13 incidents.py "$MATCHED" "$LOCKED" "$MATRIX" "$SCRATCH/qualified"
python3.13 prepare_incidents.py "$MATCHED" "$LOCKED" "$SCRATCH/qualified" "$SCRATCH/packets"
cmp incidents/manifest.json "$SCRATCH/packets/manifest.json"
python3.13 session.py "$SCRATCH/packets" "$LOCKED" "$MATRIX" "$BINARY" "$SCRATCH/run" --incidents
```

The final command validates without making model calls. Only add --live for a separately authorized cohort. After a live run, export to a fresh directory with the following command. Keep raw transcripts and command logs local.

```sh
python3.13 collect_defects.py "$SCRATCH/packets" "$SCRATCH/qualified" "$MATRIX" "$SCRATCH/run" "$SCRATCH/results" --incidents
```
