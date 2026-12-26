"""Check prospective packets or summarize campaign trajectories. Never launch authors."""

import argparse
import json
from pathlib import Path

from ..evidence import sha
from ..evolution import read
from .admission import admit, effort, freeze, validate_registration
from .chain import by_depth, summary
from .inputs import fingerprint
from .panel import check_attempt, check_release, compare, enroll, inspect_panel
from .quality import outcomes


def scorecard(graph_path, inputs, interactions):
    """Report one condition by depth and keep each attempted implementation visible."""
    graph = read(graph_path)
    trials = [read(path) for path in inputs]
    depth = by_depth(graph_path, trials)
    reports = [summary(graph_path, trial) for trial in trials]
    path = [row["task"] for row in depth]
    if (type(interactions["version"]) is not int or interactions["version"] != 1
            or interactions["graphSha256"] != sha(graph_path)
            or set(interactions["tasks"]) != set(path[1:])):
        raise ValueError("Missing or mismatched task classification")
    classification = fingerprint(interactions)
    if any(row["roles"] != classification for report in reports
           for row in report["steps"] if "registration" in row):
        raise ValueError("Changed registered interaction mapping")
    active = set()
    for row in depth[1:]:
        task = row["task"]
        tags = interactions["tasks"][task]
        new = next(t["checks"] for t in graph["tasks"] if t["id"] == task)
        if tags.keys() != new.keys() or not set(tags.values()) <= {"feature", "interaction"}:
            raise ValueError(f"Incomplete feature and interaction inventory at {task}")
        active.update(key for key in tags if tags[key] == "interaction")
        row["quality"] = outcomes(graph, reports, task, active)
    return dict(version=1, graphSha256=sha(graph_path), classification=classification,
                files=[sha(path) for path in inputs], depth=depth, runs=reports)


def registration(path):
    """Reject stale envelopes before using a registration in any scheduled comparison."""
    envelope = read(path)
    value = envelope["registration"]
    # read and validate_registration each require an integer version on their own document.
    if fingerprint(value) != envelope["sha256"]:
        raise ValueError("Registration envelope changed")
    validate_registration(value)
    return value


def main():
    """Print JSON for offline use. Missing, drifted or inconsistent evidence fails the command."""
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="command", required=True)
    study = operations.add_parser("inspect-panel", help="Check the offline qualification inventory")
    study.add_argument("panel", type=Path)
    study.add_argument("--repo", type=Path, default=Path.cwd())
    freeze_cmd = operations.add_parser("freeze", help="Measure a development packet for review")
    freeze_cmd.add_argument("plan", type=Path)
    freeze_cmd.add_argument("packet", type=Path)
    check = operations.add_parser("admit", help="Check a launch receipt against its enrolled digest")
    check.add_argument("registration", type=Path)
    check.add_argument("sha256")
    check.add_argument("packet", type=Path)
    check.add_argument("delivery", type=Path)
    check.add_argument("--schedule", required=True, type=Path)
    check.add_argument("--ticket", required=True, type=Path)
    check.add_argument("--panel", type=Path, default=Path("benchmarks/reset-panel-v1.json"))
    check.add_argument("--repo", type=Path, default=Path.cwd())
    check.add_argument("--receipt", type=Path)
    match = operations.add_parser("enroll", help="Randomize registered arms for one matched task")
    match.add_argument("--repeats", required=True, type=int)
    match.add_argument("--seed", required=True, type=int)
    match.add_argument("--differences", type=Path, help="Document intentionally varied access or familiarity")
    match.add_argument("inputs", type=Path, nargs="+")
    paired = operations.add_parser("compare", help="Audit missing slots and paired strict outcomes")
    paired.add_argument("panel", type=Path)
    paired.add_argument("results", type=Path)
    paired.add_argument("control")
    paired.add_argument("treatment")
    gate = operations.add_parser("next", help="Show the next eligible task or a terminal disposition")
    gate.add_argument("graph", type=Path)
    gate.add_argument("trajectory", type=Path)
    report = operations.add_parser("score", help="Summarize one cohort including all stopped attempts")
    report.add_argument("graph", type=Path)
    report.add_argument("interactions", type=Path)
    report.add_argument("inputs", type=Path, nargs="+")
    args = parser.parse_args()
    if args.command == "inspect-panel":
        result = inspect_panel(args.panel, args.repo)
    elif args.command == "freeze":
        value = freeze(read(args.plan), args.packet)
        result = dict(version=1, registration=value, sha256=fingerprint(value))
    elif args.command == "admit":
        manifest = registration(args.registration)
        delivery = read(args.delivery)
        digest = admit(manifest, args.sha256, args.packet, delivery)
        check_release(manifest, args.panel, args.repo)
        schedule, ticket = read(args.schedule), read(args.ticket)
        check_attempt(schedule, ticket, manifest, delivery)
        result = dict(version=1, admitted=digest, slot=ticket["slot"], attempt=ticket["attempt"],
                      schedule=ticket["schedule"])
        if args.receipt:
            receipt = read(args.receipt)
            check_attempt(schedule, ticket, manifest, receipt)
            result["effort"] = effort(manifest["plan"], receipt)
    elif args.command == "next":
        result = summary(args.graph, read(args.trajectory))
    elif args.command == "enroll":
        manifests = [registration(path) for path in args.inputs]
        differences = read(args.differences)["differences"] if args.differences else None
        result = enroll(manifests, args.repeats, args.seed, differences=differences)
    elif args.command == "compare":
        panel = read(args.panel)
        observations = read(args.results)
        if observations["panel"] != fingerprint(panel):
            raise ValueError("Unmatched schedule")
        result = compare(panel, observations["results"], args.control, args.treatment)
    else:
        result = scorecard(args.graph, args.inputs, read(args.interactions))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
