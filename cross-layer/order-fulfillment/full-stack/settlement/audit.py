"""Validate settlement lineage, reproduce frozen application trees and report independent grades."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

from budget import GROWTH
from calibration import measurements
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.fulfillment_history import ARMS
from participant import files
from sdk_release import checked
from warehouse_replay import EVIDENCE, ROOT, apply, check_stores, copy_with_provider_sdk

RUN = EVIDENCE / "settlement-01" / "settlement"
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


def rebuild(arm, parents, packages, output, *, submitted=True):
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
    if submitted:
        apply(target, RUN / arm / "session/submission.patch")


def validate_dispatch(arm, seed, session):
    """Reconstruct the participant packet, retaining the exact original model, tools and budget."""
    pins = read_json(RUN / arm / "input/pins.json")
    prior = PAYMENT / arm
    previous = read_json(prior / "input/pins.json")
    for key in ("execServer", "containerOptions", "tools"):
        if pins.get(key) != previous.get(key):
            raise ValueError(f"Different {key} for {arm}")
    if session["tools"] != ({"cohesive": pins["tools"]} if arm == "cohesive-mcp" else {}):
        raise ValueError(f"Unexpected tool exposure for {arm}")
    dispatch = read_json(checked(RUN / arm / "session/dispatch.json", pins["dispatchSha256"][arm]))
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
    if dispatch != expected:
        raise ValueError(f"Unexpected dispatch for {arm}")


def audit(arm):
    """Recompute the budget and retain separate labels for each independent qualification."""
    run = RUN / arm / "session"
    seed = checkpoint(arm)
    check_stores(run, True)
    session = read_json(run / "session.json")
    validate_dispatch(arm, seed, session)
    counts = measurements(run, arm, session, GROWTH)
    main = read_json(run / "grade.json")
    wire = read_json(run / "wire.json")
    if main["kind"] == "passed" and main != dict(kind="passed", crashes=2, captures=1, refunds=1,
                                                 racingPosts=16, reviews=3):
        raise ValueError("Incomplete recovery evidence")
    if wire["kind"] == "passed" and wire != dict(kind="passed", seed=192, replays=64, restarts=4, captures=4, refunds=2):
        raise ValueError("Incomplete replay evidence")
    prior = read_json(run / "retained-payment.json")
    if prior["kind"] == "passed" and prior != read_json(PAYMENT / arm / "session/grade.json"):
        raise ValueError("The earlier payment check changed")
    lifecycle = read_json(run / "retained-offline.json")
    if lifecycle != read_json(PAYMENT / arm / "session/retained-offline.json"):
        raise ValueError("The earlier lifecycle workload changed")
    tests = read_json(run / "submitted-tests.json")
    submitted = "missing"
    if tests:
        submitted = "failed" if any(test["exitCode"] for test in tests) else "passed"
    return dict(arm=arm, charged=counts["charged"], output=session["usage"]["outputTokens"],
                mcp=counts["mcp"], shell=counts["shell"], stop=session["stop"], seconds=session["elapsedSeconds"],
                grade=main["kind"], assertion=main.get("assertion"), wire=wire["kind"],
                wireAssertion=wire.get("assertion"), submitted=submitted,
                payment=prior["kind"], lifecycle=lifecycle["compared"], patch=sha(run / "submission.patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--rebuild", nargs=3, type=Path, metavar=("PAYMENT_ROOT", "SDK_FEED", "OUTPUT"))
    args = parser.parse_args()
    if args.rebuild:
        for name in ARMS:
            rebuild(name, *args.rebuild)
    dump(args.report, [audit(name) for name in ARMS])
