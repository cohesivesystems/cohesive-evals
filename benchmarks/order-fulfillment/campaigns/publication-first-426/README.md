# First observed publication test pass and opening reads

[Measurement #426](https://github.com/cohesivesystems/cohesive-evals/issues/426) · [Database preparation #427](https://github.com/cohesivesystems/cohesive-evals/issues/427) · [Original comparison](../publication-defaults-421)

## First pass

Only two of ten authors saw a behavioral suite exit successfully before the controller stopped recording. Both used the improved discovery tools. Each of their first successful commands printed a scan count above the task allowance without asserting that limit. All ten final submissions passed the independent grade and the separate post-session test replay. Those outcomes cannot be assigned an earlier timestamp.

| Archived observation | Seconds | Charged tokens before / after | Reported scans |
|---|---:|---:|---:|
| Improved slot 9, first successful suite | 128.509 | 36,049 / 36,308 | 350,500 |
| Improved slot 5, first successful suite | 137.407 | 36,082 / 36,225 | 325,342 |
| Improved slot 9, first success within 48,000 scans | 146.782 | 39,327 / 39,587 | 14,910 |

[All ten observations](milestones.csv). Previous had four unsuccessful sessions with completed suite attempts and one without a recorded attempt. Improved had two successes, two unsuccessful sessions and one without a recorded attempt. Six authors saw scan assertion failures. Each controller stopped at the token cap. A pass was unobserved for eight authors, so a median time to pass for either configuration is unavailable.

We manually identified completed behavioral commands by zero-based event index for this fixed archive. Slot 4 ran permission and catalog probes. Slot 8 ran an SDK reflection probe before the actual integration suite. Slot 7 generated a template but has no recorded completed behavioral run. Builds, probes, log readers and the later official harness are excluded. Completion time uses the command completion timestamp minus the opening user item timestamp. The controller provides cumulative usage notifications independently of shell completion. We give both surrounding observations of uncached input plus output. Neither is an exact per-command meter. Partial work after the last notification can be present in a frozen submission. The participant suites differ in coverage.

## Why replay differed

[Controlled replays](restores.csv) compare four unchanged final submissions on individual restores, varying only database preparation. The author harness restores without maintenance. The official grade and default participant replay run VACUUM ANALYZE. Slot 8 uses --integration throughout. These are diagnostic controls, with no changes to any grade.

| Slot | Restore only | ANALYZE | VACUUM | VACUUM ANALYZE |
|---|---:|---:|---:|---:|
| 0 | 154,008 fail | 154,008 fail | 2,308 pass | 2,308 pass |
| 8 | 161,688 fail | 161,688 fail | 2,564 pass | 2,564 pass |

Numbers here are picking_stock scan entries alone. With either failing setup the stock index counter was zero. Both suites reported scan budget failures. VACUUM alone was sufficient in these trials. The exact physical planner mechanism remains undetermined. The frozen submissions for slots 2, 5 and 9 disable sequential scans through connection options. Slots 5 and 9 serve as contrasting controls. Their low scan counts on plain restores are consistent with those overrides. These replays use final submissions and cannot reconstruct every intermediate edit.

Prioritize matching restore preparation before another comparison. Use the same pre-measurement maintenance step on each side and verify it with a reference query. Require a documented test entry point and record the command status, reported scan count, elapsed time and cumulative usage at completion. Keep the independent grade separate.

## Reducing source inspection

[Opening reads](reads.csv) use the same #421 token attribution heuristic. The first four shell commands in each session accounted for 6,517 of 9,060 mean inspection tokens (72%). They finished in a median 6.75 seconds. The broader inspection category also contains logs and environment checks. Inputs are assigned to the preceding activity and output to the current activity. The same pattern appeared in every opening sequence.

- An unavailable rg command in all ten sessions, sometimes masked by a successful pipeline.
- A full read of the 10,096-byte order contract in every session. It describes earlier order behavior and omits the warehouse extension.
- A failed multi-file cat using literal braces in POSIX sh in every session.
- A successful read of Program.cs, Publication.cs and PickList.cs every time. Only three opening sequences included Quantities.cs.

All ten submissions changed the same three existing C# files. The [prototype](navigation.md) opens those files with one POSIX command, points to the query and retains access to the full contract. The guide plus complete file contents measured 9,410 bytes on both frozen trees versus 25,198.5 median bytes returned by the original four commands, a 63% reduction in opening bytes. This retrospective selection uses knowledge of the edits. It does not estimate token savings, correctness or total subsequent reading. Keep the guide out of the frozen benchmark. Test a stage-specific map derived from pre-task routes, storage and host registration on held-out changes with identical shell tooling.

## Reproduction

Use the private #421 archive as ROOT and an empty diagnostic directory as OUT. Use the original Python paths and Docker images. The first command needs only existing evidence. The second runs 16 serial disposable fixtures, skipping saved diagnostic rows on resume. Only aggregate CSVs belong in this directory.

```sh
python3.13 measure.py "$ROOT"
python3.13 restore.py "$ROOT" "$OUT"
python3.13 test_measure.py
```
