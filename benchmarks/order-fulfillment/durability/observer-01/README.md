# Native fulfillment with evaluator-owned crash injection

[Issue #189](https://github.com/cohesivesystems/cohesive-evals/issues/189) follows the [bounded registration trial](../retention-01). The independent author removed OperationQueue and used the scheduler for the retained identity limit, dispatch and terminal values. The application passes the public request ID to AcceptedProcessIntent.FromRequestId, configures maximumRetainedInstances on AddCohesiveDurableTaskServices and uses MapServiceAcceptedProcess for both HTTP operations. It kept the original fulfillment process and business transition definitions. PostgreSQL still holds domain data and transition receipts.

## Results and repeated admissions

| Application | Original core | Fixed core replay |
|---|---|---|
| Independent author | [11/11](run/grade.json), then duplicate failure on isolated repeat | [11/11](replay/author.json) |
| Guided control | [11/11](guided-initial.json), then [10/11](guided.json) | [11/11](replay/guided.json) |
| Three isolated capacity runs, guided / author / guided | [0/3](capacity-repeats.json) | [3/3](replay/capacity-repeats.json) |

All 15 concurrent POSTs across the three isolated fixed-core runs returned 202. Each run filled 1,000 distinct identities and checked overflow, replay and conflict before and after restart. Use the fixed core for future native trials. Keep the original author dispatch pinned for historical reproduction.

The [independent submission](run/submission.patch) passed [11/11](run/grade.json) on its first run. The [guided control](guided-initial.json) also passed 11/11, then [failed capacity on repeat](guided.json). The first guided run preceded the additional DLL digest check. All subsequent full runs checked the DLL hash.

On [three capacity-only repeats](capacity-repeats.json) with fresh databases and schedulers, both applications returned intermittent HTTP 500s on concurrent duplicate admission. The five simultaneous requests for one identity produced three, two and four errors respectively. This happens in the ordinary application before the quota fills. It does not depend on observer code.

A further guided reproduction captured the [server exception](admission-error.txt). The pinned core required a retry's observation time to follow the issuance time rebound from the retained command. A request observed earlier can acquire the command lock second. The [SDK fix](https://github.com/cohesivesystems/cohesive/commit/38df5706) resolves retained command evidence before applying the timing check to new commands. Its regression tests cover replay and conflict. [Issue #190](https://github.com/cohesivesystems/cohesive-evals/issues/190) tracks this dependency problem.

The [diagnostic patch](replay/core.patch) directly pins the [published core](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f4783d41) and updates both restore locks. The adapter and all C# sources stay fixed. The core package also contains unrelated authoring changes. Replays are separate measurements and do not replace the original grades.

## Authoring outcome

The [turn](run/session.json) lasted 221.3 seconds and stopped at 107,391 charged tokens, the first usage update over the 100,000 limit. The submission added 56 lines and removed 96 under src relative to its supplied entry point. The prior turn added 423 and removed 128, including instrumentation. This difference includes removal of work from the author's task. It is not a productivity estimate.

The author left no SUBMISSION.md or executable recovery suite. The [suite grade](run/tests.json) is ungraded. The only test project was a scheduler creation probe with no assertions. A separate [offline restore](probe-restore.json) reproduced NU1101 before that probe could run. No candidate code was repaired.

## What changed

The [new packet](run/dispatch.json) explicitly permits PostgreSQL admission and result storage, as before. It replaces the requirement to implement fault injection with an explanation of which native operations the evaluator observes. The [only starting source change](entry.patch) wraps startup in FulfillmentApp.Run and gives the evaluator a callback after service registration. The production entry point supplies no callback. The author received no test host code, guided solution or grading feedback. The adapter, guides, empty database, HTTP contract, model, controller and budget match the [previous dispatch](../retention-01/run/dispatch.json).

This comparison changes both the work the author must do and the integration guidance. Naming the scheduler boundaries and preserving the transition contracts may encourage native ownership. The experiment does not isolate that encouragement from the effect of removing the hook implementation. This is one development turn. The four [unchanged controls](../matched-01) used participant-owned hooks.

## How the evaluator observes the application

The [driver](../../full-stack/driver/matched_durability.py) first builds the submitted application with locked dependencies. It then installs the [pilot test host](../pilot/cohesive/overlay/tests/Fulfillment.TestHost) in the isolated grading container with the [updated test project lock](../retention-01/guided.patch). The host builds without rebuilding its dependency. The grader compares the application DLL hashes and records the shared digest and observer inputs. Each case uses a new database and scheduler. The [shared oracle](../typescript/recovery.py) checks the business ledger at each barrier, kills the host and checks recovery, retained identity and results. The scheduler and PostgreSQL remain available.

| Boundary | External observation |
|---|---|
| Before and after admission | Intercept the quota entity batch that schedules a process, before sending or after acknowledgement. Hold the HTTP response in the latter case. |
| Before dispatch | Stop before the scheduler receives the first business activity scheduling action. |
| After reserve, submit, reservation or release | Decorate the process host. Stop after the relevant transition returns an applied outcome and before the activity reports success. |
| Before result commit | Stop before the process orchestration sends its completion to the scheduler. |
| Terminal failure | Throw once before the first reserve. Check retained failure and later work. |

Only faulted launches use the test host. Seeding, the control, capacity, clean restarts and any submitted tests use the ordinary application. An incompatible observer build or an unreached external marker is reported as unsupported. Wrong committed business state at an observed marker remains a behavioral failure. These hooks identify native boundaries. They cannot establish when a separate application admission or result transaction commits. Keep this profile separate from a stack-neutral comparison.

## Reproduction

Use the [bounded adapter prerequisites](../retention-01#reproduction) and the same Linux exec server. In the driver directory only the first command below spends a model turn.

```sh
out=/tmp/new-observer-trial
python3.13 matched_durability.py cohesive "$binary" "$out" --package-guides --service-retention --observer
python3.13 matched_durability.py cohesive "$binary" "$out" --package-guides --service-retention --observer --grade-to "$out/evidence"
python3.13 -m unittest test_matched_durability
```

For the [guided qualification](guided.json), start with the staged author tree. Replace its src directory with src from the [guided implementation](../retention-01#reproduction) before building. In Program.cs replace DURABLE_TASK_CONNECTION with ConnectionStrings__Scheduler. The [input delta](guided-source.json) uses null for deletions. The guided result has no authoring measurement.

For a replay without inference, use the driver environment above. Set `work` to either the guided tree or a copy of the staged observer tree with [the submission](run/submission.patch) applied. Set `stage` to the observer stage directory containing the original database dump and checkpoint. From the driver directory run the following, toggling core_replay for the original lock or capacity_only for isolated duplicate and quota checks.

```python
from pathlib import Path
import sys
from matched_durability import PILOT, replay_observer

sys.path.insert(0, str(PILOT))
grade = replay_observer(Path(work), Path(stage), core_replay=True, capacity_only=False)
print(grade)
```

[Two fresh fixed-core trials](../observer-02) use the corrected package during authoring and grading.
