"""Replay archived counters and audit budget rehearsals separately from framework scores."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha, trace_events
from cohesive_evals.fulfillment_history import ARMS, inventory
from cohesive_evals.harness.budget import CALIBRATION, ORIGINAL, Meter, token_update, uncached

HERE = Path(__file__).resolve().parent
GRAPH = HERE.parents[1] / "sequences/graph-v1.json"


def replay(trace, session, policy):
    """Confirm the first observed stop and count completed calls, including failed tool attempts."""
    meter = Meter(policy)
    alternate = Meter(ORIGINAL if policy == CALIBRATION else CALIBRATION)
    tools = Counter()
    terminal = None
    for event in trace_events(trace):
        update = token_update(event)
        if update is not None:
            meter.update(*update)
            alternate.update(*update)
        elif event["method"] == "item/completed":
            tools[event["params"]["item"]["type"]] += 1
        elif event["method"] == "turn/completed":
            terminal = event["params"]["turn"]["status"]
    if session["stop"] == "wall-budget" and session["elapsedSeconds"] < 2700:
        raise ValueError(f"Premature wall stop at {trace}")
    if meter.usage != session["usage"]:
        raise ValueError(f"Final usage mismatch at {trace}")
    if terminal is not None and terminal != session["stop"]:
        raise ValueError(f"Unexpected terminal status at {trace}")
    if meter.crossing is not None:
        if meter.crossing != meter.updates or session["stop"] != "token-budget":
            raise ValueError(f"Missed first crossing at {trace}")
    elif session["stop"] != "wall-budget" and not (session["stop"] == terminal == "completed"):
        raise ValueError(f"Unconfirmed stop at {trace}")
    return dict(**meter.summary(), otherPolicyFirstCrossing=alternate.crossing,
                shell=tools["commandExecution"], mcp=tools["mcpToolCall"], edits=tools["fileChange"])


def history():
    """Measure only observed prefixes. No archived session reveals behavior beyond its cutoff."""
    rows = inventory(GRAPH)["sessions"]
    for row in rows:
        if row["limit"] != ORIGINAL.limit or row["wallLimitSeconds"] != 2700:
            raise ValueError("Mixed historical budgets")
        base = HERE if row["task"] == "partial-release" else HERE.parent / row["task"]
        folder = ("partial-release-01", row["arm"]) if base == HERE else (row["arm"], "session")
        trace = base.joinpath("evidence", *folder, "events.jsonl.gz")
        if sha(trace) != row["traceSha256"]:
            raise ValueError("Unexpected historical trace")
        row.update(replay(trace, row, ORIGINAL))
    costs = [uncached(row["usage"]) for row in rows]
    return dict(sessions=len(rows), minCharged=min(costs), medianCharged=median(costs),
                maxCharged=max(costs), minUpdates=min(row["updates"] for row in rows),
                maxUpdates=max(row["updates"] for row in rows),
                reachedCandidate=sum(row["otherPolicyFirstCrossing"] is not None for row in rows))


def measurements(fresh, arm, session, policy=CALIBRATION):
    """Validate the final database and recompute every meter field from the controller trace."""
    if sha(fresh / "database.dump") != read_json(fresh / "checkpoint.json")["databaseSha256"]:
        raise ValueError(f"Unmatched final database for {arm}")
    counts = replay(fresh / "events.jsonl.gz", session, policy)
    if arm != "cohesive-mcp" and counts["mcp"]:
        raise ValueError(f"Unexpected semantic call for {arm}")
    if session["budget"] != {
        k: counts[k] for k in ("charged", "overrun", "updates", "firstCrossing")
    }:
        raise ValueError(f"Meter mismatch for {arm}")
    return counts


def submitted_result(fresh):
    """Report a participant suite's first failing command separately from the HTTP result."""
    tests = read_json(fresh / "submitted-tests.json")
    if tests == {"kind": "missing"} and fresh.parent.name in ("remainder", "ranked"):
        return "missing"
    # A submitted script may own its restore and build. Its exit code only
    # describes the whole command, so do not infer which substep failed.
    if not isinstance(tests, list) or not tests or any(
        not isinstance(t, dict) or not isinstance(t.get("command"), list) or len(t["command"]) < 2
        or type(t.get("exitCode")) is not int for t in tests
    ):
        raise ValueError(f"Invalid submitted test record at {fresh}")
    if len(tests) == 1 and tests[0]["command"][0] in ("sh", "bash", "python3"):
        return "passed" if tests[0]["exitCode"] == 0 else "script-failed"
    stages = ["restore", "build", "run"]
    if [t["command"][:2] for t in tests] != [["dotnet", stage] for stage in stages[:len(tests)]] or any(
        t["exitCode"] for t in tests[:-1]
    ):
        raise ValueError(f"Invalid submitted test sequence at {fresh}")
    failed = tests[-1]["exitCode"] != 0
    if not failed and len(tests) != len(stages):
        raise ValueError(f"Incomplete submitted tests at {fresh}")
    return tests[-1]["command"][1] + "-failed" if failed else "passed"


