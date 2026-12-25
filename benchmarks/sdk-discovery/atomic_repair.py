"""Compare source-only, CLI and MCP repair of one misclassified cancellation endpoint."""

import argparse
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness import codex
from cohesive_evals.harness.budget import CALIBRATION
from cohesive_evals.harness.sandbox import SDK, files
from trial import ROOT, TOOLS, sidecar

FULFILLMENT = ROOT.parent / "order-fulfillment"
sys.path.insert(0, str(FULFILLMENT / "probes/transactional-command"))
import replay

REFERENCE = FULFILLMENT / "campaigns/atomic-04"
PIN = read_json(REFERENCE / "results.json")
FILE = replay.APP / "RemainderCancellation.cs"
SLOTS = "cli1 source1 mcp1 source2 mcp2 cli2 mcp3 cli3 source3".split()


def inject(text):
    """Exchange two valid response decisions without changing transaction logic."""
    before = "conflict: RemainderOutcome.Conflict"
    after = "RemainderOutcome.Applied, RemainderOutcome.Replay"
    if text.count(before) != 1 or text.count(after) != 1:
        raise ValueError("Unexpected cancellation mapping")
    return text.replace(before, "conflict: RemainderOutcome.Replay").replace(
        after, "RemainderOutcome.Applied, RemainderOutcome.Conflict")


def export_workspace(root, inputs, report, *, packages=False):
    """Bundle the endpoint through the SDK, optionally adding the exact application lock and feed."""
    bundle = root / "bundle"
    if packages:
        work = root / "broken"
        shutil.copyfile(work / replay.APP / "packages.lock.json", bundle / "packages.lock.json")
        shutil.copytree(work / "packages", bundle / "packages")
        report["packageInputs"] = files(bundle)
    flags = ["--packages"] if packages else []
    shutil.copytree(ROOT / "evidence/atomic-reader-01/export", root / "export", ignore=shutil.ignore_patterns("bin", "obj"))
    (root / "tools").symlink_to(inputs / "tools", target_is_directory=True)
    subprocess.run(["dotnet", "run", "--project", root / "export", "--", bundle, *flags], check=True)
    report["snapshot"] = sha(bundle / "workspace.json")
    dump(root / "input.json", report)


def stage(root, paired, inputs, *, packages=False, prepare=None):
    """Build the faulty export in isolation and confirm that the HTTP oracle detects the defect."""
    source = paired / "qualification/cohesive-compact/remainder/work"
    if replay.digest(source) != PIN["source"]:
        raise ValueError("Reference digest mismatch")
    work = root / "broken"
    bundle = root / "bundle"
    folder = paired / "inputs/remainder"
    shutil.copytree(source, work)
    handler = work / FILE
    handler.write_text(inject(handler.read_text()))
    if prepare:
        prepare(work)
    bundle.mkdir()
    report = dict(starters=PIN["starters"], source=replay.digest(work))
    # The qualification probe must assert the injected decisions, never export the known-good mapping.
    inspector = (REFERENCE / "inspect.cs.txt").read_text().replace(
        'post.Conflict != "Conflict"', 'post.Conflict != "Replay"').replace(
        '["Applied", "Replay"]', '["Applied", "Conflict"]')
    (root / "inspect.cs.txt").write_text(inspector)
    replay.inspect_service(work, folder, PIN["image"], bundle, root, report)
    if report["processDocument"] != PIN["processDocument"] or report["serviceDocument"] == PIN["serviceDocument"]:
        raise ValueError("Expected only Service semantics to change")
    export_workspace(root, inputs, report, packages=packages)
    observed = replay.grade(work, PIN["image"], task="remainder", folder=folder,
                            arm="cohesive-compact", runtime=replay.DOTNET, tests=False)
    dump(root / "negative.json", observed)
    print(str(observed)[:500])


TASK = """Diagnose and repair one regression in this order fulfillment application.
POST /orders/{id}/cancel-remainder succeeds on a packed order. Retrying the identical
request now returns 409 instead of 200 with the current balance. An order already
fully shipped must still return 409. Preserve atomic inventory release, all existing
policies, response bodies, and missing-order behavior. Make the smallest production
source fix. Do not modify tests or dependencies. The evaluator will run PostgreSQL
checks separately. No database is available here.
Before any edit run one separate shell command printing a line starting DIAGNOSIS:
with your specific root cause and proposed correction. Then implement your fix.
Briefly explain the change. You have 5 minutes and 40,000 uncached plus output tokens."""
HINTS = {
    "source": "You have the application source.",
    "cli": "You have the application source and optional cohesive CLI. The pre-edit workspace.json is in /work.",
    "mcp": "You have the application source and optional cohesive MCP server with the pre-edit workspace.",
}


