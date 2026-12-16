"""Run a matched multi-defect repair panel with equal locked-package discovery inputs."""

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
import csv
import difflib
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
import time

from cohesive_evals.harness.budget import token_update, uncached
from cohesive_evals.harness.schedule import blocks

import atomic_repair as panel
import cross_layer as cross
from atomic_repair import FILE, PIN, ROOT, codex, dump, files, read_json, replay, sha, sidecar

TASKS = {"mapping": panel.TASK, "refusal": cross.TASK, "replay": panel.TASK}
ROUTE = "/orders/{id}/cancel-remainder"
SYMBOLS = ["ProcessContext.Transition", "ProcessContext.TryTransition", "MapAtomicPost"]


@dataclass(frozen=True)
class Configuration:
    """Select a fixed discovery build and its matched cases without changing earlier schedules."""

    sdk: str
    cases: tuple[str, ...]
    aliases: tuple[str, ...] = ()


ORIGINAL_DISCOVERY = "61a267da12c56517662f0e1818a12db04c22ec5e97ba6c0eac0394ff718f5d0c"
ORIGINAL = Configuration("179d1e17", tuple(TASKS))
ROLLBACK = Configuration("b77c7b00", ("refusal",), ("Abort", "AbortAtomic", "Rollback", "Transition", "TryTransition"))


def discovery_hash(inputs):
    """Require identical CLI and MCP discovery implementations and return their shared hash."""
    hashes = {sha(inputs / "tools" / name / "Cohesive.Sdk.Discovery.dll") for name in panel.check_tools(inputs)}
    if len(hashes) != 1:
        raise ValueError("Discovery assemblies differ")
    return hashes.pop()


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


async def parity(inputs, folder, config=ORIGINAL):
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
        for serial, symbol in enumerate([*SYMBOLS, *config.aliases], 4):
            mcp = (await call(serial, "lookup", symbol=symbol, expectedSnapshot=snapshot))["result"]
            result = cli(inputs, bundle, "lookup", symbol)
            if (not result["items"] and symbol not in config.aliases) or result != mcp:
                raise ValueError(f"Lookup mismatch: {symbol}: {str(result)[:190]} vs {str(mcp)[:190]}")
            if symbol in config.aliases and "AtomicRollbackTests" not in result.get("guidance", ""):
                raise ValueError(f"Missing rollback example for {symbol}")
            evidence["lookups"][symbol] = result
        evidence["discoveryHash"] = discovery_hash(inputs)
        dump(folder / "parity.json", evidence)
    finally:
        proc.stdin.close()
        await codex.terminate(proc)


def schedule(config=ORIGINAL):
    """Shuffle matched trios reproducibly while keeping the three arms together."""
    return list(blocks([codex.MODEL], list(config.cases), list(panel.HINTS), 5, 286))


def require_baseline(model, image, binary, hints):
    """Refuse to compare a changed controller, participant environment or interface prompt."""
    prior = read_json(ROOT / "evidence/repair-panel-01/results.json")
    if (model, image, binary, hints) != (prior["model"], prior["image"], prior["binary"], prior["hints"]):
        raise ValueError("Controller, image or hints differ from the baseline")


def require_parity(root, inputs, config):
    """Reject incomplete or stale qualification before spending a reader turn."""
    common = None
    digest = discovery_hash(inputs)
    for case in config.cases:
        folder = root / case
        verify(case, folder)
        evidence = read_json(folder / "parity.json")
        expected = set(SYMBOLS).union(config.aliases)
        if evidence["snapshot"] != sha(folder / "bundle/workspace.json") or set(evidence["lookups"]) != expected:
            raise ValueError("Preflight missing or stale")
        if config == ROLLBACK:
            previous = read_json(ROOT / "evidence/repair-panel-01/results.json")["cases"][case]
            if previous["input"] != read_json(folder / "input.json") or previous["task"] != TASKS[case]:
                raise ValueError("Refusal fixture or prompt changed")
        if evidence.get("discoveryHash", ORIGINAL_DISCOVERY) != digest:
            raise ValueError("Discovery assembly changed after preflight")
        for symbol in config.aliases:
            if "AtomicRollbackTests" not in evidence["lookups"][symbol].get("guidance", ""):
                raise ValueError("Missing rollback guidance")
        if common is not None and common != evidence["lookups"]:
            raise ValueError("Package results differ across tasks")
        common = evidence["lookups"]


