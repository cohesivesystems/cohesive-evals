# Matched Load Search defect study

This study separates three questions. Which mistakes meet a barrier before a bad result, which mistakes can a fresh reviewer diagnose, and which repairs survive the full independent database suite? No composite quality score is used.

## Qualification

Two conventional C# and two Cohesive stage 12 applications came from [cumulative trials 2 and 3](../chains/results/results.json). Both stacks passed every original check in these trials, without diagnostic observers. The two trials provide repeated implementations of the same task. The study does not estimate production defect frequencies.

Each clean application and every single-site mutation was run in isolated PostgreSQL and MongoDB stores. All four clean applications passed 31 checks and fresh-process readback. Each of the following faults compiled, reached an incorrect business result and failed the same first named check on all four applications. [Preparation](prepare_defects.py) also requires the actual observed names, IDs or refresh sets to match the intended failure.

| Fault | Observed defect in the hidden fixture | First failed check |
|---|---|---|
| Alias precedence | Two empty aliases displayed West | EV-10-1 |
| Assignment identity | Assignment IDs a, b, z became equipment IDs e, new, e | EV-11-1 |
| Alias move | Only B refreshed when both A and B owned affected pairs | EV-10-3 |
| Cancellation | No load refreshed when A lost a visible stop | EV-12-2 |

The move fault discards the old alias at the conventional owner lookup or at the SDK delivery boundary. Cancellation skips a delivery in both applications. The Cohesive model derives ownership but still relies on complete events. These injected delivery mistakes are possible application errors and are distinct from editing the SDK's own routing logic. No SDK storage, scorer internals or dependency tables were corrupted.

## Separate prevention probes

These ten controls are outside the 20-session comparison. Each observed outcome reproduced on both trials.

| Mutation | Conventional C# | Cohesive |
|---|---|---|
| Stale alias field | SQL compiled as a string. PostgreSQL rejected the missing column with 42703 at execution. | C# compilation failed with CS1061 on the typed selector. |
| Reuse customer column for the facility half of the key | A legal SQL predicate silently lost the alias. EV-10-1 detected wrong names. | The relation builder rejected the duplicate column in CompositeLookup.For during initialization. This is runtime model validation. |
| Remove cancellation filtering only from the reverse facility query | A facility change refreshed A after its last visible visit was cancelled. EV-12-2 detected the extra refresh. | No separate reverse predicate exists in either application. The filtered child relation supplies both paths. No equivalent one-site mutation was run or counted as a pass. |

The last observation is specific to the supplied declarations. It does not prove that all stale-routing bugs are impossible. The [seed definitions](seeds.py) and [control manifest](manifest.json) record the exact applications, mutation lines and earliest observed barriers. A named failure means the independent suite detected wrong behavior, not that the application reported an error.

## Matched diagnosis and repair

Each fresh GPT session receives only one anonymous application, the stage 12 requirements, offline project and feed, and the [current guide](../SDK.md) for Cohesive. The four [unconfirmed reports](diagnosis.md) are identical across conditions and never identify how many faults are present. Neither the baseline application nor any scorer, original grade, control key or mutated line number is shown. This tests prompted investigation of known symptom families. It does not measure open-ended vulnerability or defect discovery.

1. Inspect only. Record the final structured diagnosis and the unchanged participant file hashes before revealing the [repair request](repair.md). The session is discarded as a protocol violation if it edits before diagnosis. Score labels, localization at the injected line, false alarms and observable predictions independently. Equivalent diagnoses pointing to a different line may miss strict localization.
2. Continue in the same context with no scoring feedback. The two turns share 60,000 charged tokens and 45 minutes. Seal only Search.cs. Grade all attempts with the original 31 checks and fresh-process readback. Clean controls measure both false reports and unnecessary edits, even if the edited copy still passes.
3. Report exact detection, localization, all four predictions, independently successful repairs, detected-and-repaired cases, clean controls and raw effort by phase. Keep malformed responses, provider interruptions, build failures, unsupported observations, runtime failures and behavior failures distinct. Match by trial and symptom. Report differences and avoid population claims from two pairs per fault.

## Reproduction

In the evolution pilot environment include the matched directory on PYTHONPATH. Use the pinned public-plan LOCKED packet tree, trusted MATRIX, and BINARY execution helper. Use a fresh scratch directory outside the repository.

```sh
python3.13 check_defects.py
python3.13 controls.py "$MATCHED" "$LOCKED" "$MATRIX" "$SCRATCH/qualified"
python3.13 prepare_defects.py "$MATCHED" "$LOCKED" "$SCRATCH/qualified" "$SCRATCH/packets"
cmp manifest.json "$SCRATCH/packets/manifest.json"
python3.13 session.py "$SCRATCH/packets" "$LOCKED" "$MATRIX" "$BINARY" "$SCRATCH/run"
```

The last command validates the study offline. Only use its additional --live flag with cohort-specific authorization. Keep transcripts, command text and prompts local.
