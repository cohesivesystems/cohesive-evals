"""Randomize two private documentation variants within matched cancellation repair blocks."""

import argparse
import asyncio
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import partial
from pathlib import Path
from statistics import median

import repair_panel as repair
from repair_panel import ROOT, TASKS, ROLLBACK, panel, replay, read_json, dump, sha, codex

EVIDENCE = ROOT / "evidence/atomic-summaries-01"
CHANGES = read_json(EVIDENCE / "summaries.json")
EXTRA = ("Process.Atomic", "PrepareAtomic", "ExactlyOne", "IsCardinalityMismatch")
VARIANTS = {name: repair.Configuration(revision, tuple(TASKS), ROLLBACK.aliases, EXTRA)
            for name, revision in (("current", "01989fa3"), ("enhanced", "ebc9922b"))}


def prepare(work, case, variant):
    """Require the previous fault verbatim before applying the shared and randomized XML changes."""
    previous = read_json(ROOT / "evidence/repair-panel-01/results.json")["cases"][case]
    if replay.digest(work) != previous["input"]["source"] or previous["task"] != TASKS[case]:
        raise ValueError("Fault or task drift")
    repair.document_http(work)
    if variant == "enhanced":
        for package, changes in CHANGES.items():
            repair.document_package(work, package, changes)


def stage_one(root, paired, inputs, variant, case):
    """Run the independent fault control and both real discovery transports for one cell."""
    folder = root / variant / case
    config = VARIANTS[variant]
    print("preparing", variant, case, flush=True)
    repair.stage(case, folder, paired, inputs, config, partial(prepare, case=case, variant=variant))
    asyncio.run(repair.parity(inputs, folder, config))
    print("qualified", variant, case, flush=True)


def stage(root, paired, inputs):
    """Bound concurrent control builds on the shared Docker host."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(stage_one, root, paired, inputs, variant, case)
                for case in TASKS for variant in VARIANTS]
        for job in jobs:
            job.result()


def schedule():
    """Randomize defect/repeat blocks and all six launch positions within each block."""
    arms = [f"{version}-{arm}" for version in VARIANTS for arm in panel.HINTS]
    plan = list(repair.blocks([codex.MODEL], list(TASKS), arms, 5, 293))
    for row in plan:
        row["variant"], row["arm"] = row["arm"].split("-")
    return plan


def compare_lookups(current, enhanced):
    """Allow exactly the eleven reviewed summary replacements and no signature or routing drift."""
    current = deepcopy(current)
    replacements = {entry["old"]: entry["new"] for entries in CHANGES.values() for entry in entries}
    found = set()
    for result in current["lookups"].values():
        for item in result["items"] + result["related"]:
            old = item.get("summary")
            if old in replacements:
                found.add(old)
                item["summary"] = replacements[old]
    if found != replacements.keys():
        raise ValueError("A revised member is absent from the lookup preflight")
    for key in ("trace", "lookups", "discoveryHash"):
        if current[key] != enhanced[key]:
            raise ValueError(f"Unmatched {key}")


def verify(root, inputs):
    """Check all six controls, frozen documents, package changes and common discovery implementation."""
    prior = read_json(ROOT / "evidence/http-summary-01/results.json")["cases"]["refusal"]
    if repair.discovery_hash(inputs) != prior["parity"]["discoveryHash"]:
        raise ValueError("Use the same discovery assembly as the HTTP panel")
    for version, config in VARIANTS.items():
        repair.require_parity(root / version, inputs, config)
    for case in TASKS:
        folders = [root / version / case for version in VARIANTS]
        current, enhanced = [read_json(folder / "input.json") for folder in folders]
        if case == "refusal" and current != prior["input"]:
            raise ValueError("HTTP baseline drift")
        a, b = current["packageInputs"], enhanced["packageInputs"]
        expected = {"packages.lock.json"} | {f"packages/{name}.0.1.0-eval.689adb2b.nupkg" for name in CHANGES}
        if a.keys() != b.keys() or {k for k in a if a[k] != b[k]} != expected:
            raise ValueError("Unexpected difference in package or document inputs")
        compare_lookups(*(read_json(folder / "parity.json") for folder in folders))


async def run(root, inputs, binary):
    """Run one matched six-session block at a time with isolated workspaces and identical budgets."""
    verify(root, inputs)
    repair.require_baseline(codex.MODEL, panel.SDK, sha(binary), panel.HINTS)
    plan = schedule()
    if (root / "schedule.json").exists() and read_json(root / "schedule.json") != plan:
        raise ValueError("The schedule changed")
    dump(root / "schedule.json", plan)
    for variant in VARIANTS:
        dump(root / variant / "schedule.json", [row for row in plan if row["variant"] == variant])
    width = len(VARIANTS) * len(panel.HINTS)
    for offset in range(0, len(plan), width):
        group = plan[offset:offset + width]
        pending = []
        for row in group:
            case, version = row["task"], row["variant"]
            folder = root / version / case
            slot = row["arm"] + str(row["repeat"])
            if not (folder / slot / "meter.json").exists():
                pending.append(panel.run_slot(folder, inputs, binary, slot, task=TASKS[case],
                                              sdk=VARIANTS[version].sdk))
        if pending:
            print("block", offset // width + 1, case, group[0]["repeat"], flush=True)
            results = await asyncio.gather(*pending, return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result


def qualify(root, paired, follow):
    """Keep independent grade caches for the two package versions and bound concurrency to two."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(repair.qualify, root / name, paired, config, follow=follow, workers_limit=1)
                for name, config in VARIANTS.items()]
        for job in jobs:
            job.result()


