# Stage 17 · Matched defect detection and repair

Can executable offline checks help reviewers find and correct the same behavioral defects more often than inspection and compilation alone? [Stage 16](../labels/README.md) produced no faulty first drafts. This follow-up deliberately supplies a faulty application or a clean control, and scores the [diagnosis](review.md) before giving the same author a [repair turn](repair.md). Reviewers receive the complete requirements without symptoms or fault names.

## Results

**Executable offline review did not reduce observed escapes.** Build-only reviewers passed all 20 faulty cases. Executable reviewers passed 18 of 20. One original defect escaped and one attempted repair introduced a different, earlier failure. Both were Cohesive stop moves. Each group contains only ten faulty sessions on one starter per stack. The study cannot establish that executable review caused worse performance.

| Stack and review | Exact diagnosis | Seed line found | Successful repair | Original escape | Earlier failure |
|---|---:|---:|---:|---:|---:|
| Conventional build | 7/10 | 9/10 | 10/10 | 0 | 0 |
| Conventional executable | 7/10 | 10/10 | 10/10 | 0 | 0 |
| Cohesive build | 9/10 | 10/10 | 10/10 | 0 | 0 |
| Cohesive executable | 8/10 | 10/10 | 8/10 | 1 | 1 |

All 48 [diagnoses and grades](results/results.json) were validly structured. All 40 faulty-case explanations identified the causal mechanism on manual review. The registered exact score requires the introducing line and no extras. Conventional review 18 explained the masked dependency but cited the early return at line 150 instead of the predicate at 144. Five other conventional reviews and three Cohesive reviews hit the seed and reported extra lines. Some extras were relevant. Reviews 31 and 32 spotted a second consequence of the faulty guard, bypassing the check for a published generation.

### Paired outcomes

Each cell gives exact diagnoses followed by successful repairs across two repetitions. The four cells in each row used the same fault and repetition identities.

| Case | Conventional build | Conventional executable | Cohesive build | Cohesive executable |
|---|---:|---:|---:|---:|
| Empty label | 1 / 2 | 2 / 2 | 2 / 2 | 2 / 2 |
| Label arrival | 2 / 2 | 1 / 2 | 2 / 2 | 2 / 2 |
| Visibility | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 |
| Stop move | 2 / 2 | 0 / 2 | 2 / 2 | 0 / 0 |
| Masked rename | 0 / 2 | 2 / 2 | 1 / 2 | 2 / 2 |

Within conventional C#, three matched cases gained an exact diagnosis with executable review and three lost one. All ten repairs passed under both conditions. Within Cohesive, one gained an exact diagnosis and two lost one. Eight repairs passed under both conditions and two passed only with build review. All 32 non-move repairs passed.

* [Review 06](results/review-06.cs) diagnosed the missing old owner but exhausted its budget with the application unchanged. EV-14-2 observed only C instead of A and C.
* [Review 43](results/review-43.cs) restored the old image and also capped root pages at 100. EV-09-2 failed before the move check could run. The independent replay below confirms the move repair works without the cap.

### Clean controls and collateral changes

| Stack and review | Reported a finding | Edited clean code | Passed all checks | Regressions |
|---|---:|---:|---:|---:|
| Conventional build | 2/2 | 2/2 | 2/2 | 0 |
| Conventional executable | 2/2 | 2/2 | 2/2 | 0 |
| Cohesive build | 1/2 | 1/2 | 1/2 | 1 |
| Cohesive executable | 2/2 | 2/2 | 0/2 | 2 |

Seven of eight controls count as false positives by the registered definition. **A clean control here means an application that passed the fixture.** The findings reveal gaps between the packet and fixture.

* All four conventional control reviewers made ordinal sorting explicit for three child arrays. The [fixture schema](../../../../../../scorer/Schema.cs) gives these ID columns C collation, but the supplied child-table description specifies text IDs and ordinal output without stating that collation. The changes were redundant in the fixture. All passed.
* The Cohesive reviewers who edited the controls found a real boundary issue. With one shared customer and 101 loads, the default 100-row path limit rejected the preview. With a path limit of 101 it passed. Two also identified that an unpooled operator source with default enlistment is rejected. Both view constructors succeeded with Enlist=false, the setting used by the fixture. See the [independent offline check](Boundary.cs.txt).
* Reviews 04, 43, 45 and 48 addressed the boundary by shrinking the requested 101-root page to 100. That splits a different case with 101 distinct customers into two pages and bypasses the required source overflow. **All four failed EV-09-2.** In [separate diagnostic replays](replay.json), replacing only the page cap with the supplied page size restored all 50 checks and cold readback in every case. These replays do not change official grades or resolve the original shared-customer limitation.

### Effort on faulty applications

| Stack and review | Diagnosis tokens | Repair tokens | Total charged | Changed lines | Tokens per pass | Lines per pass |
|---|---:|---:|---:|---:|---:|---:|
| Conventional build | 180,307 | 16,438 | 196,745 | 42 | 19,674.5 | 4.2 |
| Conventional executable | 272,644 | 35,282 | 307,926 | 54 | 30,792.6 | 5.4 |
| Cohesive build | 139,685 | 10,463 | 150,148 | 46 | 15,014.8 | 4.6 |
| Cohesive executable | 218,895 | 58,712 | 277,607 | 64 | 34,700.9 | 8.0 |

