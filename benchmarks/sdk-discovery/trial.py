"""Schedule matched discovery trials and reuse the isolated fulfillment author controllers."""

import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
from dataclasses import replace
import shutil
import subprocess

from benchmark import ARMS, MARKERS, ROOT, TASKS, grade, inspect_source, stage, verify
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness import codex
from cohesive_evals.harness import claude as claude_author
from cohesive_evals.harness.budget import CALIBRATION
from cohesive_evals.harness.sandbox import SDK, files
from cohesive_evals.harness.activity import category
from cohesive_evals.harness.schedule import blocks

MODELS = {"codex": codex.MODEL, "claude": claude_author.MODEL}
TOOLS = "check compare compatibility impact inspect learn lookup references resolve workspace".split()


DEFAULT = ROOT.parents[1] / "experiments/sdk-discovery-v1.json"


def schedule(models, seed, repeats=3, config=None):
    """Validate the discovery design before expanding controller-specific session settings."""
    if config is None:
        config = read_json(DEFAULT)
    if (config["benchmark"], config["domain"]) != ("sdk-discovery", "order-fulfillment"):
        raise ValueError("Unsupported benchmark or domain")
    if set(config["tasks"]) - MARKERS.keys() or set(config["conditions"]) - set(ARMS):
        raise ValueError("Unknown discovery task or condition")
    budget = config["budget"]
    if (budget["accounting"] != CALIBRATION.name or type(budget["tokens"]) is not int
            or budget["tokens"] <= 0 or budget["seconds"] != codex.SECONDS):
        raise ValueError("Expected positive uncached-plus-output budget and 45-minute session")
    for row in blocks(models, config["tasks"], config["conditions"], repeats, seed):
        provider = row["model"]
        spec = config["models"][provider]
        if provider not in MODELS:
            if spec is not None or provider not in ("gemini", "neon"):
                raise ValueError("Unsupported controller")
            yield dict(row, controller=None, effort=None, budget=budget)
            continue
        if spec["model"] != MODELS[provider]:
            raise ValueError("Model does not match the qualified controller")
        effort = spec["effort"]
        if effort is not None and (not isinstance(effort, str) or not effort.strip()):
            raise ValueError("Expected a nonempty effort level or null")
        yield dict(row, controller=spec["model"], effort=effort, budget=budget)


def sidecar(inputs, work, *, workspace=None):
    """Expose the locked package snapshot when present, keeping old sessions reproducible."""
    name = "Cohesive.Adapters.Mcp.Development"
    snapshot = inputs / "packages.json"
    if workspace is not None:
        mounts = ["-v", f"{work}:/work:ro"]
    elif snapshot.exists():
        # Mount only declared inputs. Docker cannot add a file under a read-only parent bind.
        mounts = ["-v", f"{snapshot}:/work/packages.json:ro",
                  "-v", f"{work / 'packages'}:/work/packages:ro",
                  "-v", f"{work / 'packages.lock.json'}:/work/packages.lock.json:ro"]
    else:
        mounts = ["-v", f"{work}:/work:ro"]
    return dict(command=shutil.which("docker"), args=[
        "run", "--rm", "-i", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--user", "1654:1654", "--tmpfs", "/tmp", "-e", "DOTNET_CLI_HOME=/tmp",
        "-v", f"{inputs}/tools/{name}:/server:ro",
        *mounts, SDK, "dotnet", f"/server/{name}.dll", "/work",
        workspace or ("packages.json" if snapshot.exists() else "absent.json")])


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
    policy = replace(CALIBRATION, limit=row["budget"]["tokens"])
    packet = policy.prompt(stage(inputs, work, row["task"], row["arm"]))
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
    controller = claude_author if is_claude else codex
    kwargs = {} if is_claude else dict(pinned_tools=TOOLS)
    version = subprocess.check_output([row["model"], "--version"], text=True).strip()
    dump(output / "dispatch.json", dict(**row, sdkImage=SDK, version=version, packet=packet,
        inputs=sha(inputs / "inputs.json"), source=files(work), evaluator=files(TASKS / row["task"]),
        execServer=None if is_claude else sha(binary), tokenPolicy=policy.name, limit=policy.limit))
    async with controller.controller(work, binary, row["controller"], None if is_claude else manifest,
                                     image=SDK, writable=True, extra_args=options, **kwargs) as session:
        app, container, thread, env, exposed = session
        if is_claude:
            return await claude_author.run(container, packet, output, policy, row["budget"]["seconds"],
                                           discovery=discovery, effort=row["effort"])
        return await codex.run(app, thread, env, packet, output, policy, effort=row["effort"],
                               seconds=row["budget"]["seconds"])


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
    parser.add_argument("--experiment", type=Path, default=DEFAULT)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--models", nargs="+", choices=[*MODELS, "gemini", "neon"])
    parser.add_argument("--run", help="Run this exact scheduled ID in a fresh output directory")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--exec-server", type=Path)
    args = parser.parse_args()
    config = read_json(args.experiment)
    models = args.models or list(config["models"])
    seed = config["seed"] if args.seed is None else args.seed
    rows = {r["id"]: r for r in schedule(models, seed, config["trials"], config)}
    if not args.run:
        print(json.dumps(list(rows.values()), indent=2))
    else:
        if args.run not in rows or not args.inputs or not args.output:
            parser.error("provide a scheduled ID, --inputs and --output")
        if rows[args.run]["model"] == "codex" and not args.exec_server:
            parser.error("Codex requires --exec-server")
        if config.get("inputs") and sha(args.inputs / "inputs.json") != config["inputs"]:
            parser.error("Discovery inputs do not match the selected experiment")
        run(rows[args.run], args.inputs.resolve(), args.output.resolve(),
            args.exec_server.resolve() if args.exec_server else None)
