"""Reconcile repair boundaries with private retained sources and cumulative controller records."""
from cohesive_evals.harness.budget import Meter, token_update
from paired_navigation import BUDGET, read_json
from passing_source import files, source_identity


def audit_repair(session, events, summary, final):
    """Reject ledger or snapshot drift and keep verification separate from participant commands."""
    check = summary["verification"]
    total = summary["budget"]["charged"]
    meter = Meter(BUDGET, require_last=True)
    openings = []
    for event in events:
        update = token_update(event)
        if update:
            meter.update(*update)
        if event["method"] == "item/completed" and event["params"]["item"]["type"] == "userMessage":
            openings.append(meter.charged if meter.usage else 0)
    if meter.charged != total or openings[0] != 0:
        raise ValueError("Incorrect thread usage")
    if not check:
        if len(openings) != 1 or summary["stop"] not in {"wall-budget", "token-budget"}:
            raise ValueError("Expected a bounded session")
        return dict(draft="no-budget", draftScans=None, draftTokens=total, remaining=0, repairTokens=0,
                    checkSeconds=None, handoffSeconds=None, changedTests=None, changedProduction=None,
                    recovered=False, regressed=False)
    draft = session / "verification"
    data = read_json(draft / "outcome.json")
    if any(check[k] != v for k, v in data.items()) or source_identity(draft / "work") != data["digest"]:
        raise ValueError("Draft verification mismatch")
    if openings != [0, check["charged"]] or check["charged"] + check["remaining"] != BUDGET.limit:
        raise ValueError("Repair reset usage or received a different budget")
    before = files(draft / "work")
    after = files(session / "work")
    changed = [p for p in before.keys() | after.keys()
               if not {"bin", "obj", ".git", "__pycache__"}.intersection(p.split("/"))
               and before.get(p) != after.get(p)]
    passed = check["outcome"] == "passed"
    final_passed = final["outcome"] == "passed"
    return dict(draft=check["outcome"], draftScans=check["scans"], draftTokens=check["charged"],
                remaining=check["remaining"], repairTokens=total-check["charged"],
                checkSeconds=check["verificationSeconds"], handoffSeconds=check["seconds"],
                changedTests=sum(p.startswith("tests/") for p in changed),
                changedProduction=sum(p.startswith("src/") for p in changed),
                recovered=not passed and final_passed, regressed=passed and not final_passed)
