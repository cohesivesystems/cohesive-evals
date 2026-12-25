"""Audit starter exposure and changes in frozen pack extension submissions."""

import csv
import json
import shutil
import subprocess
import tempfile
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import panel
import transcripts

from cohesive_evals.evidence import read_json, sha

HERE = panel.HERE.parents[1] / "campaigns"
CURRENT = HERE / "pack-extension-05"

# Reviewed one-based item/completed events. Shell writes are not recorded as fileChange.
FIRST_EDIT = {
    "cohesive": [28, 30, 28, 21, 25],
    "alchemy": [13, 16, 19, 15, 13],
    "conventional": [19, 15, 14, 17, 14],
    "alchemy-native": [18, 22, 38, 28, 26],
}


def verify_edit(event):
    """Check that the manually reviewed cutoff is a production patch or source-writing command."""
    item = event["params"].get("item", {})
    if event["method"] != "item/completed":
        raise ValueError("Missing completed edit")
    if item["type"] == "fileChange" and any("/src/" in c["path"] for c in item["changes"]):
        return
    command = item.get("command", "")
    if "src/Fulfillment.Application/" in command and ("cat >" in command or "python3 -" in command):
        return
    raise ValueError("Unexpected edit anchor")


def sources(work):
    """Read production files only. Reconcile their nonblank lines with the panel's LOC convention."""
    result = {}
    for path in sorted((work / "src").rglob("*")):
        name = path.relative_to(work)
        if {"bin", "obj", "node_modules", "dist", "packages"}.intersection(name.parts):
            continue
        if path.suffix in {".cs", ".ts", ".js", ".mjs", ".cjs", ".sql"} and path.is_file():
            result[str(name)] = path.read_text()
    if sum(loc(text) for text in result.values()) != panel.t.sizes(work)["production"]:
        raise ValueError("Unaccounted production LOC")
    return result


def loc(text):
    """Count nonblank lines, including comments."""
    return sum(bool(line.strip()) for line in text.splitlines())


def reads(starter, outputs):
    """Match literal source blocks of at least 100 bytes. Assign longer overlaps first, once per output line."""
    files = {name: text.splitlines(keepends=True) for name, text in starter.items()}
    seen = set()
    totals = Counter()
    repeats = Counter()
    whole = Counter()
    for output in outputs:
        lines = output.splitlines(keepends=True)
        candidates = []
        for name, source in files.items():
            if starter[name]:
                whole[name] += output.count(starter[name])
            matcher = SequenceMatcher(None, source, lines, autojunk=False)
            for start, position, length in matcher.get_matching_blocks():
                size = sum(len(line.encode()) for line in source[start : start + length])
                if size >= 100:
                    candidates.append((size, name, start, position, length))
        used = set()
        for _, name, start, position, length in sorted(candidates, reverse=True):
            for offset in range(length):
                if position + offset in used:
                    continue
                used.add(position + offset)
                identity = name, start + offset
                size = len(lines[position + offset].encode())
                totals[name] += size
                if identity in seen:
                    repeats[name] += size
                seen.add(identity)
    return totals, repeats, whole


def implementation(arm, repeat, files):
    """Group net LOC by reviewed responsibility in the ten specifically compared patches."""
    if arm == "cohesive":
        # Count declarations and query/transition definitions with the command.
        host = sum(
            f["netLOC"] for f in files if Path(f["file"]).name in {"Program.cs", "FulfillmentBackend.cs"}
        )
        command = sum(f["netLOC"] for f in files) - host
    elif arm == "alchemy":
        # Nonblank ranges in src/extend-pack.ts. Repeat 1 inlines its decision in the route.
        command = [5 + (55 - 24 + 1), 33, 36, 33, 38][repeat - 1]
        host = sum(f["netLOC"] for f in files) - command
    else:
        return {"commandLOC": None, "hostLOC": None}
    return {"commandLOC": command, "hostLOC": host}


