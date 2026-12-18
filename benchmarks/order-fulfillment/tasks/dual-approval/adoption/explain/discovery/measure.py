"""Reconcile private execution traces and publish only reviewed answers and measurements."""
import argparse
from pathlib import Path
import re

from budget import CALIBRATION, GROWTH, Meter, token_update
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from participant import PROJECT, files
from study import (
    CASES, EXAMPLES, HERE, IMAGE, MODEL, SCENARIOS, assignment, evidence_dir, packet,
    preflight, prepare_replay, tool_digest,
)

REPORTS = {1: ["permission"], 2: [], 3: ["retry"], 4: ["delivery"]}
# Broad indicators for manual review, not proof of tool success. A command may be embedded
# in a shell script, an alias or a search expression. Review full commands and output privately.
COMMAND = re.compile(r"(?<![\w./])(?:cohesive|/usr/local/bin/cohesive|/opt/cohesive/cohesive|(?:/opt/cohesive/)?Cohesive\.Sdk\.Cli\.dll)\s+([\w-]+)")
HELP = re.compile(r"(?im)^\s*(?:cohesive\s+)?explain(?:\s|$)")


def signals(command, output):
    """Return shell search indicators without retaining command text or model reasoning."""
    return dict(cli=COMMAND.findall(command), help=bool(HELP.search(output)),
                guide="Use `cohesive capabilities`" in output,
                notes="Refresh the semantic export after a model edit" in output,
                raw="artifacts/development.json" in command,
                installation="/opt/cohesive" in command,
                snippet="cohesive snippet DeliverFrom" in output)


def examples_visible(output):
    """Count only whole inline examples in shell output, even with line numbers or indentation."""
    return [name for name, (_, comment) in EXAMPLES.items() if comment.strip() in output]


def metrics(folder, *, extended=False, observe_command=None):
    """Reconcile the participant budget from final usage events, then flag commands for review."""
    session = read_json(folder / "session.json")
    meter = Meter(CALIBRATION)
    growth = Meter(GROWTH)
    opening = None
    commands = 0
    indicators = []
    for event in trace_events(folder / "events.jsonl.gz"):
        usage = token_update(event)
        if usage:
            meter.update(*usage)
            if extended:
                growth.update(*usage)
                if opening is None:
                    opening = meter.usage["inputTokens"]
        if event.get("method") != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "commandExecution":
            commands += 1
            output = item.get("aggregatedOutput") or ""
            if observe_command:
                observe_command(item)
            hits = signals(item["command"], output)
            if extended:
                hits["examples"] = examples_visible(output)
            visible = {key: value for key, value in hits.items() if value}
            if visible:
                indicators.append(dict(command=commands, **visible))
    if (meter.summary() != session["budget"] or meter.usage != session["usage"]
            or session["tools"] or session["stop"] not in ("completed", "token-budget", "wall-budget")):
        raise ValueError("Turn differs from dispatch")
    result = dict(stop=session["stop"], charged=meter.charged, output=meter.usage["outputTokens"],
                  uncached=meter.usage["inputTokens"] - meter.usage["cachedInputTokens"],
                  commands=commands, indicators=indicators, trace=sha(folder / "events.jsonl.gz"))
    if extended:
        result["growthWithOpening"] = opening + growth.charged
    return result


def compare_starters(args):
    """Verify that the archived starters differ only by examples and a refreshed, equivalent export."""
    pins = read_json(HERE / "pins.json")
    changes = {str(Path(PROJECT) / name) for name in EXAMPLES} | {"artifacts/development.json"}
    for key, case in pins["cases"].items():
        old = args.baseline / "inputs" / key
        if tool_digest(old) != case["tree"]:
            raise ValueError(f"Unexpected #334 starter {key}")
        before = files(old)
        after = files(args.root / "inputs" / key)
        changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
        if changed != changes:
            raise ValueError(f"Changed author environment for case {key}")
        for name in EXAMPLES:
            relative = Path(PROJECT) / name
            if after[str(relative)] != sha(args.root / "original" / key / relative):
                raise ValueError(f"Changed declaration in {name}")
        # Only compare published CLI answers. Leave the underlying export opaque.
        current = read_json(args.root / f"smoke-{key}.json")
        previous = read_json(args.baseline / f"smoke-{key}.json")
        for page, earlier, (_, comment) in zip(current, previous, EXAMPLES.values(), strict=True):
            if (page["id"] != earlier["id"] or page["facts"] != earlier["facts"]
                    or f'`cohesive explain {page["id"]}`' not in comment):
                raise ValueError(f"Different explain example or facts for case {key}")


