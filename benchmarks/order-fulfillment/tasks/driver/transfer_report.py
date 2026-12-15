"""Summarize completed trajectory slots without treating blocked work as a model attempt."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from transfer import COMMANDS, MATCHED, PLAN, RESTART, read_json, schedule, sha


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    cohort = parser.add_mutually_exclusive_group()
    cohort.add_argument("--commands", action="store_true", help="Use independent transfer-04 inputs")
    cohort.add_argument("--matched", action="store_true", help="Report the three-stack comparison")
    cohort.add_argument("--restart", action="store_true", help="Report the Codex-only second cohort")
    args = parser.parse_args()
    plan = COMMANDS if args.commands else MATCHED if args.matched else RESTART if args.restart else PLAN
    print(json.dumps(summarize(args.root, read_json(plan)), indent=2))
