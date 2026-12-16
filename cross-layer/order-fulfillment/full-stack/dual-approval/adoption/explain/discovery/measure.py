"""Reconcile private execution traces and publish only reviewed answers and measurements."""
import argparse
from pathlib import Path
import re

from budget import CALIBRATION, Meter, token_update
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from participant import PROJECT, files
from study import CASES, HERE, IMAGE, MODEL, SCENARIOS, assignment, packet, preflight, prepare_replay, tool_digest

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


def metrics(folder):
    """Reconcile the participant budget from final usage events, then flag commands for review."""
    session = read_json(folder / "session.json")
    meter = Meter(CALIBRATION)
    commands = 0
    indicators = []
    for event in trace_events(folder / "events.jsonl.gz"):
        usage = token_update(event)
        if usage:
            meter.update(*usage)
        if event.get("method") != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "commandExecution":
            commands += 1
            hits = signals(item["command"], item.get("aggregatedOutput") or "")
            visible = {key: value for key, value in hits.items() if value}
            if visible:
                indicators.append(dict(command=commands, **visible))
    if (meter.summary() != session["budget"] or meter.usage != session["usage"]
            or session["tools"] or session["stop"] not in ("completed", "token-budget", "wall-budget")):
        raise ValueError("Turn differs from dispatch")
    return dict(stop=session["stop"], charged=meter.charged, output=meter.usage["outputTokens"],
                uncached=meter.usage["inputTokens"] - meter.usage["cachedInputTokens"],
                commands=commands, indicators=indicators, trace=sha(folder / "events.jsonl.gz"))


def diagnosis(answer, number):
    """Score fault sets strictly. Missing and malformed responses cannot pass a clean case."""
    claims = answer.get("faults") if isinstance(answer, dict) else None
    return (isinstance(claims, list) and all(isinstance(v, str) for v in claims)
            and sorted(claims) == REPORTS[number])


def collect(args):
    """Reconstruct every submission and tie identical application trees to their shared live results."""
    if preflight(args) != read_json(HERE / "pins.json"):
        raise ValueError("Changed inputs")
    clean = tool_digest(args.source)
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
                                application=tree, edited=edits, **metrics(folder)))
    reference = {key: read_json(args.root / "controls/2" / (key + ".json")) for key in SCENARIOS}
    if any(item["kind"] != "passed" for item in reference.values()):
        raise ValueError("Clean reference failed")
    # Publish only independent summary fields. The other control files contain generated IDs.
    recovery = {k: reference[k] for k in ("approval_recovery", "repeat_incident")}
    dump(HERE / "results.json", dict(controls=checks, recovery=recovery, panels=panels, runs=records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "source", "template", "archive", "feed", "binary"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    collect(parser.parse_args())
