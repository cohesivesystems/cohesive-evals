"""Run a matched multi-defect repair panel with equal locked-package discovery inputs."""

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import difflib
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
import time

from cohesive_evals.harness.schedule import blocks

import atomic_repair as panel
import cross_layer as cross
from atomic_repair import FILE, PIN, ROOT, codex, dump, files, read_json, replay, sha, sidecar

TASKS = {"mapping": panel.TASK, "refusal": cross.TASK, "replay": panel.TASK}
ROUTE = "/orders/{id}/cancel-remainder"
SYMBOLS = ["ProcessContext.Transition", "ProcessContext.TryTransition", "MapAtomicPost"]


def replay_fault(work):
    """Let replay fall through to a second stock credit of zero, provoking a rollback on retry."""
    cross.substitute(work / FILE, "if (outcome != RemainderOutcome.Applied)",
                     "if (outcome == RemainderOutcome.Conflict)")


def stage(case, folder, paired, inputs):
    """Recompile each fault and require independent evidence that its symptom reproduces."""
    if case == "mapping":
        panel.stage(folder, paired, inputs, packages=True)
    else:
        mutate = cross.inject if case == "refusal" else replay_fault
        cross.stage(folder, paired, inputs, mutate=mutate, packages=True)
        checkpoint = paired / "inputs/remainder"
        if case == "refusal":
            dump(folder / "negative.json", cross.probe(folder / "broken", checkpoint))
            dump(folder / "positive.json", cross.probe(paired / "qualification/cohesive-compact/remainder/work", checkpoint))
        else:
            observed = replay.grade(folder / "broken", PIN["image"], task="remainder", folder=checkpoint,
                                    arm="cohesive-compact", runtime=replay.DOTNET, tests=False)
            dump(folder / "negative.json", observed)
    verify(case, folder)


def verify(case, folder):
    """Require the expected control failures and unchanged frozen artifacts."""
    baseline = read_json(folder / "input.json")
    actual = files(folder / "bundle")
    if actual.pop("workspace.json") != baseline["snapshot"] or actual != baseline["packageInputs"]:
        raise ValueError("Snapshot drift")
    if case == "refusal":
        cross.check_controls(folder)
    else:
        control = read_json(folder / "negative.json")
        if (control.get("kind"), control.get("assertion"), control.get("expected"), control.get("observed")) != (
                "behavioral", "retry-0", 200, 409):
            raise ValueError(f"{case} did not reproduce: {str(control)[:350]}")


def cli(inputs, bundle, *args):
    """Run the same CLI entry point, image and default paths used in a repair slot."""
    command = ["docker", "run", "--rm", "--network", "none", "--read-only", "--user", "1654:1654",
               "--cap-drop", "ALL", "--tmpfs", "/tmp", "-e", "DOTNET_CLI_HOME=/tmp",
               "-v", f"{bundle}:/work:ro", "-w", "/work",
               "-v", f"{inputs}/tools/Cohesive.Sdk.Cli:/sdk-cli:ro",
               "-v", f"{ROOT}/cohesive:/usr/local/bin/cohesive:ro", panel.SDK, "cohesive", *args]
    return json.loads(subprocess.check_output(command, text=True, timeout=60))


async def parity(inputs, folder):
    """Verify actual stdio and CLI responses for a single pinned semantic and package snapshot."""
    bundle = folder / "bundle"
    snapshot = sha(bundle / "workspace.json")
    server = sidecar(inputs, bundle, workspace="workspace.json")
    proc = await asyncio.create_subprocess_exec(server["command"], *server["args"],
                                                stdin=-1, stdout=-1, limit=16777216)

    async def call(number, name, **args):
        """Require a structured, fresh response from this exact snapshot."""
        response = await codex.rpc(proc, number, "tools/call", dict(name=name, arguments=args), jsonrpc=True)
        if response.get("isError"):
            raise RuntimeError(str(response["content"])[:600])
        data = response["structuredContent"]
        if data["snapshotId"] != snapshot or data["changedInputs"]:
            raise ValueError("Stale MCP response")
        return data

    try:
        await codex.rpc(proc, 1, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                                   clientInfo=dict(name="repair-panel", version="1")), jsonrpc=True)
        proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        await call(2, "workspace", limit=1)
        trace = await call(3, "trace_post", route=ROUTE, expectedSnapshot=snapshot)
        if trace != cli(inputs, bundle, "trace-post", ROUTE):
            raise ValueError("Trace mismatch")
        evidence = dict(snapshot=snapshot, trace=trace["result"], lookups={})
        for serial, symbol in enumerate(SYMBOLS, 4):
            mcp = (await call(serial, "lookup", symbol=symbol, expectedSnapshot=snapshot))["result"]
            result = cli(inputs, bundle, "lookup", symbol)
            if not result["items"] or result != mcp:
                raise ValueError(f"Lookup mismatch: {symbol}: {str(result)[:190]} vs {str(mcp)[:190]}")
            evidence["lookups"][symbol] = result
        dump(folder / "parity.json", evidence)
    finally:
        proc.stdin.close()
        await codex.terminate(proc)