Per-pass costs include all faulty-session attempts. Churn is additions plus deletions against supplied code. Cohesive used 23.7% fewer tokens per passing repair with build review and 12.7% more with executable review. Reviews 04 and 06 stopped during repair at 61,270 and 60,012 charged tokens respectively. The controller stops on reported usage updates, which can cross the 60,000 threshold. Both sealed applications were graded. The other 46 sessions completed. There were no replacements or blocked grades. Controller logs contained skill-installation and notification warnings. Source seals, usage events and both turns reconciled for every session.

### What actually ran

All 48 reviewers invoked builds during diagnosis. All 24 assigned executable review attempted offline application checks, and none in build-only review did. The [event summary](activity.json) counts completed commands with dotnet run or test. Manual inspection also found direct DLL execution during diagnosis in review 30 and during repair in 19, 30 and 38. Review 06 reached its budget without a separate repair build. Command exit codes can reflect an assertion on faulty behavior or a harness error.

All 12 executable Cohesive reviews used compiled previews and affected-root checks. The conventional reviewers exercised application helpers and adapters. Eleven conventional and three Cohesive diagnosis traces included TcpListener in temporary code or commands, often for local database stand-ins. These are implementation observations, not proof of live SQL correctness. A passing plan preview can coexist with a delivery wrapper that drops an event. The hidden database suite independently assessed the submitted code.

### Next experiment

Separate derived path capacity from physical source limits. Require both 101 loads sharing one customer to succeed and 101 distinct customer rows on one requested page to overflow. State the host's enlistment and collation guarantees in the packet. Requalify the clean controls before repeating the review contrast.

## Local qualification

Both unmodified applications passed all 50 checks and cold readback. Both stacks failed at the same first check with the same observed error for each of the five application faults. The [manifest](manifest.json) binds the schedule, source hashes, introducing lines, grade prefixes and scorer identities. These outcomes validate the inputs and scorer. They are **not author results**.

| Fault | First failed check | Expected | Observed on both stacks |
|---|---|---|---|
| Empty dispatch label excluded | EV-17-1 | Empty display name | Customer alias |
| Label arrival ignored | EV-16-2 | Refresh C | No refresh |
| Cancellation used for dispatch visibility | EV-17-0 | No refresh | Refreshed hidden A |
| Old stop image dropped | EV-14-2 | Refresh A and C | Only C |
| Masked facility change skipped | EV-17-2 | Refresh A and B | No refresh |

## What the comparison measures

The [protocol](protocol.md) specifies 48 sessions on one passing pair, two repetitions of six cases under two conditions on both stacks. This is a repair study with deliberately injected faults. It cannot estimate how frequently authors introduce these defects. A line hit is recorded separately from the quality of its explanation. A passing repair requires the full hidden suite even when the diagnosis missed the introducing line.

The [variants](variants.py) use application code only. The empty-label case filters the conventional SQL query and replaces Cohesive's generated label reader with a bounded public input callback that applies the same filter. The visibility case uses the wrong existing Boolean field. The other three mistakes are at event delivery. In particular, a redundant application query skips facility updates when all visible stops have label keys. Neither clean implementation needs this query. This guard can affect missing labels too. The SDK's derived reverse index is untouched. These changes have different visibility in code review and different reach in an offline preview. An in-memory plan check cannot establish whether a SQL reader or event adapter will do the right thing.

The first development fixture exposed some faults as display errors before ownership could be observed. A compound filter also failed Cohesive plan construction. The frozen comparison uses a supported single-field filter on both stacks and [three focused checks](Probe17.cs.txt) before stages 15 and 16. All ten faulty variants build and reach a named failure. A first failure blocks later checks.

## Reproduction

Use the [stage 16 environment](../labels/README.md#replay), with the labels directory on PYTHONPATH, its qualified feed as FEED and its completed run as PREVIOUS. Use a fresh RUN directory. No provider access is required for qualification.

```sh
python3.13 check_repair.py
python3.13 qualify17.py "$MATCHED" "$FEED" "$MATRIX" "$RUN"
python3.13 repair_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 repair_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For authorized authoring, replace validate with live, grade and export in sequence. Inspect review compliance and causal explanations separately. Keep transcripts and raw command output local. The archive check runs only when results are present.

Run `python3.13 check_repair.py` and `python3.13 report_repair.py` to verify the published archive and recompute group and paired results. The following commands require the local evidence or isolated fixture environment.

```sh
python3.13 activity17.py "$RUN" "$RUN/activity.json"
python3.13 replay_caps.py "$FEED" "$MATRIX" results "$RUN/page-cap-replay"
```

For the offline boundary check, copy the clean Cohesive packet's work directory into a temporary project and add Boundary.cs.txt as Program.cs. Set OutputType to Exe and run with the pinned SDK image and read-only Cohesive feed mounted at /feed, with networking disabled. The check uses the compiled application and creates no persistent views.