async def run_slot(root, inputs, binary, slot, *, task=TASK, sdk="179d1e17"):
    """Run one independent writable trial with matching code and only the selected discovery interface."""
    arm = slot[:-1]
    output = root / slot
    work = output / "work"
    shutil.copytree(root / "broken", work)
    baseline = read_json(root / "input.json")
    if replay.digest(work) != baseline["source"] or sha(root / "bundle/workspace.json") != baseline["snapshot"]:
        raise ValueError("Staging drift")
    options = ["-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1"]
    manifest = None
    if arm == "cli":
        if "packageInputs" in baseline:
            shutil.copyfile(root / "bundle/packages.lock.json", work / "packages.lock.json")
        for name in ("service.json", "process.json", "workspace.json"):
            shutil.copyfile(root / "bundle" / name, work / name)
        options += ["-v", f"{inputs}/tools/Cohesive.Sdk.Cli:/sdk-cli:ro",
                    "-v", f"{ROOT}/cohesive:/usr/local/bin/cohesive:ro"]
    if arm == "mcp":
        manifest = output / "mcp.json"
        server = sidecar(inputs, root / "bundle", workspace="workspace.json")
        dump(manifest, dict(mcpServers=dict(cohesive=server)))
    for path in [work, *work.rglob("*")]:
        path.chmod(0o777 if path.is_dir() else 0o666)
    policy = replace(CALIBRATION, limit=40000)
    packet = HINTS[arm] + "\n" + task
    dump(output / "dispatch.json", dict(slot=slot, model=codex.MODEL, image=SDK, binary=sha(binary),
                                        prompt=packet, input=baseline["source"], sdk=sdk))
    async with codex.controller(work, binary, codex.MODEL, manifest, writable=True, extra_args=options,
                                pinned_tools=sorted([*TOOLS, "trace_post"])) as session:
        app, _, thread, env, _ = session
        result = await codex.run(app, thread, env, packet, output, policy, seconds=300)
    dump(output / "meter.json", result)
    print(slot, result["stop"], result["budget"], flush=True)


def freeze(root, slot, target):
    """Rebuild a clean submission from production edits, rejecting changes outside the allowed source."""
    base = root / "broken"
    work = root / slot / "work"
    shutil.copytree(base, target)
    before = files(base)
    after = files(work)
    for name in sorted(set(before) | set(after)):
        if before.get(name) == after.get(name):
            continue
        if name in {"service.json", "process.json", "workspace.json", "packages.lock.json"} and slot.startswith("cli"):
            if sha(root / "bundle" / name) != after.get(name):
                raise ValueError(f"{slot} altered discovery inputs")
            continue
        path = Path(name)
        if {"bin", "obj"} & set(path.parts):
            continue
        if not path.is_relative_to("src") or path.suffix != ".cs" or name not in before or name not in after:
            raise ValueError(f"Review unexpected change in {slot}: {name}")
        shutil.copyfile(work / name, target / name)
    return replay.digest(target)


def qualify(root, paired, *, extra_checks=None, slots=SLOTS, cache=None, stop="completed"):
    """Grade byte-identical repairs once for a selected stop category, keeping capped diagnostics separate."""
    folder = paired / "inputs/remainder"
    for slot in slots:
        meter = root / slot / "meter.json"
        if not meter.exists() or read_json(meter)["stop"] != stop:
            continue
        with TemporaryDirectory() as temp:
            work = Path(temp) / "candidate"
            digest = freeze(root, slot, work)
            path = (cache or root) / f"{digest}.json"
            if path.exists():
                continue
            report = dict(source=digest, application=replay.sizes(work))
            for tests in (False, True):
                check = replay.grade(work, PIN["image"], task="remainder", folder=folder,
                                     arm="cohesive-compact", runtime=replay.DOTNET, tests=tests)
                if check["kind"] != "passed":
                    report["failedCheck"] = check
                    break
                if tests:
                    report["tests"] = check["kind"]
                else:
                    report["scenarios"] = [s["scenario"] for s in check["scenarios"]]
            if "failedCheck" not in report and extra_checks is not None:
                report.update(extra_checks(work, folder))
            elif "failedCheck" not in report:
                replay.rollback(work, folder, PIN["image"], "new StockQuantity(reservation.Remaining)")
                report["rejectedCreditRollback"] = "passed"
            dump(path, report)
            print(report, flush=True)


def exposure(root, events):
    """Count distinct C# line texts visible in shell output and time the explicit diagnosis marker."""
    known = {line.strip() for folder in ("src", "tests")
             for file in (root / "broken" / folder).rglob("*.cs")
             for line in file.read_text().splitlines() if re.search(r"\w", line)}
    seen = set()
    calls = []
    diagnosis = None
    first_edit = None
    start = None
    for raw in events.read_text().splitlines():
        event = json.loads(raw)
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        when = event["emittedAtMs"]
        kind = item["type"]
        if kind == "userMessage":
            start = when
        if kind == "fileChange" and first_edit is None:
            first_edit = when
        if kind == "mcpToolCall":
            calls.append(dict(tool=item["tool"], status=item["status"], beforeDiagnosis=diagnosis is None))
        if kind != "commandExecution":
            continue
        output = item.get("aggregatedOutput") or ""
        # Remove common grep path/line prefixes and numbered cat or nl output.
        for line in output.splitlines():
            text = re.sub(r"^(?:.*?\.cs[:-])?(?:\s*\d+[:\t-])?", "", line).strip()
            if text in known:
                seen.add(text)
        command = item["command"]
        calls.append(dict(tool="shell", command=command, exit=item["exitCode"], beforeDiagnosis=diagnosis is None))
        if diagnosis is None and output.startswith("DIAGNOSIS:") and item["exitCode"] == 0:
            diagnosis = dict(text=output.strip(), seconds=(when - start) / 1000,
                             sourceLineTexts=len(seen), beforeFileChange=first_edit is None)
    return dict(diagnosis=diagnosis, sourceLineTexts=len(seen), calls=calls)