async def run(root, inputs, binary, config):
    """Run matched trios in separate containers and preserve all stops, including capped turns."""
    require_parity(root, inputs, config)
    if config == ROLLBACK:
        require_baseline(codex.MODEL, panel.SDK, sha(binary), panel.HINTS)
    plan = schedule(config)
    dump(root / "schedule.json", plan)
    for offset in range(0, len(plan), 3):
        group = plan[offset:offset + 3]
        pending = []
        for row in group:
            case = row["task"]
            slot = row["arm"] + str(row["repeat"])
            if not (root / case / slot / "meter.json").exists():
                pending.append(panel.run_slot(root / case, inputs, binary, slot, task=TASKS[case],
                                              sdk=config.sdk))
        if pending:
            print("block", offset // 3 + 1, case, group[0]["repeat"], flush=True)
            results = await asyncio.gather(*pending, return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result


def qualify(root, paired, config, *, follow=False):
    """Grade distinct source manifests once, optionally following the bounded live panel."""
    cache = root / "grades"
    cache.mkdir(exist_ok=True)
    scheduled = {}
    pending = schedule(config)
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
    inspection = False
    shown = False
    diagnosis = False
    before = False
    charged = None
    at_marker = None
    for line in path.read_text().splitlines():
        event = json.loads(line)
        update = token_update(event)
        if update:
            charged = uncached(update[0])
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        guidance = ""
        if item["type"] == "mcpToolCall":
            data = (item.get("result") or {}).get("structuredContent") or {}
            if item["tool"] == "trace_post" and data.get("snapshotId") == snapshot:
                trace = True
            if item["tool"] == "lookup":
                lookup = True
                if data.get("snapshotId") == snapshot:
                    guidance = data["result"].get("guidance") or ""
                queries.append(dict(symbol=item.get("arguments", {}).get("symbol"),
                                    total=data.get("result", {}).get("total"), status=item.get("status")))
                if data.get("snapshotId") == snapshot and data["result"].get("items"):
                    hit = True
        elif item["type"] == "commandExecution":
            # Count explicit method-body probes, excluding checks for installed tools.
            if diagnosis and any(name in item["command"] for name in
                                 ("GetILAsByteArray", "GetMethodBody", "PEReader", "GetILBytes", "GetMethodIL")):
                inspection = True
            command = item["command"].partition("<<")[0]
            output = item.get("aggregatedOutput") or ""
            if not diagnosis and output.startswith("DIAGNOSIS:") and item.get("exitCode") == 0:
                diagnosis = True
                at_marker = charged
            if "cohesive trace-post" in command and snapshot in output:
                trace = True
            if "cohesive lookup" in command:
                lookup = True
                guidance = output
                if '"signature":' in output and '"package":"Cohesive' in output:
                    hit = True
        if "AtomicRollbackTests" in guidance and "process.Transition(Confirm" in guidance:
            shown = True
            before = before or not diagnosis
    # Usage notifications bracket requests. Split only at the last observed counter before the marker.
    evidence = dict(trace=trace, lookup=lookup, lookupHit=hit, exampleShown=shown,
                    exampleBeforeDiagnosis=before, postDiagnosisCharged=None, postDiagnosisILProbe=inspection)
    if at_marker is not None:
        evidence["postDiagnosisCharged"] = charged - at_marker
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
                         "lookup", "lookup_hit", "application_hash", "example_shown", "example_before_diagnosis",
                         "post_diagnosis_charged", "post_diagnosis_il_probe"])
        for t in trials:
            diagnosis = t["diagnosis"] or {}
            if not diagnosis.get("beforeFileChange"):
                diagnosis = {}
            writer.writerow([t["case"], t["slot"], t["stop"], t["passed"], t["usage"]["totalTokens"],
                             t["usage"]["cachedInputTokens"], t["usage"]["outputTokens"], t["budget"]["charged"],
                             t["elapsedSeconds"], diagnosis.get("seconds"), diagnosis.get("sourceLineTexts"),
                             t["trace"], t["lookup"], t["lookupHit"], t.get("source"), t["exampleShown"],
                             t["exampleBeforeDiagnosis"], t["postDiagnosisCharged"], t["postDiagnosisILProbe"]])


def collect(root, inputs, config):
    """Join the verified trials and retain a single copy of each independent build qualification."""
    require_parity(root, inputs, config)
    if read_json(root / "schedule.json") != schedule(config):
        raise ValueError("The schedule changed")
    cases = {}
    trials = []
    grades = {}
    for case in config.cases:
        task = TASKS[case]
        folder = root / case
        slots = [r["arm"] + str(r["repeat"]) for r in schedule(config) if r["task"] == case]
        panel.collect(folder, inputs, task=task, slots=slots, cache=root / "grades")
        data = read_json(folder / "results.json")
        if config == ROLLBACK:
            require_baseline(data["model"], data["image"], data["binary"], data["hints"])
        if data["sdk"] != config.sdk:
            raise ValueError("Wrong discovery revision")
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
    for case in [*config.cases, "all"]:
        stats[case] = {arm: summarize([t for t in trials if t["arm"] == arm and case in ("all", t["case"])])
                       for arm in panel.HINTS}
    report = {key: data[key] for key in ("model", "binary", "image", "tools", "sdk", "hints")}
    report.update(schedule=schedule(config), cases=cases, trials=trials, grades=grades, summary=stats)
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
    parser.add_argument("--rollback", action="store_true", help="Repeat refusal with rollback discovery")
    args = parser.parse_args()
    root, paired, inputs = args.root.resolve(), args.paired.resolve(), args.inputs.resolve()
    config = ROLLBACK if args.rollback else ORIGINAL
    digest = discovery_hash(inputs)
    if config == ORIGINAL and digest != ORIGINAL_DISCOVERY:
        raise ValueError("Original panel requires the original discovery assembly")
    if sha(paired / "inputs/remainder/database.dump") != PIN["starters"]["remainder"]["database"]:
        raise ValueError("Unexpected database snapshot")
    if args.collect:
        collect(root, inputs, config)
    elif args.qualify or args.follow:
        qualify(root, paired, config, follow=args.follow)
    elif args.binary:
        asyncio.run(run(root, inputs, args.binary.resolve(), config))
    else:
        for case in config.cases:
            stage(case, root / case, paired, inputs)
            asyncio.run(parity(inputs, root / case, config))
        require_parity(root, inputs, config)


if __name__ == "__main__":
    main()
