"""Audit first observed publication suite successes and opening reads from frozen #421 traces."""
import csv
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "publication-defaults-421"))
import defaults
from report import measure, revised, trace_events
from cohesive_evals.harness.budget import Meter, token_update

# Reviewed completed test processes, by zero-based event index. Temporary role/metadata
# utilities, builds and log tails are excluded even if they exit successfully.
RUNS = ((49, 53), (45,), (38,), (45,), (), (38,), (47, 51, 57), (), (46,), (37, 42, 51))
OPENING = (2, 4, 6, 8)


def milestone(events, runs, policy):
    """Report adjacent usage observations and command completion relative to the opening item."""
    start = events[0]["params"]["item"]
    if start["type"] != "userMessage":
        raise ValueError("Missing author clock origin")
    meter = Meter(policy, require_last=True)
    updates = []
    for index, event in enumerate(events):
        update = token_update(event)
        if update:
            meter.update(*update)
            updates.append((index, meter.charged))
    result = dict(attempts=len(runs), status="no-success" if runs else "no-run")
    for index in runs:
        action = events[index]["params"]["item"]
        if (action["type"] != "commandExecution" or action["exitCode"] is None
                or not re.search(r"dotnet (run --project tests/|tests/.+Tests.dll)", action["command"])):
            raise ValueError("Reviewed test command changed")
        if action["exitCode"] != 0:
            continue
        before = [charge for pos, charge in updates if pos < index]
        after = [charge for pos, charge in updates if pos > index]
        elapsed = (action["completedAtMs"] - start["startedAtMs"]) / 1000
        if not before or not after or elapsed < 0:
            raise ValueError("Incomplete usage or elapsed evidence")
        match = re.search(r"(?i)scan entries: (\d+)", action["aggregatedOutput"])
        scans = int(match[1]) if match else None
        if result["status"] != "passed":
            result.update(status="passed", event=index, seconds=elapsed, preceding=before[-1],
                          following=after[0], scans=scans)
        if scans is not None and scans <= 48000 and "withinSeconds" not in result:
            result.update(withinSeconds=elapsed, withinPreceding=before[-1], withinFollowing=after[0])
    return result


def opening(events, tree, work):
    """Isolate four common navigation commands and measure exact full-file output overlaps."""
    actions = [events[i]["params"]["item"] for i in OPENING]
    if any(revised(a) != "inspect" for a in actions):
        raise ValueError("Different opening sequence")
    outputs = [a["aggregatedOutput"].encode() for a in actions]
    names = {id(action): label for action, label in zip(actions, ("list", "inventory", "paths", "read"), strict=True)}

    def classify(action):
        """Reuse the historical attribution rule with more specific opening activity names."""
        return names.get(id(action), revised(action))

    activity = measure(events, classify, policy=defaults.BUDGET)
    detail = {}
    for label in names.values():
        part = activity[label]
        detail[label] = part["uncached"] + part["output"]
    original = measure(events, revised, policy=defaults.BUDGET)["inspect"]
    area = tree / "src/Fulfillment.Application"
    contract = (tree / "CONTRACT.md").read_bytes()
    if not any(contract in output for output in outputs):
        raise ValueError("Full contract missing")
    source = [file for file in sorted(area.glob("*.cs")) if any(file.read_bytes() in out for out in outputs)]
    command, = re.findall(r"cat ([A-Za-z. ]+)\)", (HERE / "navigation.md").read_text())
    focused = [area / name for name in command.split()]
    changed = {p.name for p in area.glob("*.cs") if (work / p.relative_to(tree)).read_bytes() != p.read_bytes()}
    # Include complete map bytes, even though its prompt and file reads could be cached differently.
    prototype = (HERE / "navigation.md").stat().st_size + sum(f.stat().st_size for f in focused)
    return dict(inspect=original["uncached"] + original["output"], opening=sum(detail.values()), **detail,
                missingRg=b"rg: not found" in outputs[0], literalBrace=b"{" in outputs[2] and b"No such file" in outputs[2],
                elapsed=(actions[-1]["completedAtMs"] - events[0]["params"]["item"]["startedAtMs"]) / 1000,
                outputBytes=sum(map(len, outputs)), contractBytes=len(contract), prototypeBytes=prototype,
                files=" ".join(f.name for f in source), changedExisting=" ".join(sorted(changed)),
                omittedByMap=" ".join(sorted(changed - {f.name for f in focused})),
                omittedByOpening=" ".join(sorted(changed - {f.name for f in source})))


def report(root, output):
    """Require matching archives and grades before writing aggregate-only CSVs."""
    if defaults.read_json(root / "pins.json") != defaults.read_json(defaults.HERE / "pins.json"):
        raise ValueError("Wrong archive")
    order = list(defaults.schedule())
    grades = list(defaults.rows(root, order))
    passes = []
    reads = []
    for slot, (item, grade, runs) in enumerate(zip(order, grades, RUNS, strict=True)):
        folder = root / item["condition"]
        events = list(trace_events(folder / "frozen" / item["id"] / "events.jsonl.gz"))
        shared = dict(slot=slot, condition=item["condition"])
        replay = defaults.read_json(root / f"tests-{slot}.json")["outcome"]
        passes.append(dict(shared, **milestone(events, runs, defaults.BUDGET), finalCharge=grade["charged"],
                           finalSeconds=grade["seconds"], replay=replay, independent=grade["kind"]))
        reads.append(dict(shared, **opening(events, folder / "trees" / defaults.CS / "work",
                                          folder / "runs" / item["id"] / "work")))
    for name, rows in (("milestones", passes), ("reads", reads)):
        with (output / f"{name}.csv").open("w") as stream:
            fields = list(dict.fromkeys(k for row in rows for k in row))
            writer = csv.DictWriter(stream, fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    report(Path(sys.argv[1]), HERE)
