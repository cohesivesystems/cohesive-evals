"""Reconstruct the three warehouse trajectories and audit frozen dispatches without running an author."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from budget import GROWTH
from calibration import measurements
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.fulfillment_history import ARMS
from participant import files
from sdk_release import checked
from warehouse_grade import ROOT, STAGES
from warehouse_search import IMAGE

sys.path.insert(0, str(ROOT / "search-cutover"))
from feed import extend_feed

EVIDENCE = Path(__file__).resolve().parent / "evidence"
RUN = EVIDENCE / "warehouse-01"
RANKED = EVIDENCE / "growth-17"
PROTOCOL = read_json(RUN / "protocol.json")
ELASTIC = PROTOCOL["searchManifest"]


def apply(work, patch, *, relock=False):
    """Reapply one trusted diff. Only the older native tests require a version change and a new lock."""
    data = patch.read_bytes()
    if not data:
        return
    args = ["git", "apply", "--no-index"]
    if relock:
        args.append("--exclude=tests/Fulfillment.Tests/packages.lock.json")
        data = data.replace(b"0.1.0-eval.1271e64a", b"0.1.0-eval.bfed4d41")
    subprocess.run(args, input=data, cwd=work, check=True)


def rebuild(arm, ranked, feed, output, cache):
    """Reconstruct each frozen submission on its own checked parent. Reject source drift before applying edits."""
    start = ranked / arm / "work"
    if files(start) != read_json(RANKED / "inputs.json")["stages"]["ranked"]["arms"][arm]["source"]:
        raise ValueError(f"Unexpected ranked starter for {arm}")
    for stage in STAGES:
        folder = RUN / stage / arm
        work = output / stage / arm
        shutil.copytree(start, work)
        if stage == "historical":
            parent = read_json(folder / "input/checkpoint.json")["parent"]
            apply(work, EVIDENCE / parent / "submission.patch", relock=arm == "cohesive")
            if arm == "cohesive":
                apply(work, folder / "input/sdk-lock.patch")
        elif stage == "search-cutover":
            extend_feed(work, arm, feed, cache, ELASTIC)
        if files(work) != read_json(folder / "input/checkpoint.json")["source"]:
            raise ValueError(f"Different starting source for {stage}/{arm}")
        if arm == "cohesive-mcp" and stage != "historical":
            # Both repeats start at the original qualified checkpoint. Neither feeds its sibling.
            alternate = output / "refresh-repeat" / stage / arm
            shutil.copytree(work, alternate)
            apply(alternate, folder / "refresh-repeat/submission.patch")
        apply(work, folder / "session/submission.patch")
        start = work
        repair = folder / "repair/submission.patch"
        if repair.exists():
            start = output / "repair" / stage / arm
            shutil.copytree(work, start)
            apply(start, repair)


def check_stores(folder, required_search):
    """Check the database and, when applicable, the Elasticsearch snapshot against the checkpoint."""
    seed = read_json(folder / "checkpoint.json")
    checked(folder / "database.dump", seed["databaseSha256"])
    if required_search:
        checked(folder / "search.tar.gz", seed["searchSha256"])
    return seed


def check_parent(stage, arm, folder, seed):
    """Verify the graded parent of each task against the preceding session or disclosed repair."""
    originals = read_json(RANKED / "inputs.json")
    if any(PROTOCOL[k] != originals[k] for k in ("sdk", "image", "limit", "policy", "wallSeconds",
                                                "manifest", "tools", "execServer")) or PROTOCOL["searchImage"] != IMAGE:
        raise ValueError("The rehearsal SDK, image or budget changed")
    checked(ROOT / stage / "task.md", PROTOCOL["tasks"][stage])
    if stage == "historical":
        prior = "growth-17" if arm == "cohesive-mcp" else "growth-09"
        parent = EVIDENCE / prior / "ranked" / arm
        if seed["inputDatabaseSha256"] != originals["stages"]["ranked"]["arms"][arm]["databaseSha256"]:
            raise ValueError(f"Changed ranked fixture for {arm}")
        if seed["parent"] != str(parent.relative_to(EVIDENCE)) or seed["ranked"] != read_json(parent / "grade.json"):
            raise ValueError(f"Unexpected ranked qualification for {arm}")
    else:
        previous = RUN / STAGES[STAGES.index(stage) - 1] / arm
        parent = previous / ("repair" if (previous / "repair").exists() else "session")
        if seed["parent"] != str(parent.relative_to(RUN)):
            raise ValueError(f"Broken lineage for {folder}")
        checked(parent / "grade.json", seed["parentGrade"])
    if read_json(parent / "grade.json")["kind"] != "passed":
        raise ValueError(f"Unqualified parent at {parent}")
    checked(parent / "submission.patch", seed["parentPatch"])


def check_control(stage, folder):
    """Require the new request to fail on the unmodified app at the intended observation."""
    labels = {"historical": ("invalid-rate", 400), "search-cutover": ("start", 202),
              "reassignment": ("review-status", 200)}
    label, status = labels[stage]
    control = read_json(folder / "control.json")
    if control != dict(kind="behavioral", assertion=label, expected=status, observed=404):
        raise ValueError(f"Unexpected pre-feature control for {folder}")


def publication_checks(run, arm, repeat, grade):
    """Separate the cutover task from its stronger downstream version check on a restored cluster."""
    archive = run / "restore-control" if repeat else RUN / "reassignment" / arm / "input"
    observation = read_json(run / "restart.json")
    checked(archive / "database.dump", observation["databaseSha256"])
    checked(archive / "search.tar.gz", observation["searchSha256"])
    stable = observation["before"] == observation["after"]
    if not observation["exactPages"] or stable != (grade["kind"] == "passed"):
        raise ValueError(f"Inconsistent restart comparison at {run}")
    if stable:
        if grade["restoredVersions"] != observation["before"]:
            raise ValueError(f"Wrong inherited versions at {run}")
        return grade["kind"], "passed"
    if grade.get("assertion") != "restore-documents-and-versions":
        raise ValueError(f"Unexpected cutover failure at {run}")
    for site, previous in grade["expected"].items():
        current = grade["observed"][site]
        if (previous["source"] != current["source"] or observation["before"][site] != previous["version"]
                or observation["after"][site] != current["version"]):
            raise ValueError(f"Could not reproduce the version-only failure at {site}")
    return read_json(run / "task-only.json")["kind"], grade["kind"]


def audit(stage, arm, *, repeat=False):
    """Verify task, tools, stores and usage separately for each frozen development attempt."""
    folder = RUN / stage / arm
    run = folder / ("refresh-repeat" if repeat else "session")
    if repeat:
        control = read_json(RUN / "refresh-control.json")
        checked(run / "dispatch.json", control["dispatch"][stage])
    seed = check_stores(folder / "input", stage == "reassignment")
    check_stores(run, stage != "historical")
    check_parent(stage, arm, folder, seed)
    check_control(stage, folder)
    pins = read_json(folder / "input/pins.json")
    dispatch = read_json(checked(run / "dispatch.json", pins["dispatchSha256"][arm]))
    reference = read_json(RANKED / "ranked/cohesive-mcp/dispatch.json")
    fixed = ("model", "controller", "authorImage", "seconds", "tokens", "tokenPolicy")
    if any(dispatch[key] != reference[key] for key in fixed):
        raise ValueError(f"Author settings changed for {folder}")
    if dispatch["arm"] != arm or any(dispatch[key] != seed[key] for key in ("databaseSha256", "source", "authorImage")):
        raise ValueError(f"Checkpoint mismatch for {folder}")
    baseline = "growth-17" if arm == "cohesive-mcp" else "growth-09"
    packet = read_json(EVIDENCE / baseline / "ranked" / arm / "dispatch.json")["packet"]
    old = GROWTH.prompt((EVIDENCE / "growth-08/ranked-task.md").read_text())
    expected = GROWTH.prompt((ROOT / stage / "task.md").read_text()) + packet.removeprefix(old)
    if dispatch["packet"] != expected:
        raise ValueError(f"Unexpected task or instructions for {folder}")
    session = read_json(run / "session.json")
    inventory = read_json(RANKED / "pins.json")
    keys = ["execServer"]
    if arm == "cohesive-mcp":
        keys.extend(("tools", "containerOptions", "serverDll", "serverTreeSha256"))
    if {key: value for key, value in pins.items() if key != "dispatchSha256"} != {key: inventory[key] for key in keys}:
        raise ValueError(f"Tool pins changed for {folder}")
    if session["tools"] != ({"cohesive": inventory["tools"]} if arm == "cohesive-mcp" else {}):
        raise ValueError(f"Tool exposure changed for {folder}")
    counts = measurements(run, arm, session, GROWTH)
    grade = read_json(run / "grade.json")
    if grade["kind"] not in {"passed", "behavioral", "setup", "build"}:
        raise ValueError(f"Missing completed grade at {run}")
    task, handoff = grade["kind"], None
    if stage == "search-cutover":
        task, handoff = publication_checks(run, arm, repeat, grade)
    tests = run / "submitted-tests.json"
    submitted = read_json(tests) if tests.exists() else []
    test_result = "missing"
    if submitted:
        test_result = "failed" if any(t["exitCode"] for t in submitted) else "passed"
    output = session["usage"]["outputTokens"]
    return dict(stage=stage, arm=arm, trial=run.name, stop=session["stop"],
                output=output, inputGrowth=counts["charged"] - output,
                charged=counts["charged"], overrun=counts["overrun"],
                seconds=session["elapsedSeconds"], mcp=counts["mcp"], shell=counts["shell"],
                submitted=test_result, task=task, versionHandoff=handoff,
                assertion=grade.get("assertion"), patch=sha(run / "submission.patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--rebuild", nargs=3, type=Path, metavar=("RANKED", "ELASTIC_FEED", "OUTPUT"))
    parser.add_argument("--cache", type=Path, default=Path.home() / ".nuget/packages")
    args = parser.parse_args()
    rows = [audit(stage, arm) for stage in STAGES for arm in ARMS]
    rows.extend(audit(stage, "cohesive-mcp", repeat=True) for stage in STAGES[1:])
    if args.rebuild:
        for arm in ARMS:
            rebuild(arm, *args.rebuild, args.cache)
    dump(args.report, rows)
