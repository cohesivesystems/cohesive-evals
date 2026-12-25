"""Run a bounded source-free CLI or MCP reader on the frozen atomic cancellation export."""

import argparse
import asyncio
from dataclasses import replace
import hashlib
import json
import subprocess
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness import codex
from cohesive_evals.harness.budget import CALIBRATION
from cohesive_evals.harness.sandbox import SDK
from trial import ROOT, TOOLS, activity, sidecar

TASK = """Trace POST /orders/{id}/cancel-remainder using only the supplied discovery tool.
Do not open files or use other tools. Return only one JSON object without markdown.
Use these keys: service (definition ID), process (definition ID), revision (string),
policy (admission ID), timeoutSeconds (number), isolation (name), reads (ordered
array of IDs on the path that invokes both transitions), transitions (ordered array
of IDs on that path), returnsRejection (parallel array of booleans), conflictCode,
projection (ID), projected (sorted outcomes), statuses (sorted projection status codes),
rollbackStatus (status on unhandled transition refusal), and provesRollback (boolean,
does seeing that HTTP status alone prove rollback?)."""

# Expected behavior comes from the qualified reference and hand-reviewed route, independent of trace output.
EXPECTED = dict(service="fulfillment/cancellation", process="fulfillment/cancel-remainder", revision="2",
                policy="fulfillment.demo", timeoutSeconds=5, isolation="ReadCommitted",
                reads=["example/order/point-read", "fulfillment/cancellation-rows/process-read"],
                transitions=["example/order/cancel-remainder", "fulfillment/release"],
                returnsRejection=[True, False], conflictCode="OrderRemainderNotCancellable",
                projection="reservation-balance", projected=["Applied", "Replay"], statuses=[200, 404, 409],
                rollbackStatus=409, provesRollback=False)


def evaluate(path):
    """Collect final JSON and tool use for independent review, separating format failures."""
    messages = []
    traces = []
    calls = []
    for line in path.read_text().splitlines():
        event = json.loads(line)
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "agentMessage":
            messages.append(item["text"])
        elif item["type"] == "commandExecution":
            calls.append(item["command"])
            if "trace-post" in item["command"] and item["exitCode"] == 0:
                traces.append(json.loads(item["aggregatedOutput"]))
        elif item["type"] == "mcpToolCall":
            calls.append(item["tool"])
            if item["tool"] == "trace_post" and item["status"] == "completed":
                traces.append(item["result"]["structuredContent"])
    try:
        answer = json.loads(messages[-1])
    except (IndexError, json.JSONDecodeError):
        answer = None
    if not isinstance(answer, dict):
        return dict(calls=calls, formatError=True)
    wrong = [k for k, v in EXPECTED.items() if json.dumps(answer.get(k)) != json.dumps(v)]
    if len(traces) != 1 or traces[0]["changedInputs"]:
        return dict(calls=calls, traceError=True)
    digest = hashlib.sha256(json.dumps(traces[0], sort_keys=True).encode()).hexdigest()
    return dict(calls=calls, answer=answer, wrong=wrong, trace=digest, observedSnapshot=traces[0]["snapshotId"])


async def probe(inputs, binary, arm, output):
    """Expose a read-only bundle and one interface, with no application source or network."""
    output.mkdir(parents=True, exist_ok=False)
    work = inputs / "bundle"
    prior = read_json(ROOT.parent / "order-fulfillment/campaigns/atomic-04/results.json")
    for name in ("process", "service"):
        if sha(work / f"{name}.json") != prior[f"{name}Document"]:
            raise ValueError(f"Wrong {name} export")
    tools = inputs / "tools"
    version = subprocess.check_output(["dotnet", tools / "Cohesive.Sdk.Cli/Cohesive.Sdk.Cli.dll", "--version"],
                                      text=True).strip()
    if "179d1e17" not in version:
        raise ValueError("Expected published atomic discovery CLI")
    manifest = None
    options = ["-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1"]
    if arm == "mcp":
        manifest = output / "mcp.json"
        dump(manifest, dict(mcpServers=dict(cohesive=sidecar(inputs, work, workspace="workspace.json"))))
        hint = "Use the cohesive MCP server."
    else:
        options += ["-v", f"{inputs}/tools/Cohesive.Sdk.Cli:/sdk-cli:ro",
                    "-v", f"{ROOT}/cohesive:/usr/local/bin/cohesive:ro"]
        hint = "Use the cohesive CLI, starting with cohesive --help."
    packet = hint + "\n" + TASK
    policy = replace(CALIBRATION, limit=30000)
    metadata = dict(sdk=version, arm=arm, model=codex.MODEL, effort=None, prompt=packet, image=SDK, binary=sha(binary),
                    snapshot=sha(work / "workspace.json"), tokenLimit=policy.limit, seconds=180)
    metadata["toolHashes"] = {name: sha(tools / name / f"{name}.dll")
                              for name in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development",)}
    dump(output / "dispatch.json", metadata)
    async with codex.controller(work, binary, codex.MODEL, manifest, extra_args=options,
                                pinned_tools=sorted([*TOOLS, "trace_post"])) as session:
        app, _, thread, env, _ = session
        result = await codex.run(app, thread, env, packet, output, policy, seconds=180)
    events = output / "events.jsonl"
    evidence = dict(**metadata, **result, activity=activity(events))
    if result["stop"] == "completed":
        evidence.update(evaluate(events))
    dump(output / "result.json", evidence)
    print(arm, result["stop"], evidence.get("wrong"), evidence.get("calls"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("arm", choices=["cli", "mcp"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    asyncio.run(probe(args.inputs.resolve(), args.binary.resolve(), args.arm, args.output.resolve()))
