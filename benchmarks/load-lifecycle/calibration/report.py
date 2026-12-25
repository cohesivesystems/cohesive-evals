"""Reconcile local token events and export only verified application files and metrics."""
import argparse
import difflib
import json
from pathlib import Path
import re
from statistics import median

from author import ARMS, CALIBRATION, HERE, PROMPT, schedule, source
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.budget import Meter, token_update
from cohesive_evals.harness.sandbox import files
from grade import GRAPH, PATHS, TASK, outcomes, score


def scope(before, after):
    """Count physical edits and contiguous changed regions against the staged starter."""
    left = before.read_text().splitlines()
    right = after.read_text().splitlines()
    edits = [op for op in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
             if op[0] != "equal"]
    return dict(added=sum(b-a for _, _, _, a, b in edits), removed=sum(b-a for _, a, b, _, _ in edits),
                regions=len(edits), lines=len(right))


def reconcile(folder):
    """Recompute usage and verify the first recorded check hash before exporting a draft."""
    usage = read_json(folder / "usage.json")
    meter = Meter(CALIBRATION)
    checks = []
    for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines()):
        update = token_update(event)
        if update is not None:
            meter.update(*update)
        item = event.get("params", {}).get("item", {})
        if item.get("type") == "commandExecution" and "./check" in item.get("command", ""):
            checks.extend(re.findall(r"(?m)^([a-f0-9]{64})  \.draft$", item.get("aggregatedOutput") or ""))
    if usage["usage"] != meter.usage or usage["budget"] != meter.summary():
        raise ValueError(f"Meter mismatch in {folder.name}")
    if (folder / "draft").exists() and (not checks or checks[0] != sha(folder / "draft")):
        raise ValueError(f"Draft could not be verified in {folder.name}")
    return usage


def export(root, dest):
    """Keep raw controller records private and bind each archived checkpoint to its grade."""
    pins = read_json(root / "manifest.json")
    if pins["order"] != schedule() or (root / "prompt").read_text() != PROMPT:
        raise ValueError("Different schedule or prompt")
    pins["promptHash"] = sha(root / "prompt")
    pins["scripts"] = {p.name: sha(p) for p in HERE.glob("*.py")}
    for arm in ARMS:
        if files(root / arm) != pins["starters"][arm]:
            raise ValueError(arm)
    submissions = dest / "submissions"
    submissions.mkdir(parents=True, exist_ok=True)
    results = {}
    for block in schedule():
        for slot in block:
            arm = slot.split("-", 1)[1]
            folder = root / slot
            for name, digest in pins["starters"][arm].items():
                if name != source(arm) and sha(folder / "work" / name) != digest:
                    raise ValueError(f"Changed fixed file in {slot}: {name}")
            stages = read_json(folder / "scores.json")
            results[slot] = dict(arm=arm, **reconcile(folder), stages=stages)
            for key, stage in stages.items():
                if stage["status"] == "missing":
                    continue
                path = folder / key
                if sha(path) != stage["sha"]:
                    raise ValueError("Graded source changed")
                stage["scope"] = scope(root / arm / source(arm), path)
                target = submissions / f"{slot}-{key}{Path(source(arm)).suffix}"
                target.write_bytes(path.read_bytes())
    verify(results, submissions)
    dump(dest / "manifest.json", pins)
    dump(dest / "scores.json", results)


def verify(records, submissions):
    """Recompute checkpoint scores and budget totals directly from the public archive."""
    if set(records) != {slot for block in schedule() for slot in block}:
        raise ValueError("Incomplete calibration")
    baseline = dict(task="baseline", status="observed", outcomes=dict.fromkeys(PATHS["baseline"], "pass"))
    for slot, record in records.items():
        totals = record["usage"]
        if CALIBRATION.step(totals) != record["budget"]["charged"]:
            raise ValueError(slot)
        for key in ("draft", "final"):
            stage = record["stages"][key]
            if stage["status"] == "missing":
                continue
            path = submissions / f"{slot}-{key}{Path(source(record['arm'])).suffix}"
            if sha(path) != stage["sha"]:
                raise ValueError(path)
            if stage["status"] == "observed":
                current = dict(task=TASK, status="observed", outcomes=outcomes(stage["evidence"]))
                if score(GRAPH, {"steps": [baseline, current]})[-1] != stage["score"]:
                    raise ValueError(slot)


def summarize(records):
    """Display per-stack counts and costs without treating repeated histories as authors."""
    for arm in ARMS:
        runs = [r for r in records.values() if r["arm"] == arm]
        finals = [r["stages"]["final"] for r in runs]
        passed = [sum(bool(r["stages"][s].get("score", {}).get("strict")) for r in runs)
                  for s in ("draft", "final")]
        changes = [s["scope"]["added"] + s["scope"]["removed"] for s in finals]
        charged = [r["budget"]["charged"] for r in runs]
        print(arm, passed, "median changes", median(changes), "regions", median(s["scope"]["regions"] for s in finals),
              "charged", charged, median(charged), "sum", sum(charged),
              "gross", sum(r["usage"]["totalTokens"] for r in runs),
              "cached", sum(r["usage"]["cachedInputTokens"] for r in runs),
              "revised", sum(not s.get("identical", False) for s in finals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if args.export:
        export(args.export, HERE)
    records = read_json(HERE / "scores.json")
    verify(records, HERE / "submissions")
    summarize(records)