def baseline_growth(root):
    """Reconcile the private #334 traces with the public records before adding a sensitivity measure."""
    totals = {}
    for run in read_json(HERE / "results.json")["runs"]:
        name = run["name"]
        observed = metrics(root / "frozen" / name, extended=True)
        totals[name] = observed.pop("growthWithOpening")
        if any(run[key] != value for key, value in observed.items()):
            raise ValueError(f"Different #334 trace or measurements for {name}")
    return totals


def diagnosis(answer, number):
    """Score fault sets strictly. Missing and malformed responses cannot pass a clean case."""
    claims = answer.get("faults") if isinstance(answer, dict) else None
    return (isinstance(claims, list) and all(isinstance(v, str) for v in claims)
            and sorted(claims) == REPORTS[number])


def collect(args):
    """Reconstruct every submission and tie identical application trees to their shared live results."""
    if preflight(args) != read_json(evidence_dir(args) / "pins.json"):
        raise ValueError("Changed inputs")
    clean = tool_digest(args.root / "original/2")
    records = []
    # Record a shared grade only once. A missing output cannot be treated as a passing run.
    checks = {}
    for number, case in CASES.items():
        if case:
            record = read_json(args.root / "controls" / str(number) / (case[3] + ".json"))
            checks[str(number)] = dict(scenario=case[3], assertion=record["assertion"], kind=record["kind"])
    panels = {}
    for block, cases in enumerate(assignment(), 1):
        for number in cases:
            name = f"{block}-{number}"
            folder = args.root / "frozen" / name
            starter = args.root / "inputs" / str(number)
            dispatch = read_json(folder / "dispatch.json")
            if dispatch != dict(source=files(starter), prompt=packet(), model=MODEL, image=IMAGE):
                raise ValueError("Changed dispatch")
            application = prepare_replay(args, name)
            tree = tool_digest(application)
            if tree not in panels:
                grades = args.root / ("controls/2" if tree == clean else "graded/" + tree)
                panels[tree] = {}
                for key in SCENARIOS:
                    case = read_json(grades / (key + ".json"))
                    panels[tree][key] = {k: case[k] for k in ("kind", "assertion", "barrier") if k in case}
                    if case["kind"] in ("setup", "build", "unsupported"):
                        break
            path = args.root / "sessions" / name / "work/answer.json"
            try:
                answer = read_json(path) if path.is_file() and path.stat().st_size <= 16384 else None
            except ValueError:
                answer = None
            before = files(starter / PROJECT)
            after = files(application / PROJECT)
            edits = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
            records.append(dict(name=name, case=number, answer=answer, exact=diagnosis(answer, number),
                                application=tree, edited=edits, **metrics(folder, extended=args.inline)))
    reference = {key: read_json(args.root / "controls/2" / (key + ".json")) for key in SCENARIOS}
    if any(item["kind"] != "passed" for item in reference.values()):
        raise ValueError("Clean reference failed")
    # Publish only independent summary fields. The other control files contain generated IDs.
    recovery = {k: reference[k] for k in ("approval_recovery", "repeat_incident")}
    results = dict(controls=checks, recovery=recovery, panels=panels, runs=records)
    if args.baseline:
        compare_starters(args)
        results["baselineGrowthWithOpening"] = baseline_growth(args.baseline)
    dump(evidence_dir(args) / "results.json", results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inline", action="store_true")
    parser.add_argument("--baseline", type=Path, help="Optional private #334 archive for growth replay")
    for name in ("root", "source", "template", "archive", "feed", "binary"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    if args.baseline and not args.inline:
        parser.error("--baseline requires --inline")
    collect(args)
