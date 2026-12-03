# Cancel the unshipped remainder

[Product request](task.md) · [Independent ledger](oracle.py) · [Live grader](grade.py)

Each arm inherits its own frozen first-session database. Conventional carries its submitted source. Both Cohesive arms received the existing qualified partial-release implementation as a **maintainer repair** after those submissions were frozen. All three applications passed the same 33 release observations before preparing these archives.

The evaluator added one stock item and its original three-unit reservation to the existing held order. The application released two units, shipped one and restarted. All arms read one authorized unit, two remaining, the same three-unit reservation and seven available. Each retained database archive and its source manifest is recorded under [evidence](evidence/).

The ledger enumerates all four reachable states and 12 edges from this fixture under one-unit shipment, cancellation and restart. The live grader runs both explicit serial orderings and three simultaneous races, each from its own restored database, then checks retry schedules after restart. Either legal race winner passes. The unchanged parent is the negative control.

## Fresh sessions

| Arm | Elapsed | Reported total tokens | Frozen result |
|---|---:|---:|---|
| Conventional | 54.6 s | 104,316 | Added both endpoints and a transaction, then failed on upgrade. The new database constraint rejected the pre-existing packed order. |
| Cohesive | 25.3 s | 129,491 | Source unchanged. Balance returned 404. |
| Cohesive + MCP | 16.1 s | 100,622 | Source unchanged. Balance returned 404. |

All three sessions hit the same token rule as the preceding task. The conventional failure occurred before the grader could exercise a race. Each arm's frozen patch, controller events and final database are under its evidence directory. No arm passed the cancellation task during its authoring session.

**Post-session conventional repair.** Allowing a null cancellation marker on existing orders fixed the migration. The same frozen grader then passed both serial schedules, three concurrent races and all scheduled post-restart retries (310 named observations). [Repair](repairs/conventional.patch) · [Observed outcomes](evidence/conventional/repaired-grade.json)

**Inherited release coverage.** Separate offline execution checked all 468 bounded command edges and 64 reproducible 32-command fuzz traces against each actual starting domain. Including the paths needed to reach each edge, the evaluator compared 3,452 intermediate outcomes per arm. Conventional executed the domain's Stateless-backed Apply method. Both Cohesive arms used Transition Assurance to execute the declared transitions. These checks qualify the repaired starting checkpoint.
