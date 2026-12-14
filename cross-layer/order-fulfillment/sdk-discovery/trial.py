"""Schedule matched discovery trials and reuse the isolated fulfillment author controllers."""

import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import random
import shutil
import subprocess

from benchmark import ARMS, MARKERS, ROOT, TASKS, grade, inspect_source, stage, verify
from cohesive_evals.evidence import dump, read_json, sha
import agent_calibration
import author_session
import claude_author
from budget import CALIBRATION
from participant import SDK, files
from shell_activity import category

MODELS = {"codex": author_session.MODEL, "claude": claude_author.MODEL}
TOOLS = "check compare compatibility impact inspect learn lookup references resolve workspace".split()


def schedule(models, seed, repeats=3):
    """Block by model, task and repetition, shuffling both blocks and exposure order."""
    rng = random.Random(seed)
    blocks = [(model, task, i) for model in models for task in MARKERS for i in range(1, repeats + 1)]
    rng.shuffle(blocks)
    for model, task, repeat in blocks:
        for arm in rng.sample(ARMS, len(ARMS)):
            yield dict(model=model, task=task, repeat=repeat, arm=arm, seed=seed,
                       controller=MODELS.get(model), id=f"{model}-{task}-{repeat}-{arm}")


def sidecar(inputs, work):
    """Launch the pinned read-only SDK catalog over stdio without an application export."""
    name = "Cohesive.Adapters.Mcp.Development"
    return dict(command=shutil.which("docker"), args=[
        "run", "--rm", "-i", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--user", "1654:1654", "--tmpfs", "/tmp", "-e", "DOTNET_CLI_HOME=/tmp",
        "-v", f"{inputs}/tools/{name}:/server:ro", "-v", f"{work}:/work:ro",
        SDK, "dotnet", f"/server/{name}.dll", "/work", "absent.json"])


def activity(path):
    """Count completed shell and MCP calls without claiming that a result was understood."""
    counts = Counter()
    with path.open() as events:
        for line in events:
            event = json.loads(line)
            if event.get("method") != "item/completed":
                continue
            item = event["params"]["item"]
            if item["type"] == "mcpToolCall":
                counts["mcp." + item["tool"]] += 1
            elif item["type"] == "commandExecution":
                counts[item.get("category") or category(item.get("command"))] += 1
    return dict(counts)


async def author(row, inputs, output, binary):
    """Run one fresh, bounded agent in a writable offline container and return metered usage."""
    work = output / "work"
    packet = CALIBRATION.prompt(stage(inputs, work, row["task"], row["arm"]))
    work.chmod(0o777)
    options = ["-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget",
               "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1"]
    discovery = None
    manifest = None
    if row["arm"] == "combined":
        options += ["-v", f"{inputs}/tools/Cohesive.Sdk.Cli:/sdk-cli:ro",
                    "-v", f"{ROOT}/cohesive:/usr/local/bin/cohesive:ro"]
        discovery = dict(server=sidecar(inputs, work), tools=TOOLS)
        manifest = output / "mcp.json"
        dump(manifest, dict(mcpServers=dict(cohesive=discovery["server"])))
    is_claude = row["model"] == "claude"
    controller = claude_author if is_claude else agent_calibration
    kwargs = {} if is_claude else dict(mcp_tools=TOOLS)
    version = subprocess.check_output([row["model"], "--version"], text=True).strip()
    dump(output / "dispatch.json", dict(**row, sdkImage=SDK, version=version, packet=packet,
        inputs=sha(inputs / "inputs.json"), source=files(work), evaluator=files(TASKS / row["task"]),
        execServer=None if is_claude else sha(binary), tokenPolicy=CALIBRATION.name, limit=CALIBRATION.limit))
    async with controller.controller(work, binary, row["controller"], None if is_claude else manifest,
                                     image=SDK, writable=True, extra_args=options, **kwargs) as session:
        app, container, thread, env, exposed = session
        if is_claude:
            return await claude_author.run(container, packet, output, CALIBRATION, author_session.SECONDS,
                                           discovery=discovery)
        start = asyncio.get_running_loop().time()
        result = await agent_calibration.rpc(app, 5, "turn/start", dict(threadId=thread, environments=env,
            sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
            input=[dict(type="text", text=packet, text_elements=[])]))
        return await author_session.observe(app, thread, result["turn"]["id"], output, start, CALIBRATION)


def run(row, inputs, output, binary):
    """Retain setup failures separately. Only grade the public submission after the controller exits."""
    output.mkdir(parents=True)
    result = dict(**row)
    try:
        if row["controller"] is None:
            result.update(status="unsupported")
            return
        verify(inputs)
        result["inputs"] = sha(inputs / "inputs.json")
        session = asyncio.run(author(row, inputs, output, binary))
        dump(output / "session.json", session)
        work = output / "work"
        result.update(session=session, activity=activity(output / "events.jsonl"))
        if any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in work.rglob("*")):
            result.update(status="invalid-submission")
            return
        original = read_json(output / "dispatch.json")["source"]
        result.update(inspect_source(work, row["task"]))
        if any(not (work / name).is_file() or sha(work / name) != digest
               for name, digest in original.items()):
            result.update(status="invalid-submission")
            return
        if session["stop"] not in ("completed", "wall-budget", "token-budget"):
            result.update(status="controller-error")
            return
        result.update(grade(inputs, row["task"], work / "Solution.cs"))
    except Exception:
        result.update(status="setup")
        raise
    finally:
        dump(output / "result.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=246)
    parser.add_argument("--models", nargs="+", choices=[*MODELS, "gemini", "neon"],
                        default=[*MODELS, "gemini", "neon"])
    parser.add_argument("--run", help="Run this exact scheduled ID in a fresh output directory")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--exec-server", type=Path)
    args = parser.parse_args()
    rows = {row["id"]: row for row in schedule(args.models, args.seed)}
    if not args.run:
        print(json.dumps(list(rows.values()), indent=2))
    else:
        if args.run not in rows or not args.inputs or not args.output:
            parser.error("provide a scheduled ID, --inputs and --output")
        if rows[args.run]["model"] == "codex" and not args.exec_server:
            parser.error("Codex requires --exec-server")
        run(rows[args.run], args.inputs.resolve(), args.output.resolve(),
            args.exec_server.resolve() if args.exec_server else None)