def rehearsal(root, arm):
    """Bind a fresh run to the matching source, archive, task, controller and tool inventory."""
    old = HERE / "evidence/partial-release-01" / arm
    fresh = root / arm
    dispatch = read_json(fresh / "dispatch.json")
    expected = read_json(old / "dispatch.json")
    task = (HERE / "partial-release.md").read_text()
    expected.update(tokens=CALIBRATION.limit, tokenPolicy=CALIBRATION.name,
                    packet=CALIBRATION.prompt(task) + expected["packet"].removeprefix(task))
    session = read_json(fresh / "session.json")
    before = read_json(old / "session.json")
    if dispatch != expected or session["tools"] != before["tools"]:
        raise ValueError(f"Unmatched rehearsal for {arm}")
    counts = measurements(fresh, arm, session)
    grade = read_json(fresh / "grade.json")
    submitted = submitted_result(fresh)
    return dict(arm=arm, stop=session["stop"], seconds=session["elapsedSeconds"],
                submittedTests=submitted,
                usage=session["usage"], **counts, emptyPatch=not (fresh / "submission.patch").stat().st_size,
                grade=grade["kind"], passed=len(grade["passed"]) if "passed" in grade else None,
                evidence={p.name: sha(p) for p in sorted(fresh.iterdir()) if p.is_file()})


def report(root):
    """Audit the original campaign and all three new sessions as separate development evidence."""
    return dict(version=1, scope="partial-release-calibration", graphSha256=sha(GRAPH),
                tokenPolicy=CALIBRATION.name, limit=CALIBRATION.limit, wallSeconds=2700,
                historicalPrefixes=history(), sessions=[rehearsal(root, arm) for arm in ARMS])


def grade_summary(path):
    """Count named successful observations only on a complete run, preserving failure kinds."""
    grade = read_json(path)
    result = dict(kind=grade["kind"])
    # Legacy readiness failures were folded into setup. Require a separate, reviewed
    # reproduction before assigning an application startup failure to a participant.
    evidence = path.with_name("startup.json")
    if path.name == "grade.json" and evidence.exists():
        review = read_json(evidence)
        if (grade["kind"] != "setup" or review["kind"] != "startup" or not review["reason"]
                or not review["diagnostic"] or review["exitCode"] in (0, 124)):
            raise ValueError(f"Unconfirmed startup classification at {path}")
        result = dict(kind="startup", originalKind=grade["kind"])
    elif grade["kind"] == "passed":
        if "scenarios" in grade:
            result["checks"] = sum(len(s["checks"]) for s in grade["scenarios"])
        else:
            result["checks"] = len(grade["checks"])
    elif grade["kind"] == "behavioral":
        result["assertion"] = grade["assertion"]
    return result


def verify_dependencies(pins, stages=("remainder", "ranked")):
    """Reject a changed feed, project or lockfile between tasks even if a dispatch matches it."""
    for arm in ARMS:
        manifests = []
        for stage in stages:
            source = pins["stages"][stage]["arms"][arm]["source"]
            installed = {k: v for k, v in source.items()
                         if k.startswith("packages/") or k.endswith((".csproj", "packages.lock.json"))}
            manifests.append(installed)
        if not manifests[0] or any(other != manifests[0] for other in manifests[1:]):
            raise ValueError(f"Dependency drift between tasks for {arm}")
        sdk = [k for k in manifests[0] if k.startswith("packages/Cohesive.")]
        if (arm != "conventional") != bool(sdk) or any(
            not k.endswith(f".{pins['sdk'][:8]}.nupkg") for k in sdk
        ):
            raise ValueError(f"Unexpected SDK for {arm}")


