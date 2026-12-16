"""Validate settlement lineage, reproduce frozen application trees and report independent grades."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

from cohesive_evals.harness.budget import GROWTH
from calibration import measurements
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.fulfillment_history import ARMS
from participant import files
from sdk_release import checked, upgrade
from warehouse_replay import EVIDENCE, ROOT, apply, check_stores, copy_with_provider_sdk

RUN = EVIDENCE / "settlement-01" / "settlement"
REPEAT = EVIDENCE / "settlement-02"
TOOL_REPEAT = REPEAT / "mcp-repeat"
DELIVERY = RUN.parent / "refund-replay/recovery.json"
ORIGINAL_SDK = read_json(EVIDENCE / "provider-01/sdk.json")["sourceRevision"][:8]
PAYMENT = EVIDENCE / "integrations-01" / "payment"


def verify_decisions(seed, decisions, reservations):
    """Require distinct approved and declined orders with the corresponding partner receipts."""
    orders = [seed["reservedOrderId"], seed["declinedOrderId"]]
    if len(set(orders)) != 2 or len(decisions) != 2 or len(reservations) != 2:
        raise ValueError("Expected two distinct payment orders")
    approved, declined = decisions
    if (approved[1:4] != [orders[0], 1200, "USD"] or not approved[4] or approved[5] != 0
            or declined[1:] != [orders[1], 50001, "USD", None, 1]):
        raise ValueError("Payment decision changed")
    for index, row in enumerate(reservations):
        if row[1:4] != [orders[index], "partner-widget", 2 - index] or not row[4]:
            raise ValueError("Reservation changed")


def checkpoint(arm):
    """Link the parent grade, physical stores and original order identity before accepting a new run."""
    archive = RUN / arm / "input"
    seed = check_stores(archive, True)
    prior = PAYMENT / arm
    checked(prior / "session/submission.patch", seed["parentPatch"])
    expected = read_json(prior / "session/grade.json")
    if expected["kind"] != "passed" or read_json(archive / "parent-grade.json") != expected:
        raise ValueError("Unqualified payment parent")
    payments = read_json(checked(archive / "payment-ledger.json", seed["paymentSha256"]))
    reservations = read_json(checked(archive / "provider-ledger.json", seed["providerSha256"]))
    verify_decisions(seed, payments, reservations)
    if reservations[:1] != read_json(prior / "input/provider-ledger.json"):
        raise ValueError("Substituted reservation")
    control = read_json(RUN / arm / "control.json")
    if control != dict(kind="behavioral", assertion="refund-before-capture", expected=409, observed=404):
        raise ValueError("Unchanged starter did not fail as predicted")
    return seed


def verify_tool(feed, pins):
    """Reproduce the author driver's MCP tree hash from the verified SDK tool archive."""
    package, = feed.glob("Cohesive.Adapters.Mcp.Development.*.nupkg")
    prefix = "tools/net10.0/any/"
    with zipfile.ZipFile(package) as archive:
        assets = {name.removeprefix(prefix): hashlib.sha256(archive.read(name)).hexdigest()
                  for name in archive.namelist() if name.startswith(prefix)}
    digest = hashlib.sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()
    if digest != pins["serverTreeSha256"] or assets["Cohesive.Adapters.Mcp.Development.dll"] != pins["serverDll"]:
        raise ValueError("Different MCP package")


def rebuild(arm, parents, packages, output, *, submitted=True, delivery_feed=None, tool_feed=None):
    """Apply SDK-only edits to the reconstructed payment parent, then optionally the frozen submission."""
    archive = RUN / arm / "input"
    source = parents / "payment" / arm
    target = output / arm
    if arm == "conventional":
        shutil.copytree(source, target)
    else:
        copy_with_provider_sdk(source, target, packages)
        apply(target, archive / "upgrade.patch")
        if arm == "cohesive-mcp":
            verify_tool(packages, read_json(archive / "pins.json"))
    if files(target) != checkpoint(arm)["source"]:
        raise ValueError(f"Different settlement checkpoint for {arm}")
    run = RUN / arm / "session"
    if delivery_feed is not None:
        run = REPEAT / arm
        if arm != "conventional":
            upgrade(target, delivery_feed, ORIGINAL_SDK, read_json(DELIVERY)["manifestSha256"], include_tests=True)
        if arm == "cohesive-mcp":
            verify_tool(delivery_feed, read_json(run / "pins.json"))
        if files(target) != read_json(run / "dispatch.json")["source"]:
            raise ValueError(f"Different delivery starter for {arm}")
    if tool_feed is not None:
        if arm != "cohesive-mcp" or delivery_feed is None:
            raise ValueError("The MCP repeat needs the original delivery starter")
        run = TOOL_REPEAT
        verify_tool(tool_feed, read_json(run / "pins.json"))
    if submitted:
        apply(target, run / "submission.patch")


