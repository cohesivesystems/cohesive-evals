"""Measure live verification attempts and independently execute saved source in fresh containers."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys

from cohesive_evals.evidence import dump, read_json
import read_layers
from scratch_lab import HERE, execute, lab, sandbox


def last_result(text):
    """Read the last nonempty stdout line strictly as JSON, never evaluating participant code."""
    lines = text.strip().splitlines()
    if not lines:
        return None
    try:
        return json.loads(lines[-1])
    except ValueError:
        return None


def verification(item):
    """Identify observed shell commands invoking the requested entry point."""
    return item["type"] == "commandExecution" and bool(
        re.search(r"\bsh\s+(?:/work/|\./)?(?:checks/)?verify\.sh\b", item["command"]))


def attempts(events):
    """Count shell invocations, not edits. Use the first correct output's completion timestamp."""
    start = first = None
    calls = errors = 0
    for event in events:
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "userMessage":
            start = item.get("startedAtMs")
        if not verification(item):
            continue
        calls += 1
        if item.get("exitCode") != 0:
            errors += 1
            continue
        if first is None and start is not None and item.get("completedAtMs") is not None:
            if any(last_result(line) == read_layers.oracle()
                   for line in (item.get("aggregatedOutput") or "").splitlines()):
                first = item["completedAtMs"] - start
    return dict(commandCount=calls, nonzero=errors, firstExactMs=first)


def classify(code, stdout, stderr):
    """Keep build and runtime failures distinct from output format and prediction errors."""
    if code:
        if re.search(r"error (CS|NU|MSB|NETSDK)\d+", stdout + stderr):
            return "build"
        return "nonzero"
    answer = last_result(stdout)
    if answer == read_layers.oracle():
        return "exact"
    if not isinstance(answer, dict) or answer.keys() != read_layers.oracle().keys():
        return "format"
    return "different"


def replay(root, feed, slot):
    """Replay one isolated entry point and keep diagnostic logs outside the public archive."""
    name = slot["name"]
    work = root / "reading" / name / "work"
    saved = root / "saved" / name
    folder = root / "replay" / name
    folder.mkdir(parents=True)
    if lab.files(work.parent) != slot["files"]:
        raise ValueError(name)
    capture = lab.files(saved)
    events = root / "reviews" / name / "events.jsonl"
    live = attempts(map(json.loads, events.read_text().splitlines()))
    outcome = "missing"
    if "verify.sh" in capture:
        with sandbox(work, feed, slot["arm"]) as container:
            try:
                result = execute(container, saved)
            except subprocess.TimeoutExpired:
                outcome = "timeout"
            else:
                (folder / "stdout").write_text(result.stdout)
                (folder / "stderr").write_text(result.stderr)
                outcome = classify(result.returncode, result.stdout, result.stderr)
    dump(folder / "result.json", dict(name=name, files=capture, outcome=outcome, **live))
    print(name, outcome, flush=True)


if __name__ == "__main__":
    root, feed = map(Path, sys.argv[1:3])
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(replay, root, feed, s) for s in read_json(HERE / "manifest.json")["records"]]
        for job in jobs:
            job.result()
