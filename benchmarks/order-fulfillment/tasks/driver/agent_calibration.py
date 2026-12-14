"""Check the author controller against a fulfillment workspace."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.harness.codex import MODEL, controller, rpc

SHELL = "Use one shell call to print pwd, uname -s and dotnet --version in that order. Make no changes."
SEMANTICS = ("Use the Cohesive semantic tools to find and inspect the order shipping transition. "
             "Report its identifier and one guard you actually observed. Make no changes.")


async def calibrate(work, binary, model, mcp):
    """Require a successful shell or semantic call from a fresh read-only participant."""
    async with controller(work, binary, model, mcp) as (app, _, thread, env, exposed):
        await rpc(app, 5, "turn/start", dict(threadId=thread, environments=env,
            sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
            input=[dict(type="text", text=SEMANTICS if mcp else SHELL, text_elements=[])]))
        return await observations(app, model, exposed)


async def observations(app, model, exposed):
    """Require actual tool executions from the transcript, independently of the model's final prose."""
    events = []
    async with asyncio.timeout(240):
        while line := await app.stdout.readline():
            msg = json.loads(line)
            if msg.get("method") == "item/completed":
                item = msg["params"]["item"]
                if item["type"] == "commandExecution":
                    events.append(dict(commandOutput=item.get("aggregatedOutput"), exitCode=item.get("exitCode")))
                elif item["type"] == "mcpToolCall":
                    events.append(dict(tool=item["tool"], server=item["server"], status=item["status"]))
            elif msg.get("method") == "turn/completed":
                if msg["params"]["turn"]["status"] != "completed":
                    raise RuntimeError("Calibration turn did not complete")
                break
        else:
            raise RuntimeError("Controller exited before completion")
    if exposed:
        passed = any(e.get("tool") == "inspect" and e["status"] == "completed" for e in events)
    else:
        passed = any(e.get("exitCode") == 0 and e["commandOutput"].splitlines() == ["/work", "Linux", "10.0.402"]
                     for e in events)
    if not passed:
        raise RuntimeError(f"Missing successful runtime observation: {events}")
    return dict(model=model, tools=exposed, events=events)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("exec_server", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--mcp", type=Path)
    args = parser.parse_args()
    result = asyncio.run(calibrate(args.workspace.resolve(), args.exec_server.resolve(), args.model, args.mcp))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
