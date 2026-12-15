"""Summarize completed trajectory slots without treating blocked work as a model attempt."""
import argparse
from collections import Counter, defaultdict
import json
import re
from pathlib import Path
from statistics import mean, median

from cohesive_evals.harness.budget import CALIBRATION, Meter, token_updates
from transfer import COMMANDS, MATCHED, PLAN, RESTART, command_packet, files, read_json, schedule, sha


def summarize(root, plan):
    """Validate provenance and report slot completion and per-attempt metrics separately."""
    groups = defaultdict(list)
    completed = {}
    for row in schedule(plan):
        key = row["model"], row["arm"], row["task"]
        folder = root / "transfer" / row["id"]
        if not (folder / "result.json").exists():
            groups[key].append(dict(grade="pending"))
            continue
        record = read_json(folder / "result.json")
        if any(record[k] != v for k, v in row.items()):
            raise ValueError(f"Wrong slot in {folder}")
        if record["grade"] != "blocked":
            evidence = folder / "evidence"
            dispatch = read_json(evidence / "dispatch.json")
            if ([dispatch["controller"], dispatch["model"]] != plan["models"][row["model"]]
                    or dispatch["arm"] != row["arm"] or dispatch["tokens"] != plan["limit"]
                    or dispatch["tokenPolicy"] != plan["accounting"]
                    or record["patch"] != sha(evidence / "submission.patch")
                    or record["grade"] != read_json(evidence / "grade.json")["kind"]
                    or record["tests"] != read_json(evidence / "tests.json")["kind"]):
                raise ValueError(f"Evidence mismatch in {folder}")
        groups[key].append(record)
        completed[row["id"]] = record
    summary = []
    for (model, arm, task), rows in sorted(groups.items()):
        attempts = [r for r in rows if r["grade"] not in {"blocked", "pending", "setup"}]
        entry = dict(model=model, arm=arm, task=task, grades=dict(Counter(r["grade"] for r in rows)),
                     attempts=len(attempts), tests=dict(Counter(r["tests"] for r in attempts)))
        if attempts:
            entry["median"] = {key: median(r[key] for r in attempts) for key in ("tokens", "gross", "seconds")}
            for key in ("production", "tests"):
                entry["median"][key + "LocChange"] = median(r["after"][key] - r["before"][key] for r in attempts)
        summary.append(entry)
    return dict(planned=sum(map(len, groups.values())), resolved=len(completed),
                grades=dict(Counter(r["grade"] for r in completed.values())), groups=summary)


def command_signals(folder):
    """Count explicit package searches and startup errors without exporting private tool content."""
    lookups = 0
    attachment_error = False
    with (folder / "session/events.jsonl").open() as stream:
        for line in stream:
            item = json.loads(line)["params"].get("item", {})
            if item.get("type") != "commandExecution":
                continue
            command = item["command"].partition("<<")[0]
            if re.search("Assurance|Simulation", command, re.I) and ("unzip" in command or "packages/" in command):
                lookups += 1
            output = item.get("aggregatedOutput") or ""
            if "Unhandled exception" in output and "Local state transitions require mappings" in output:
                attachment_error = True
    return dict(verificationLookups=lookups, attachmentError=attachment_error)


def command_results(root, plan):
    """Verify every treatment against its actual dispatch and retain costs even for failed tests."""
    summary = summarize(root, plan)
    if summary["resolved"] != summary["planned"]:
        return summary
    slots = []
    for row in schedule(plan):
        task, arm = row["task"], row["arm"]
        folder = root / "transfer" / row["id"]
        evidence = folder / "evidence"
        result = read_json(folder / "result.json")
        dispatch = read_json(evidence / "dispatch.json")
        saved = read_json(evidence / "session.json")
        kind = "fixture" if arm in {"both", "fixture"} else "plain"
        pin = plan["independent"][task]
        packet = CALIBRATION.prompt(command_packet(task, arm, plan))
        if (result["source"] != pin["sources"][kind] or dispatch["databaseSha256"] != pin["database"]
                or dispatch["source"] != files(root / "inputs" / task / kind)
                or dispatch["authorImage"] != plan["images"]["dotnet"]
                or not dispatch["packet"].startswith(packet + "\nYour writable application")):
            raise ValueError(f"Treatment mismatch in {folder}")
        meter = Meter(CALIBRATION, require_last=True)
        for update in token_updates(evidence / "events.jsonl.gz"):
            meter.update(*update)
        if (meter.summary() != saved["budget"] or meter.usage != saved["usage"]
                or meter.charged != result["tokens"] or meter.usage["totalTokens"] != result["gross"]
                or saved["stop"] != result["stop"]):
            raise ValueError(f"Usage mismatch in {folder}")
        output = meter.usage["outputTokens"]
        slots.append(dict(result, **command_signals(folder), output=output, uncached=meter.charged - output, requests=meter.updates,
                          productionDelta=result["after"]["production"] - result["before"]["production"],
                          testDelta=result["after"]["tests"] - result["before"]["tests"]))
    cells = {}
    for task in plan["tasks"]:
        cells[task] = {}
        for arm in plan["arms"]:
            rows = [r for r in slots if r["task"] == task and r["arm"] == arm]
            keys = ("tokens", "uncached", "output", "gross", "requests", "productionDelta", "testDelta", "seconds")
            cells[task][arm] = dict(grades=dict(Counter(r["grade"] for r in rows)),
                                    tests=dict(Counter(r["tests"] for r in rows)),
                                    stops=dict(Counter(r["stop"] for r in rows)),
                                    means={k: mean(r[k] for r in rows) for k in keys})
    return dict(planned=summary["planned"], resolved=summary["resolved"], cells=cells, slots=slots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    cohort = parser.add_mutually_exclusive_group()
    cohort.add_argument("--commands", action="store_true", help="Use independent transfer-04 inputs")
    cohort.add_argument("--matched", action="store_true", help="Report the three-stack comparison")
    cohort.add_argument("--restart", action="store_true", help="Report the Codex-only second cohort")
    args = parser.parse_args()
    plan = COMMANDS if args.commands else MATCHED if args.matched else RESTART if args.restart else PLAN
    report = command_results if args.commands else summarize
    print(json.dumps(report(args.root, read_json(plan)), indent=2))