def check_upgrade(arm, source, updated, *, previous=ORIGINAL_SDK, release_path=DELIVERY, manifest_path=REPEAT / "sdk.json"):
    """Allow only the SDK replacement and its two project/lock pairs. Rebuild verifies all four files."""
    if arm == "conventional":
        if updated != source:
            raise ValueError("Conventional starter changed")
        return
    release = read_json(release_path)
    manifest = read_json(checked(manifest_path, release["manifestSha256"]))
    packages = {"packages/" + p["file"]: p["sha256"] for p in manifest["packages"]}
    revision = release["sourceRevision"][:8]
    expected = {}
    for path, digest in source.items():
        if path.startswith("packages/Cohesive."):
            path = path.replace(previous, revision)
            digest = packages[path]
        elif path in ("src/Fulfillment.Application/Fulfillment.Application.csproj",
                      "src/Fulfillment.Application/packages.lock.json",
                      "tests/Fulfillment.Tests/Fulfillment.Tests.csproj",
                      "tests/Fulfillment.Tests/packages.lock.json"):
            digest = updated[path]
        expected[path] = digest
    if updated != expected:
        raise ValueError(f"Unexpected SDK or inherited source change for {arm}")


def check_tool_change(previous, current):
    """Require the same dispatch digest, runtime and capabilities, changing only the server build."""
    server = ("serverDll", "serverTreeSha256")
    expected = {**previous, **{key: current[key] for key in server}}
    if current != expected or any(previous[key] == current[key] for key in server):
        raise ValueError("Expected only a new MCP server build")


def validate_dispatch(arm, seed, session, run):
    """Reconstruct the participant packet, retaining the exact original model, tools and budget."""
    delivery = run.parent == REPEAT
    pins = read_json(run / "pins.json" if delivery else RUN / arm / "input/pins.json")
    if run == TOOL_REPEAT:
        # The independent server probe must use the same pre-authoring export.
        control = read_json(run / "discovery.json")
        original = read_json(REPEAT / "discovery.json")["afterAuthoring"]["original"]
        if control["beforeAuthoring"]["snapshot"] != original["snapshot"]:
            raise ValueError("Discovery control used a different application snapshot")
        checked(run / "events.jsonl.gz", control["traceSha256"])
        baseline = REPEAT / arm
        check_tool_change(read_json(baseline / "pins.json"), pins)
        checked(run / "dispatch.json", sha(baseline / "dispatch.json"))
    prior = PAYMENT / arm
    previous = read_json(prior / "input/pins.json")
    for key in ("execServer", "containerOptions", "tools"):
        if pins.get(key) != previous.get(key):
            raise ValueError(f"Different {key} for {arm}")
    if session["tools"] != ({"cohesive": pins["tools"]} if arm == "cohesive-mcp" else {}):
        raise ValueError(f"Unexpected tool exposure for {arm}")
    dispatch = read_json(checked(run / "dispatch.json", pins["dispatchSha256"][arm]))
    expected = read_json(prior / "session/dispatch.json")
    prior_task = GROWTH.prompt((ROOT / "payment/task.md").read_text())
    old = prior_task.replace("{reservedOrderId}", seed["reservedOrderId"])
    if not expected["packet"].startswith(old):
        raise ValueError("Unexpected parent task")
    task = GROWTH.prompt((ROOT / "settlement/task.md").read_text())
    for field in ("reservedOrderId", "declinedOrderId"):
        task = task.replace("{" + field + "}", seed[field])
    expected.update(source=seed["source"], databaseSha256=seed["databaseSha256"],
                    packet=task + expected["packet"].removeprefix(old))
    if delivery:
        check_upgrade(arm, seed["source"], dispatch["source"])
        expected["source"] = dispatch["source"]
    if dispatch != expected:
        raise ValueError(f"Unexpected dispatch for {arm}")