def replay_sources(work, patch):
    """Reconstruct production files from the hash-checked submission outside the shared checkout."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder)
        shutil.copytree(work / "src", target / "src")
        subprocess.run(["git", "apply", "--include=src/*", str(patch.resolve())], cwd=target, check=True)
        return sources(target)


def audit(root, row, *, slot_id=None, cutoff=None):
    """Verify one frozen submission and return usage, file exposure and net changes without private text."""
    arm, repeat = row["arm"], int(row["repeat"])
    slot = root / (slot_id or f"codex-pack-extension-{repeat}-{arm}")
    evidence = slot / "evidence"
    work = root / arm / "starter"
    if panel.t.files(work) != read_json(evidence / "dispatch.json")["source"]:
        raise ValueError("Starter drift")
    grade = read_json(evidence / "grade.json")
    if (
        sha(evidence / "submission.patch") != row["patch"]
        or panel.phase(grade) != row["grade"]
        or len(grade.get("checks", [])) != int(row["checks"])
    ):
        raise ValueError("Submission or grade drift")
    if slot_id is None and (row["grade"] != "passed" or row["checks"] != "38"):
        raise ValueError("Expected the frozen passing patch")
    # Public evidence omits source output. Read the original private session only.
    with (slot / "session/events.jsonl").open() as stream:
        events = [json.loads(line) for line in stream]
    if cutoff is None:
        cutoff = FIRST_EDIT[arm][repeat - 1]
    verify_edit(events[cutoff - 1])
    intervals = transcripts.intervals(events, {})
    uncached = sum(i["uncached"] for i in intervals)
    if uncached != int(row["uncached"]) or intervals[-1]["counted"] != int(row["charged"]):
        raise ValueError("Usage mismatch")
    before = sum(i["uncached"] for i in intervals if i["line"] < cutoff)
    # Usage and tool completion events interleave. Retain the adjacent boundary for sensitivity analysis.
    following = next(i["uncached"] for i in intervals if i["line"] > cutoff)
    outputs = [
        event["params"]["item"].get("aggregatedOutput") or ""
        for event in events[: cutoff - 1]
        if event["method"] == "item/completed" and event["params"]["item"]["type"] == "commandExecution"
    ]
    original = sources(work)
    final = replay_sources(work, evidence / "submission.patch")
    if final != sources(slot / "session/work"):
        raise ValueError("Production source differs from the graded patch")
    totals, repeats, whole = reads(original, outputs)
    files = []
    for key in sorted(original.keys() | final.keys()):
        old = original.get(key, "")
        new = final.get(key, "")
        files.append(
            {
                "arm": arm,
                "repeat": repeat,
                "file": key,
                "starterBytes": len(old.encode()),
                "matchedBytes": totals[key],
                "repeatBytes": repeats[key],
                "wholeCopies": whole[key],
                "changed": old != new,
                "netLOC": loc(new) - loc(old),
            }
        )
    if sum(f["netLOC"] for f in files) != int(row["production"]):
        raise ValueError("Patch LOC mismatch")
    return {
        "arm": arm,
        "repeat": repeat,
        "editEvent": cutoff,
        "preEditInput": before,
        "nextInput": following,
        "remainingInput": uncached - before,
        "outputTokens": int(row["output"]),
        "charged": int(row["charged"]),
        "shellBytes": sum(len(out.encode()) for out in outputs),
        "sourceBytes": sum(totals.values()),
        "repeatBytes": sum(repeats.values()),
        "changedFiles": sum(f["changed"] for f in files),
        "production": int(row["production"]),
        **(implementation(arm, repeat, files) if slot_id is None else {}),
    }, files


def report():
    """Combine current Cohesive and original comparator slots only, requiring five distinct trials per arm."""
    attempts = []
    files = []
    for current, folder, root in (
        (True, CURRENT, panel.PRIVATE / "atomic-current"),
        (False, HERE / "pack-extension-01", panel.ROOT),
    ):
        with (folder / "trials.csv").open() as stream:
            for row in csv.DictReader(stream):
                if (row["arm"] == "cohesive") == current:
                    summary, details = audit(root, row)
                    attempts.append(summary)
                    files.extend(details)
    expected = {(arm, i) for arm in panel.ARMS for i in range(1, 6)}
    if len(attempts) != len(expected) or {(a["arm"], a["repeat"]) for a in attempts} != expected:
        raise ValueError("Incomplete comparison")
    transcripts.write_csv(CURRENT / "starter-usage.csv", attempts)
    transcripts.write_csv(CURRENT / "starter-files.csv", files)


if __name__ == "__main__":
    report()