def schedule():
    """Shuffle matched trios reproducibly while keeping the three arms together."""
    return list(blocks([codex.MODEL], list(TASKS), list(panel.HINTS), 5, 286))


def require_parity(root):
    """Reject incomplete or stale qualification before spending a reader turn."""
    common = None
    for case in TASKS:
        folder = root / case
        verify(case, folder)
        evidence = read_json(folder / "parity.json")
        if evidence["snapshot"] != sha(folder / "bundle/workspace.json") or set(evidence["lookups"]) != set(SYMBOLS):
            raise ValueError("Preflight missing or stale")
        if common is not None and common != evidence["lookups"]:
            raise ValueError("Package results differ across tasks")
        common = evidence["lookups"]


async def run(root, inputs, binary):
    """Run matched trios in separate containers and preserve all stops, including capped turns."""
    require_parity(root)
    plan = schedule()
    dump(root / "schedule.json", plan)
    for offset in range(0, len(plan), 3):
        group = plan[offset:offset + 3]
        pending = []
        for row in group:
            case = row["task"]
            slot = row["arm"] + str(row["repeat"])
            if not (root / case / slot / "meter.json").exists():
                pending.append(panel.run_slot(root / case, inputs, binary, slot, task=TASKS[case]))
        if pending:
            print("block", offset // 3 + 1, case, group[0]["repeat"], flush=True)
            results = await asyncio.gather(*pending, return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result


def qualify(root, paired, *, follow=False):
    """Grade distinct source manifests once, optionally following the bounded live panel."""
    cache = root / "grades"
    cache.mkdir(exist_ok=True)
    scheduled = {}
    pending = schedule()
    with ThreadPoolExecutor(max_workers=2) as workers:
        while pending:
            for row in pending.copy():
                folder = root / row["task"]
                slot = row["arm"] + str(row["repeat"])
                path = folder / slot / "meter.json"
                if not path.exists():
                    continue
                pending.remove(row)
                if read_json(path)["stop"] != "completed":
                    continue
                with TemporaryDirectory() as temp:
                    digest = panel.freeze(folder, slot, Path(temp) / "work")
                if digest in scheduled or (cache / f"{digest}.json").exists():
                    continue
                print("qualifying", row["task"], slot, digest, flush=True)
                scheduled[digest] = workers.submit(panel.qualify, folder, paired, extra_checks=cross.check_repair,
                                                    slots=[slot], cache=cache)
            if not follow:
                break
            if pending:
                time.sleep(8)
        for job in scheduled.values():
            job.result()


def readings(path, snapshot):
    """Track voluntary use from actual structured results and shell output, without assuming comprehension."""
    trace = False
    lookup = False
    hit = False
    queries = []
    for line in path.read_text().splitlines():
        event = json.loads(line)
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "mcpToolCall":
            data = (item.get("result") or {}).get("structuredContent") or {}
            if item["tool"] == "trace_post" and data.get("snapshotId") == snapshot:
                trace = True
            if item["tool"] == "lookup":
                lookup = True
                queries.append(dict(symbol=item.get("arguments", {}).get("symbol"),
                                    total=data.get("result", {}).get("total"), status=item.get("status")))
                if data.get("snapshotId") == snapshot and data["result"].get("items"):
                    hit = True
        elif item["type"] == "commandExecution":
            command = item["command"].partition("<<")[0]
            output = item.get("aggregatedOutput") or ""
            if "cohesive trace-post" in command and snapshot in output:
                trace = True
            if "cohesive lookup" in command:
                lookup = True
                if '"signature":' in output and '"package":"Cohesive' in output:
                    hit = True
    evidence = dict(trace=trace, lookup=lookup, lookupHit=hit)
    if queries:
        evidence["mcpLookups"] = queries
    return evidence


def summarize(rows):
    """Compute attempt-weighted usage, separate completion and correctness, and omit absent markers."""
    observed = [r for r in rows if r["diagnosis"] and r["diagnosis"]["beforeFileChange"]]
    return dict(attempts=len(rows), stops=dict(Counter(r["stop"] for r in rows)),
                passed=sum(r["passed"] for r in rows), diagnoses=len(observed),
                trace=sum(r["trace"] for r in rows), lookup=sum(r["lookup"] for r in rows),
                lookupHit=sum(r["lookupHit"] for r in rows),
                totalTokens=median(r["usage"]["totalTokens"] for r in rows),
                charged=median(r["budget"]["charged"] for r in rows),
                chargedSum=sum(r["budget"]["charged"] for r in rows),
                outputTokens=median(r["usage"]["outputTokens"] for r in rows),
                diagnosisSeconds=median(r["diagnosis"]["seconds"] for r in observed) if observed else None,
                sourceLines=median(r["diagnosis"]["sourceLineTexts"] for r in observed) if observed else None)


def write_table(path, trials):
    """Write a compact per-slot audit table, leaving unobserved diagnoses and grades blank."""
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["case", "slot", "stop", "passed", "total_tokens", "cached_input", "output",
                         "charged", "elapsed_s", "diagnosis_s", "source_line_texts", "trace",
                         "lookup", "lookup_hit", "application_hash"])
        for t in trials:
            diagnosis = t["diagnosis"] or {}
            if not diagnosis.get("beforeFileChange"):
                diagnosis = {}
            writer.writerow([t["case"], t["slot"], t["stop"], t["passed"], t["usage"]["totalTokens"],
                             t["usage"]["cachedInputTokens"], t["usage"]["outputTokens"], t["budget"]["charged"],
                             t["elapsedSeconds"], diagnosis.get("seconds"), diagnosis.get("sourceLineTexts"),
                             t["trace"], t["lookup"], t["lookupHit"], t.get("source")])


def collect(root, inputs):
    """Join the verified trials and retain a single copy of each independent build qualification."""
    require_parity(root)
    if read_json(root / "schedule.json") != schedule():
        raise ValueError("The schedule changed")
    cases = {}
    trials = []
    grades = {}
    for case, task in TASKS.items():
        folder = root / case
        slots = [r["arm"] + str(r["repeat"]) for r in schedule() if r["task"] == case]
        panel.collect(folder, inputs, task=task, slots=slots, cache=root / "grades")
        data = read_json(folder / "results.json")
        cases[case] = {key: data[key] for key in ("negative", "task", "input")}
        if case == "refusal":
            cases[case]["positive"] = read_json(folder / "positive.json")
        cases[case]["parity"] = read_json(folder / "parity.json")
        for row in data["trials"]:
            slot = folder / row["slot"]
            row["case"] = case
            row.update(readings(slot / "events.jsonl", data["input"]["snapshot"]))
            row["passed"] = False
            if row["stop"] == "completed":
                grade = row.pop("qualification")
                row["source"] = grade["source"]
                grades[grade["source"]] = grade
                row["passed"] = (grade.get("tests") == "passed" and grade.get("scenarios") == PIN["scenarios"]
                                 and "crossLayer" in grade and not cross.failures(grade["crossLayer"]))
                changes = []
                for src in sorted((folder / "broken/src").rglob("*.cs")):
                    name = src.relative_to(folder / "broken")
                    updated = slot / "work" / name
                    changes.extend(difflib.unified_diff(src.read_text().splitlines(True),
                                                        updated.read_text().splitlines(True), f"a/{name}", f"b/{name}"))
                row["patch"] = "".join(changes)
            trials.append(row)
    stats = {}
    for case in [*TASKS, "all"]:
        stats[case] = {arm: summarize([t for t in trials if t["arm"] == arm and case in ("all", t["case"])])
                       for arm in panel.HINTS}
    report = {key: data[key] for key in ("model", "binary", "image", "tools", "sdk", "hints")}
    report.update(schedule=schedule(), cases=cases, trials=trials, grades=grades, summary=stats)
    dump(root / "results.json", report)
    write_table(root / "trials.csv", trials)
    print(json.dumps(stats, indent=2))


def main():
    """Prepare, check or run the pinned comparison with isolated inputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "paired", "inputs"):
        parser.add_argument(name, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--binary", type=Path)
    modes.add_argument("--qualify", action="store_true")
    modes.add_argument("--follow", action="store_true")
    modes.add_argument("--collect", action="store_true")
    args = parser.parse_args()
    root, paired, inputs = args.root.resolve(), args.paired.resolve(), args.inputs.resolve()
    panel.check_tools(inputs)
    if sha(paired / "inputs/remainder/database.dump") != PIN["starters"]["remainder"]["database"]:
        raise ValueError("Unexpected database snapshot")
    if args.collect:
        collect(root, inputs)
    elif args.qualify or args.follow:
        qualify(root, paired, follow=args.follow)
    elif args.binary:
        asyncio.run(run(root, inputs, args.binary.resolve()))
    else:
        for case in TASKS:
            stage(case, root / case, paired, inputs)
            asyncio.run(parity(inputs, root / case))
        require_parity(root)


if __name__ == "__main__":
    main()
