"""Reconstruct the three warehouse trajectories and audit frozen dispatches without running an author."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from cohesive_evals.harness.budget import GROWTH
from calibration import measurements
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.fulfillment_history import ARMS
from participant import files
from sdk_release import checked
from warehouse_grade import INTEGRATIONS, ROOT, STAGES, verify_reservation
from warehouse_search import IMAGE

sys.path.insert(0, str(ROOT / "search-cutover"))
from feed import extend_feed

EVIDENCE = Path(__file__).resolve().parent / "evidence"
PROVIDERS = EVIDENCE / "provider-01"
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


def copy_with_provider_sdk(work, target, packages):
    """Replace the native feed in a new application copy, verifying every package against the published manifest."""
    manifest = read_json(PROVIDERS / "sdk.json")
    checked(packages / "dependency-manifest.json", sha(PROVIDERS / "sdk.json"))
    shutil.copytree(work, target, ignore=shutil.ignore_patterns("Cohesive.*.nupkg"))
    for package in manifest["packages"]:
        shutil.copy(checked(packages / package["file"], package["sha256"]), target / "packages")


def rebuild_provider(work, output, arm, packages):
    """Fork MCP before its payment patch, or upgrade the completed code-only submission in a copy."""
    folder = PROVIDERS / "payment" / arm
    target = output / PROVIDERS.name / arm
    if arm == "cohesive-mcp":
        shutil.copytree(work, target)
        apply(target, folder / "session/submission.patch")
    elif arm == "cohesive":
        copy_with_provider_sdk(work, target, packages)
        apply(target, folder / "adapter/submission.patch")


def rebuild(arm, ranked, feed, output, cache, integration_feed=None, provider_feed=None):
    """Reconstruct each frozen submission on its own checked parent. Reject source drift before applying edits."""
    start = ranked / arm / "work"
    if files(start) != read_json(RANKED / "inputs.json")["stages"]["ranked"]["arms"][arm]["source"]:
        raise ValueError(f"Unexpected ranked starter for {arm}")
    stages = STAGES + INTEGRATIONS if integration_feed else STAGES
    for stage in stages:
        folder = evidence(stage) / stage / arm
        work = output / stage / arm
        shutil.copytree(start, work)
        if stage == "historical":
            parent = read_json(folder / "input/checkpoint.json")["parent"]
            apply(work, EVIDENCE / parent / "submission.patch", relock=arm == "cohesive")
            if arm == "cohesive":
                apply(work, folder / "input/sdk-lock.patch")
        elif stage == "search-cutover":
            extend_feed(work, arm, feed, cache, ELASTIC)
        elif stage == "partner-reservation" and arm != "conventional":
            protocol = read_json(evidence(stage) / "protocol.json")
            manifest = read_json(checked(integration_feed / "dependency-manifest.json", protocol["integrationsManifest"]))
            package = f'Cohesive.Integrations.{manifest["packageVersion"]}.nupkg'
            shutil.copy(checked(integration_feed / package, protocol["integrationPackage"]), work / "packages")
        if files(work) != read_json(folder / "input/checkpoint.json")["source"]:
            raise ValueError(f"Different starting source for {stage}/{arm}")
        if arm == "cohesive-mcp" and stage in ("search-cutover", "reassignment"):
            # Both repeats start at the original qualified checkpoint. Neither feeds its sibling.
            alternate = output / "refresh-repeat" / stage / arm
            shutil.copytree(work, alternate)
            apply(alternate, folder / "refresh-repeat/submission.patch")
        if provider_feed and stage == "payment" and arm == "cohesive-mcp":
            rebuild_provider(work, output, arm, provider_feed)
        apply(work, folder / "session/submission.patch")
        if provider_feed and stage == "payment" and arm == "cohesive":
            rebuild_provider(work, output, arm, provider_feed)
        start = work
        if stage == "payment" and arm == "cohesive-mcp":
            # The typed control changes the completed submission, never the starting checkpoint.
            replay = output / "typed" / stage / arm
            shutil.copytree(work, replay)
            apply(replay, folder / "typed/submission.patch")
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


def evidence(stage):
    """Keep the original warehouse report unchanged when evaluating descendants."""
    return EVIDENCE / "integrations-01" if stage in INTEGRATIONS else RUN


def check_integration(stage, arm, seed):
    """Link each dispatch to the graded parent and, for payments, its external identity."""
    protocol = read_json(evidence(stage) / "protocol.json")
    fixed = {key: value for key, value in PROTOCOL.items() if key not in ("tasks", "prior")}
    if protocol["prior"] != RUN.name or any(protocol[key] != value for key, value in fixed.items()):
        raise ValueError("The warehouse pins changed")
    checked(ROOT / stage / "task.md", protocol["tasks"][stage])
    prior = "reassignment" if stage == "partner-reservation" else "partner-reservation"
    parent = evidence(prior) / prior / arm / "session"
    if seed["parent"] != str(parent.relative_to(EVIDENCE)):
        raise ValueError("Unexpected parent")
    checked(parent / "submission.patch", seed["parentPatch"])
    grade = read_json(parent / "grade.json")
    field = "priorReassignment" if prior == "reassignment" else "priorPartner"
    if grade["kind"] != "passed" or grade != seed[field]:
        raise ValueError("Unqualified parent")
    if stage == "partner-reservation" and seed["versions"].get("H") != grade["unrelatedVersion"]:
        raise ValueError("Unrelated warehouse page was rewritten")
    if stage == "payment":
        verify_reservation(evidence(stage) / stage / arm / "input", seed, grade)


def check_parent(stage, arm, folder, seed):
    """Verify the graded parent of each task against the preceding session or disclosed repair."""
    if stage in INTEGRATIONS:
        return check_integration(stage, arm, seed)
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
              "reassignment": ("review-status", 200), "partner-reservation": ("invalid-quantity", 400),
              "payment": ("invalid-amount", 400)}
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


def wire_grade(stage, result):
    """Check the task-specific witness counts separately from the main crash grade."""
    if result.get("kind") in {"behavioral", "build", "setup"}:
        return result["kind"]
    if stage == "partner-reservation":
        expected = dict(seed=112, commands=64, groups=4, orders=6, providerReservations=6)
        valid = result == expected
    else:
        approved = result.get("authorized", 0)
        declined = result.get("declined", 0)
        valid = (result.get("seed") == 114 and result.get("commands") == 64 and result.get("restartGroups") == 4
                 and approved > 0 and declined > 0 and approved + declined == 6)
    if not valid:
        raise ValueError(f"Incomplete wire workload for {stage}")
    return "passed"


def integration_checks(stage, arm, run):
    """Read the separate crash and wire grades, including the original warehouse control when retained."""
    result = dict(wire=wire_grade(stage, read_json(run / "wire.json")),
                  lifecycle=read_json(run / "retained-offline.json")["compared"])
    if stage == "payment":
        result["lostDecline"] = read_json(run / "decline-fault.json")["kind"]
        retained = read_json(run / "retained-reassignment.json")
        original = read_json(RUN / "reassignment" / arm / "session/grade.json")
        if retained["kind"] == "passed" and retained != original:
            raise ValueError("The regraded warehouse history differs from the original")
        result["reassignment"] = retained["kind"]
    return result


def payment_replay(arm, replay):
    """Report a maintainer replay separately and refuse different migration or test commands."""
    frozen = evidence("payment") / "payment" / arm / "session"
    if read_json(frozen / "migration-args.json") != read_json(replay / "migration-args.json"):
        raise ValueError("Payment replay changed the migration")
    tests = read_json(replay / "submitted-tests.json")
    original = read_json(frozen / "submitted-tests.json")
    if not tests or [r["command"] for r in tests] != [r["command"] for r in original]:
        raise ValueError("Payment replay changed the submitted checks")
    return dict(stage="payment", arm=arm, trial=replay.name, parentPatch=sha(frozen / "submission.patch"),
                patch=sha(replay / "submission.patch"), task=read_json(replay / "grade.json")["kind"],
                submitted="failed" if any(t["exitCode"] for t in tests) else "passed",
                **integration_checks("payment", arm, replay))


def check_provider_upgrade(original, updated):
    """Only the MCP server may change. Compare all remaining pins, including the original dispatch hash."""
    changed = {key for key in original.keys() | updated.keys() if original.get(key) != updated.get(key)}
    server = {"serverDll", "serverTreeSha256"}
    if changed != server or not server.issubset(updated):
        raise ValueError("Expected a server-only upgrade for the payment repeat")


def audit(stage, arm, *, repeat=False, provider=False):
    """Verify task, tools, stores and usage separately for each frozen development attempt."""
    folder = evidence(stage) / stage / arm
    run = folder / ("refresh-repeat" if repeat else "session")
    if provider:
        run = PROVIDERS / stage / arm / "session"
    if repeat:
        control = read_json(RUN / "refresh-control.json")
        checked(run / "dispatch.json", control["dispatch"][stage])
    seed = check_stores(folder / "input", stage in ("reassignment", *INTEGRATIONS))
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
    if stage == "payment":
        expected = expected.replace("{reservedOrderId}", seed["reservedOrderId"])
    if dispatch["packet"] != expected:
        raise ValueError(f"Unexpected task or instructions for {folder}")
    session = read_json(run / "session.json")
    inventory = read_json(RANKED / "pins.json")
    keys = ["execServer"]
    if arm == "cohesive-mcp":
        keys.extend(("tools", "containerOptions", "serverDll", "serverTreeSha256"))
    if {key: value for key, value in pins.items() if key != "dispatchSha256"} != {key: inventory[key] for key in keys}:
        raise ValueError(f"Tool pins changed for {folder}")
    if provider:
        check_provider_upgrade(pins, read_json(run.parent / "pins.json"))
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
    row = dict(stage=stage, arm=arm, trial=run.name, stop=session["stop"],
                output=output, inputGrowth=counts["charged"] - output,
                charged=counts["charged"], overrun=counts["overrun"],
                seconds=session["elapsedSeconds"], mcp=counts["mcp"], shell=counts["shell"],
                submitted=test_result, task=task, versionHandoff=handoff,
                assertion=grade.get("assertion"), patch=sha(run / "submission.patch"))
    if stage in INTEGRATIONS:
        row.update(integration_checks(stage, arm, run))
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--rebuild", nargs=3, type=Path, metavar=("RANKED", "ELASTIC_FEED", "OUTPUT"))
    parser.add_argument("--cache", type=Path, default=Path.home() / ".nuget/packages")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--providers", action="store_true", help="Report payment discovery and the adapter replay")
    parser.add_argument("--provider-feed", type=Path, help="Downloaded SDK release for provider reconstruction")
    scope.add_argument("--integrations", action="store_true", help="Report reservation and payment instead")
    parser.add_argument("--integration-feed", type=Path, help="Pinned Integrations supplement for reconstruction")
    args = parser.parse_args()
    if args.rebuild and (args.integrations or args.providers) and not args.integration_feed:
        parser.error("Integration rebuild requires --integration-feed")
    if args.providers:
        if args.rebuild and not args.provider_feed:
            parser.error("Provider rebuild requires --provider-feed")
        rows = [audit("payment", "cohesive-mcp", provider=True),
                payment_replay("cohesive", PROVIDERS / "payment/cohesive/adapter")]
    elif args.integrations:
        rows = [audit(stage, arm) for stage in INTEGRATIONS for arm in ARMS]
        rows.append(payment_replay("cohesive-mcp", evidence("payment") / "payment/cohesive-mcp/typed"))
    else:
        rows = [audit(stage, arm) for stage in STAGES for arm in ARMS]
        rows.extend(audit(stage, "cohesive-mcp", repeat=True) for stage in STAGES[1:])
    if args.rebuild:
        for arm in ARMS:
            rebuild(arm, *args.rebuild, args.cache, args.integration_feed if args.integrations or args.providers else None,
                    args.provider_feed if args.providers else None)
    dump(args.report, rows)