def summary(rows):
    """Report completion, behavioral passes, and per-arm medians over metered completed turns."""
    result = {}
    for arm in HINTS:
        trials = [item for item in rows if item["arm"] == arm]
        completed = [item for item in trials if item["stop"] == "completed"]
        observed = [item["diagnosis"] for item in completed if item["diagnosis"]]
        stats = dict(attempts=len(trials), completed=len(completed), markers=len(observed),
                     passed=sum(item["qualification"].get("rejectedCreditRollback") == "passed" and
                                item["qualification"].get("tests") == "passed" and
                                item["qualification"].get("scenarios") == PIN["scenarios"] for item in completed))
        if completed:
            stats["totalTokens"] = median(item["usage"]["totalTokens"] for item in completed)
            stats["uncachedPlusOutput"] = median(item["budget"]["charged"] for item in completed)
            stats["outputTokens"] = median(item["usage"]["outputTokens"] for item in completed)
            stats["turnSeconds"] = median(item["elapsedSeconds"] for item in completed)
            stats["sourceLineTexts"] = median(item["sourceLineTexts"] for item in completed)
        if observed:
            stats["diagnosisSeconds"] = median(d["seconds"] for d in observed)
            stats["sourceLineTextsAtDiagnosis"] = median(d["sourceLineTexts"] for d in observed)
        result[arm] = stats
    return result


def check_tools(inputs):
    """Require both published entry assemblies from the qualified reader panel."""
    hashes = read_json(ROOT / "evidence/atomic-reader-01/results.json")["cli1"]["toolHashes"]
    for name, expected in hashes.items():
        if sha(inputs / "tools" / name / f"{name}.dll") != expected:
            raise ValueError("Discovery tool changed")
    return hashes


def collect(root, inputs, *, task=TASK, slots=SLOTS, cache=None):
    """Join disjoint controller and behavioral evidence only when the clean submission hash agrees."""
    hashes = check_tools(inputs)
    rows = []
    first = read_json(root / slots[0] / "dispatch.json")
    for slot in slots:
        output = root / slot
        dispatch = read_json(output / "dispatch.json")
        if any(dispatch[key] != first[key] for key in ("model", "binary", "image", "sdk")):
            raise ValueError("Controller drift")
        expected = HINTS[slot[:-1]] + "\n" + task
        if dispatch["input"] != read_json(root / "input.json")["source"] or dispatch["prompt"] != expected:
            raise ValueError("Trial input drift")
        result = read_json(output / "meter.json")
        row = dict(slot=slot, arm=slot[:-1], **result, **exposure(root, output / "events.jsonl"))
        if result["stop"] == "completed":
            with TemporaryDirectory() as temp:
                digest = freeze(root, slot, Path(temp) / "work")
            qualification = read_json((cache or root) / f"{digest}.json")
            if qualification["source"] != digest:
                raise ValueError("Wrong qualification manifest")
            row["qualification"] = qualification
        rows.append(row)
    dump(root / "results.json", dict(summary=summary(rows), tools=hashes, sdk=first["sdk"],
                                    input=read_json(root / "input.json"), negative=read_json(root / "negative.json"),
                                    model=first["model"], binary=first["binary"], image=first["image"],
                                    task=task, hints=HINTS, trials=rows))


def main():
    """Stage once, run independent slots, or reuse completed evidence without retrying failed behavior."""
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "paired", "inputs"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--qualify", action="store_true")
    parser.add_argument("--collect", action="store_true")
    args = parser.parse_args()
    root, paired, inputs = args.root.resolve(), args.paired.resolve(), args.inputs.resolve()
    if sha(paired / "inputs/remainder/database.dump") != PIN["starters"]["remainder"]["database"]:
        raise ValueError("Unexpected database checkpoint")
    if args.collect:
        collect(root, inputs)
        return
    if args.qualify:
        qualify(root, paired)
        return
    if not args.binary:
        stage(root, paired, inputs)
        return
    check_tools(inputs)
    control = read_json(root / "negative.json")
    if control["kind"] != "behavioral" or control["assertion"] != "retry-0" or control["observed"] != 409:
        raise ValueError("Fault did not reproduce")
    for slot in SLOTS:
        if not (root / slot / "meter.json").exists():
            asyncio.run(run_slot(root, inputs, args.binary.resolve(), slot))


if __name__ == "__main__":
    main()
