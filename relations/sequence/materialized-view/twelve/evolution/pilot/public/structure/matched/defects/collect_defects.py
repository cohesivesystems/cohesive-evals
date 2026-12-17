"""Verify local two-turn evidence and export only structured results and graded code."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from cohesive_evals.evidence import dump, read_json, sha
from collect import counters
from design import diagnosis, observations
from report import result
from turn import files


def phase(folder, prior=None, guide_header=None):
    """Reconcile cumulative thread usage with each turn's incremental token events."""
    session = read_json(folder/"session.json")
    counts = counters(folder, session)
    totals = dict.fromkeys(session["usage"], 0)
    answers = []
    failed_commands = 0
    builds = 0
    previews = 0
    guide_visible = False
    with (folder/"events.jsonl").open() as events:
        for event in map(json.loads, events):
            if event["method"] == "thread/tokenUsage/updated":
                for key, value in event["params"]["tokenUsage"]["last"].items():
                    totals[key] += value
            if event["method"] == "item/completed":
                item = event["params"]["item"]
                if item["type"] == "commandExecution":
                    if guide_header and guide_header in (item.get("aggregatedOutput") or ""):
                        guide_visible = True
                    failed_commands += item.get("exitCode") != 0
                    builds += "dotnet build" in item["command"] and item.get("exitCode") == 0
                    if "dotnet run" in item["command"] and item.get("exitCode") == 0:
                        # Only count a successful command printing the full clean observation.
                        try:
                            previews += json.loads(item["aggregatedOutput"]) == observations("clean")
                        except (ValueError, TypeError):
                            pass
                if item["type"] == "agentMessage" and item.get("phase") == "final_answer":
                    answers.append(item["text"])
    for key, value in totals.items():
        if value + (prior["usage"][key] if prior else 0) != session["usage"][key]:
            raise ValueError(f"Usage mismatch in {folder} for {key}")
    if prior:
        counts["charged"] -= prior["budget"]["charged"]
        counts["cached"] -= prior["usage"]["cachedInputTokens"]
        counts["output"] -= prior["usage"]["outputTokens"]
        counts["uncached"] = counts["charged"] - counts["output"]
        # The first update of the second turn includes the whole diagnosis.
        counts.pop("openingUncached")
    seconds = session["elapsedSeconds"] - (prior["elapsedSeconds"] if prior else 0)
    if guide_header:
        counts["guideHeaderVisible"] = guide_visible
    return session, dict(**counts, seconds=round(seconds, 3), failedCommands=failed_commands,
                         successfulBuildCommands=builds, cleanPreviewOutputs=previews), answers


def collect(args, control, scorer):
    """Verify a sealed diagnosis, final submission, unchanged support files and hidden grade."""
    name = control["name"]
    packet = args.packets/name
    live = args.run/"live"/name
    initial = packet/"work/Search.cs"
    final = live/"submission.cs"
    seal = read_json(live/"seal.json")
    if (files(packet) != control["files"] or seal["initial"] != control["supplied"]
            or seal["diagnosis"] != sha(live/"diagnosis/events.jsonl")):
        raise ValueError(f"Broken diagnosis seal for {name}")
    for path in (packet/"work").iterdir():
        if path != initial and sha(path) != sha(live/"work"/path.name):
            raise ValueError(f"Changed support file {path}")
    guide = packet/"work/SDK.md"
    header = guide.read_text().splitlines()[0] if args.incidents and guide.exists() else None
    first, review, answers = phase(live/"diagnosis", guide_header=header)
    if review["fileChanges"] or first["stop"] != "completed":
        raise ValueError(f"Incomplete or edited review {name}")
    text = answers[0] if len(answers) == 1 else ""
    if args.incidents:
        from symptoms import diagnose
        score = diagnose(text, control["line"])
    else:
        score = diagnosis(text, control["kind"], control["line"])
    answer = json.loads(text) if score["status"] == "scored" else None
    last, repair, _ = phase(live/"repair", first, header)
    receipt = read_json(live/"receipt.json")
    grade = read_json(args.run/"grades"/name/"grade.json")
    baseline = read_json(args.qualified/"grades"/name/"grade.json")
    if (receipt != dict(name=name, source=sha(final), stop=last["stop"])
            or grade["name"] != name or grade["source"] != sha(final)
            or grade["calibration"] or "diagnosticProbe" in grade
            or grade["scorer"] != scorer or grade["images"] != baseline["images"]
            or baseline["source"] != seal["initial"] or result(baseline, 12, name) != control["grade"]):
        raise ValueError(f"Unverified grade for {name}")
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", initial, final],
                          text=True, capture_output=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    added, removed = map(int, diff.stdout.split()[:2]) if diff.stdout else (0, 0)
    shutil.copyfile(final, args.output/f"{name}.cs")
    return dict(**receipt, seal=seal, answer=answer, diagnosis=score, review=review, repair=repair,
                added=added, removed=removed, grade=result(grade, 12, name), scorer=scorer)


def export(args):
    """Preserve the frozen schedule and reject partial cohorts."""
    manifest = read_json(args.packets/"manifest.json")
    cases = read_json(args.matrix/"report.json")["conditions"]["cases"]
    args.output.mkdir()
    rows = []
    for slot, control in zip(manifest["schedule"], manifest["controls"]):
        if any(control[k] != v for k, v in slot.items()):
            raise ValueError(slot)
        scorer = cases[slot["arm"].lower()+"12"]["scorer"]
        rows.append(collect(args, control, scorer))
    if len(rows) != 20:
        raise ValueError("Incomplete cohort")
    dump(args.output/"results.json", dict(manifest=sha(args.packets/"manifest.json"), runs=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("packets", "qualified", "matrix", "run", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--incidents", action="store_true")
    export(parser.parse_args())