def checked_session(root, stage, arm, plan, packet, policy, guidance, *, sdk_lookup=False, pinned_tools=None):
    """Match a dispatch to the precommitted source, fixture, task and prior tool inventory."""
    folder = root / stage / arm
    seed = plan["arms"][arm]
    native = "cohesive" if arm == "cohesive-mcp" else arm
    archive = HERE.parent / stage / "evidence" / native / "database.dump"
    if sha(archive) != seed["databaseSha256"]:
        raise ValueError(f"Changed database for {stage}/{arm}")
    if arm == "cohesive-mcp" and seed != dict(plan["arms"]["cohesive"], arm=arm):
        raise ValueError(f"Different native inputs at {stage}")
    dispatch = read_json(folder / "dispatch.json")
    session = read_json(folder / "session.json")
    previous = HERE / "evidence/budget-01" / arm
    expected = read_json(previous / "dispatch.json")
    expected.update(source=seed["source"], databaseSha256=seed["databaseSha256"],
                    tokens=policy.limit, tokenPolicy=policy.name,
                    packet=policy.prompt(packet.read_text()) + (guidance / "guidance.txt").read_text())
    if "authorImage" in seed:
        expected["authorImage"] = seed["authorImage"]
    if arm == "cohesive-mcp":
        expected["packet"] += (guidance / "refresh.txt").read_text()
    expected_tools = read_json(previous / "session.json")["tools"]
    if pinned_tools is not None:
        if arm != "cohesive-mcp" or sdk_lookup:
            raise ValueError("An explicit inventory requires a single MCP treatment")
        expected_tools = {"cohesive": pinned_tools}
    elif sdk_lookup:
        expected_tools["cohesive"] = sorted([*expected_tools["cohesive"], "sdk"])
    if dispatch != expected or session["tools"] != expected_tools:
        raise ValueError(f"Dispatch drift for {stage}/{arm}")
    return session


def followup(root, *, policy=CALIBRATION, guidance=None, stages=("remainder", "ranked")):
    """Reconcile both independent fixture starts, exact prompts, evidence and retained checks."""
    pins = read_json(root / "inputs.json")
    if (pins["policy"], pins["limit"], pins["wallSeconds"]) != (policy.name, policy.limit, 2700):
        raise ValueError("Unexpected budget policy")
    if set(pins["stages"]) != set(stages):
        raise ValueError("Unexpected task set")
    verify_dependencies(pins, stages)
    rows = []
    for stage in stages:
        plan = pins["stages"][stage]
        packet = root / f"{stage}-task.md"
        if not packet.is_file():
            packet = HERE.parent / stage / "task.md"
        if sha(packet) != plan["packetSha256"]:
            raise ValueError(f"Changed request for {stage}")
        for arm in ARMS:
            folder = root / stage / arm
            session = checked_session(root, stage, arm, plan, packet, policy, guidance or root)
            counts = measurements(folder, arm, session, policy)
            retained = read_json(folder / "offline.json")
            submitted = submitted_result(folder)
            patch = (folder / "submission.patch").read_text()
            row = dict(task=stage, arm=arm, stop=session["stop"], seconds=session["elapsedSeconds"],
                       usage=session["usage"], **counts,
                       emptyPatch=not patch, instructions="+++ b/SUBMISSION.md" in patch.splitlines(),
                       submittedTests=submitted,
                       grade=grade_summary(folder / "grade.json"), offline=retained,
                       evidence={p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()})
            if stage == "ranked":
                row["retainedCancellation"] = grade_summary(folder / "cancellation.json")
            rows.append(row)
    return dict(version=1, scope="independent-checkpoint-calibration", sdk=pins["sdk"],
                inputsSha256=sha(root / "inputs.json"), tokenPolicy=pins["policy"],
                limit=pins["limit"], wallSeconds=pins["wallSeconds"], sessions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--followup", action="store_true", help="Audit cancellation and ranked picking")
    args = parser.parse_args()
    dump(args.output, followup(args.root) if args.followup else report(args.root))