def exposure(path, snapshot, version):
    """Count complete member-summary text returned through fresh lookups or directly printed package XML."""
    field = "old" if version == "current" else "new"
    members = {entry[field]: entry["member"] for changes in CHANGES.values() for entry in changes}
    observed = {}
    before = True
    for line in path.read_text().splitlines():
        event = json.loads(line)
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "mcpToolCall" and item["tool"] == "lookup":
            data = (item.get("result") or {}).get("structuredContent") or {}
            if data.get("snapshotId") != snapshot:
                continue
            result = data["result"]
            texts = [m.get("summary") for m in result.get("items", []) + result.get("related", [])]
            channel = "mcp"
        elif item["type"] == "commandExecution":
            output = item.get("aggregatedOutput") or ""
            if output.startswith("DIAGNOSIS:") and item.get("exitCode") == 0:
                before = False
            normalized = " ".join(output.split())
            texts = [text for text in members if text in normalized]
            channel = "cli" if "cohesive lookup" in item["command"] else "other-shell"
        else:
            continue
        for text in texts:
            if text in members:
                observed.setdefault(members[text], dict(channel=channel, beforeDiagnosis=before))
    return observed


def matched_rows(plan, reports):
    """Order matched attempts by dispatch position, retaining caps and missing diagnoses."""
    trials = {(version, t["case"], t["slot"]): t for version, report in reports.items() for t in report["trials"]}
    if len(trials) != len(plan):
        raise ValueError("Unmatched attempt count")
    for index, row in enumerate(plan, 1):
        name = row["variant"]
        slot = row["arm"] + str(row["repeat"])
        trial = trials[name, row["task"], slot]
        observed = trial["summaryExposure"]
        diagnosis = trial["diagnosis"] or {}
        if not diagnosis.get("beforeFileChange"):
            diagnosis = {}
        yield dict(position=index, case=row["task"], repeat=row["repeat"], arm=row["arm"], variant=name,
                   stop=trial["stop"], passed=trial["passed"], charged=trial["budget"]["charged"],
                   gross=trial["usage"]["totalTokens"], output=trial["usage"]["outputTokens"],
                   diagnosis_s=diagnosis.get("seconds"), lines=diagnosis.get("sourceLineTexts"),
                   after_diagnosis=trial["postDiagnosisCharged"], inspection=trial["postDiagnosisILProbe"],
                   summary_count=len(observed), before_diagnosis=sum(m["beforeDiagnosis"] for m in observed.values()),
                   http=trial["httpSummaryShown"], rollback=trial["exampleShown"], source=trial.get("source"))


def compare(rows):
    """Measure within-block changes in charged tokens for every matched pair, including caps."""
    pairs = {}
    for row in rows:
        key = (row["case"], row["repeat"], row["arm"])
        pair = pairs.setdefault(key, {})
        if row["variant"] in pair:
            raise ValueError("Duplicate pair member")
        pair[row["variant"]] = row["charged"]
    if any(pair.keys() != VARIANTS.keys() for pair in pairs.values()):
        raise ValueError("Missing comparison arm")
    changes = [p["enhanced"] - p["current"] for p in pairs.values()]
    return dict(pairs=len(changes), lower=sum(n < 0 for n in changes), tied=changes.count(0),
                medianChange=median(changes), totalChange=sum(changes))


def collect(root, inputs):
    """Validate plan, grades and exposure for both variants and retain per-trial evidence."""
    verify(root, inputs)
    plan = schedule()
    if read_json(root / "schedule.json") != plan:
        raise ValueError("Combined schedule drift")
    reports = {}
    for name, config in VARIANTS.items():
        folder = root / name
        subset = [row for row in plan if row["variant"] == name]
        repair.collect(folder, inputs, config, plan=subset, current_http=True)
        data = read_json(folder / "results.json")
        for row in data["trials"]:
            cell = folder / row["case"]
            snapshot = data["cases"][row["case"]]["input"]["snapshot"]
            row["summaryExposure"] = exposure(cell / row["slot"] / "events.jsonl", snapshot, name)
        reports[name] = data
        dump(folder / "results.json", data)
    rows = list(matched_rows(plan, reports))
    with (root / "trials.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    comparisons = {}
    for case in [*TASKS, "all"]:
        comparisons[case] = {}
        for arm in [*panel.HINTS, "all"]:
            subset = [r for r in rows if case in (r["case"], "all") and arm in (r["arm"], "all")]
            comparisons[case][arm] = compare(subset)
    dump(root / "paired.json", comparisons)


def main():
    """Stage, dispatch, grade or collect one randomized documentation comparison."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "paired", "inputs"):
        parser.add_argument(name, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--binary", type=Path)
    modes.add_argument("--follow", action="store_true")
    modes.add_argument("--qualify", action="store_true")
    modes.add_argument("--collect", action="store_true")
    modes.add_argument("--inspect-capped", action="store_true")
    args = parser.parse_args()
    root, paired, inputs = args.root.resolve(), args.paired.resolve(), args.inputs.resolve()
    if sha(paired / "inputs/remainder/database.dump") != repair.PIN["starters"]["remainder"]["database"]:
        raise ValueError("Unexpected database snapshot")
    if args.binary:
        asyncio.run(run(root, inputs, args.binary.resolve()))
    elif args.follow or args.qualify:
        qualify(root, paired, args.follow)
    elif args.inspect_capped:
        for version, config in VARIANTS.items():
            repair.inspect_capped(root / version, paired, config)
    elif args.collect:
        collect(root, inputs)
    else:
        stage(root, paired, inputs)
        verify(root, inputs)


if __name__ == "__main__":
    main()
