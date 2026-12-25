# C2 · Explain a blocked warehouse amendment and preview accepting it

[Contract](task.md) · [Independent checks](preview_checks.py) · [Runner](qualify_c2.py) · [Evidence](results.json)

All three references passed. Each continued its own [C1](../README.md)
repeat application, order IDs and database at revision 9. The contract,
fixture and checks were frozen at `84148f0ff` before writing the patches.
The only later runner change allows one extra diagnostic mutation.
These are reference implementations. No model sessions or SDK changes.

## What would the assignment do?

At revision 7, partner B requested east. Operator B had protected
central. At revision 9 the order is in west under A. The preview must
explain the earlier decision and apply the requested warehouse to the
current order under the viewer's identity. Releasing protection or
replaying the full partner amendment would give a different answer.

| Current revision | Decision | Operator | Before | Forecast and actual C1 result | Changed |
|---|---|---|---|---|---|
| 9 | 7 | A | west / A | east / A | warehouse |
| 9 | 7 | B | west / A | east / B | both |
| 10 | 7 | A | east / A | east / A | neither |
| 10 | 7 | B | east / A | east / B | owner |
| 10 | 10 | B | east / A | central / B | both |

Each row passed on all three stacks, including requests with forged
hints and a second application start. The revision 10 fixture is a
separate fork where A assigns east and the real C1 host ingests a
second blocked request. Continue the application path from `r9.dump`.

## Reuse and limits

| Reference | Source of the explanation | How the new route computes the result |
|---|---|---|
| [Conventional C#](conventional.patch) | One parameterized join of the order and historical warehouse decision | Extracts `AssignTo` for POST and preview. POST still writes the two columns explicitly. |
| [Cohesive](cohesive.patch) | Existing partitioned repositories, `WarehouseKey` and `SkippedField` | Prepares the existing `assign` once and executes it offline on the current `AcceptedOrder`. Uses the returned state. |
| [Alchemy](alchemy.patch) | Native aggregate state and its revision-keyed conflicts | Calls `Intake.predict` with the existing `Assign` command. The aggregate runs its own decision and event handlers locally. |

Cohesive stays on `0.1.0-eval.9c40c031`. The live `AssignWarehouse`
atomic process point-reads the order and calls `process.Transition(assign, edit.Id, edit)`.
The preview shares that transition, both field assignments and the
response projections. The app still checks console access, reads the
decision and current state, binds the authenticated operator and computes
the two comparison flags. The stored C1 conflict supplies the reason.
No past decision is inferred from today's policy.

This exercises a transition in isolation. It does not simulate the whole
transaction, its authorization callback, concurrent edits, provider routing
or notifications. The fixture's audit enricher runs only on POST, so the
GET uses the authenticated principal directly. Both C# hosts add the
route to the fixture's identity allowlist. Alchemy reuses its existing
route-group hook and `@alchemy.run/domain` 2.0.0-beta.88.

The application patches add 33 lines and remove 2 in each C# host,
including one fixture line, and add 32 and remove 5 in Alchemy
(`git apply --numstat`). The endpoints are similar in size. Both
model-based implementations reuse executable domain logic. The
conventional assignment is simple enough to share a small pure function.

## What was verified

* The grader schedules the expected values independently. It then runs
  each assignment on a fresh C1 restore using the original source,
  scheduled warehouse and actor. All 15 forecasts matched. The C2
  source also passed the original C1 five-page schedule from each
  pre-upgrade database, including replay and restart.
* Missing and invalid credentials, bots, partners, absent decisions,
  the wrong order with the same external ID and a date-only conflict
  are checked separately. The grader rechecks both origins, balances,
  reservations, date decisions, delivery note, coverage and issue records.
* Around preview requests the grader compares PostgreSQL row contents,
  physical row versions and public sequence positions. It observes
  both upstream feeds after their normal startup polls. No additional
  calls or observed changes occurred. Alchemy's transport tables and
  sequences listed in `qualify_c2.py` are excluded. Its domain objects
  are included. These checks cover committed state at settled boundaries.
  They cannot detect rolled-back writes or establish snapshot isolation.
* Three predeclared faults failed at the intended checks. Alchemy's
  substituted current owner failed `decision`, Cohesive's stale starting
  assignment failed `before`, and a same-value conventional update
  failed `preview/writes` on `public.partner_orders`.
* An extra [declaration probe](controls/transition.patch) changes just
  the existing transition to take the owner from the warehouse field.
  With no preview code edits, the observed owner became `east`, failing
  `after`. This checks that the preview actually follows that declaration.

## Reproduce

Use [the C1 reproduction steps](../README.md#reproduction) to produce
`$root/<arm>` and `$root/<arm>-final`. Use fresh output paths and the same
disconnected images. New dumps and generated IDs have their own hashes.

```sh
python3.11 -m unittest discover -s .
for arm in conventional cohesive alchemy; do
    python3.11 qualify_c2.py "$root" "$arm" "$out/$arm"
done
```

For the additional C1 regression, run this inside the loop after each
successful grade.

```sh
python3.11 - "$root" "$out/$arm" <<'PY'
from pathlib import Path
from qualify_c2 import c1, dump, inputs, parent, read_json
import sys
root, work = map(Path, sys.argv[1:])
grade = read_json(work / "result.json")
arm = grade["arm"]
_, _, keys = inputs(root, arm)
handoff = read_json(root / arm / "handoff.json")
source = work / "reference"
if grade["kind"] != "passed" or parent.digest(source) != grade["source"]:
    raise ValueError("Expected the graded C2 application")
with parent.application(source, arm, root / arm / "parent.dump", handoff["parent"],
                        work / "regression.dump", upgrade=True) as (host, _, runtime, tokens):
    result = c1.exercise(host, runtime, tokens, keys)
dump(work / "regression.json", result)
print(arm, result)
PY
```

Each control must exit nonzero and produce `kind=behavioral` with the
specific observation recorded in [results.json](results.json). A build
or setup failure is inconclusive. Run separately.

```sh
python3.11 qualify_c2.py "$root" conventional "$out/write" --control write
python3.11 qualify_c2.py "$root" cohesive "$out/retained" --control retained
python3.11 qualify_c2.py "$root" alchemy "$out/actor" --control actor
python3.11 qualify_c2.py "$root" cohesive "$out/transition" --control transition
```