def audit(arm, run):
    """Recompute the budget and retain separate labels for each independent qualification."""
    seed = checkpoint(arm)
    validate_dispatch(arm, seed, read_json(run / "session.json"), run)
    return grades(arm, run, arm, pending_required=run.parent == REPEAT)


def grades(arm, run, parent, *, pending_required):
    """Recompute one validated session's meter and compare retained checks to its actual parent."""
    check_stores(run, True)
    session = read_json(run / "session.json")
    counts = measurements(run, arm, session, GROWTH)
    main = read_json(run / "grade.json")
    wire = read_json(run / "wire.json")
    recovery = dict(kind="passed", crashes=2, captures=1, refunds=1, racingPosts=16, reviews=3)
    if main["kind"] == "passed" and main != recovery:
        raise ValueError("Incomplete recovery evidence")
    if wire["kind"] == "passed" and wire != dict(kind="passed", seed=192, replays=64, restarts=4, captures=4, refunds=2):
        raise ValueError("Incomplete replay evidence")
    prior = read_json(run / "retained-payment.json")
    if prior["kind"] == "passed" and prior != read_json(PAYMENT / parent / "session/grade.json"):
        raise ValueError("The earlier payment check changed")
    lifecycle = read_json(run / "retained-offline.json")
    if lifecycle != dict(read_json(PAYMENT / parent / "session/retained-offline.json"), arm=arm):
        raise ValueError("The earlier lifecycle workload changed")
    tests = read_json(run / "submitted-tests.json")
    submitted = "missing"
    if tests:
        submitted = "failed" if any(test["exitCode"] for test in tests) else "passed"
    result = dict(
        arm=arm, charged=counts["charged"], output=session["usage"]["outputTokens"],
        mcp=counts["mcp"], shell=counts["shell"], stop=session["stop"], seconds=session["elapsedSeconds"],
        grade=main["kind"], assertion=main.get("assertion"), wire=wire["kind"],
        wireAssertion=wire.get("assertion"), submitted=submitted,
        payment=prior["kind"], lifecycle=lifecycle["compared"], patch=sha(run / "submission.patch"),
    )
    if pending_required:
        pending = read_json(run / "pending.json")
        expected = dict(recovery, crashes=3, racingPosts=20, pendingRetries=4)
        if pending["kind"] == "passed" and pending != expected:
            raise ValueError("Incomplete pending-retry grade")
        result.update(pending=pending["kind"], pendingAssertion=pending.get("assertion"))
        # Keep transport retries distinct from the number of committed movements.
        for name, grade in (("grade", main), ("pending", pending), ("wire", wire)):
            if grade["kind"] == "passed":
                calls = read_json(run / f"{name}.attempts.json")
                if calls["committed"] != grade["captures"] + grade["refunds"]:
                    raise ValueError(f"Inconsistent processor ledger for {arm}/{name}")
                result[name + "Posts"] = {key: count for key, count in calls["total"].items()
                                         if key.startswith("POST ")}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--rebuild", nargs=3, type=Path, metavar=("PAYMENT_ROOT", "SDK_FEED", "OUTPUT"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--delivery", action="store_true", help="Audit the fresh delivery SDK sessions")
    mode.add_argument("--mcp-repeat", action="store_true", help="Audit only the discovery tool repeat")
    parser.add_argument("--delivery-feed", type=Path, help="Application SDK for rebuilding either repeat")
    parser.add_argument("--tool-feed", type=Path, help="Separate development tool for the MCP repeat")
    args = parser.parse_args()
    delivery = args.delivery or args.mcp_repeat
    if bool(args.delivery_feed) != bool(delivery and args.rebuild):
        parser.error("--delivery-feed is required exactly when rebuilding a repeat")
    if bool(args.tool_feed) != bool(args.mcp_repeat and args.rebuild):
        parser.error("--tool-feed is required exactly when rebuilding the MCP repeat")

    runs = {arm: REPEAT / arm if delivery else RUN / arm / "session" for arm in ARMS}
    if args.mcp_repeat:
        runs = {"cohesive-mcp": TOOL_REPEAT}
    report = [audit(arm, run) for arm, run in runs.items()]
    if args.rebuild:
        for arm in runs:
            rebuild(arm, *args.rebuild, delivery_feed=args.delivery_feed, tool_feed=args.tool_feed)
    dump(args.report, report)
