"""Run a pinned Claude Code participant using only the offline Docker shell."""
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

from .sandbox import participant_command
from .budget import Meter, USAGE_EVENT
from .activity import category, measure

MODEL = "claude-sonnet-5-5"
VERSION = "2.1.346 (Claude Code)"
TOOL = "mcp__participant__shell"


def invocation(container, *, bounded=False, discovery=None, effort=None):
    """Disable inherited tools, commands and settings and explicitly admit the participant shell."""
    server = dict(command=shutil.which("uv"), args=[
        "run", "--offline", "--no-project", "--python", "python3.13", "--with", "mcp==1.30.0",
        "python", "-I", str(Path(__file__).with_name("claude_shell.py").resolve()), container])
    if bounded:
        server["args"].append("--bounded")
    servers = dict(participant=server)
    allowed = [TOOL]
    if discovery:
        servers["cohesive"] = discovery["server"]
        allowed.extend("mcp__cohesive__" + tool for tool in discovery["tools"])
    config = json.dumps(dict(mcpServers=servers))
    if effort is not None and effort not in ("low", "medium", "high", "xhigh", "max"):
        raise ValueError("Invalid Claude effort")
    effort_args = [] if effort is None else ["--effort", effort]
    return ["claude", "-p", "--restricted", "--tools", "", "--strict-mcp-config", "--mcp-config", config,
            "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
            "--model", MODEL, *effort_args, "--allowedTools", *allowed, "--output-format", "stream-json", "--verbose",
            "--include-partial-messages"]


@asynccontextmanager
async def controller(work, binary, model, mcp, *, writable, extra_args, image):
    """Keep Claude credentials on the host and mount only the staged work in Docker."""
    if mcp or model != MODEL:
        raise ValueError("Only shell-only Claude sessions are supported")
    name = "order-author-" + secrets.token_hex(6)
    launch = participant_command(name, work, image, writable, extra_args)
    subprocess.run([*launch, "sleep", "infinity"], check=True, stdout=subprocess.DEVNULL)
    try:
        yield None, name, None, None, {"participant": ["shell"]}
    finally:
        subprocess.run(["docker", "stop", "-t", "1", name], check=True, stdout=subprocess.DEVNULL)


def counts(raw):
    """Count cache creation as new input and only cache reads as already cached."""
    fresh, writes, reads, output = (raw[k] for k in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    if any(type(n) is not int or n < 0 for n in (fresh, writes, reads, output)):
        raise ValueError("Invalid Claude usage")
    inputs = fresh + writes + reads
    return dict(inputTokens=inputs, cachedInputTokens=reads, cacheWriteInputTokens=writes,
                outputTokens=output, totalTokens=inputs + output)


def admit(event, discovery=None):
    """Reject unexpected host tools, servers or model selection before accepting a trial."""
    servers = [(s["name"], s["status"]) for s in event["mcp_servers"]]
    expected = [TOOL]
    connections = [("participant", "connected")]
    if discovery:
        expected.extend("mcp__cohesive__" + tool for tool in discovery["tools"])
        connections.append(("cohesive", "connected"))
    if (sorted(event["tools"]) != sorted(expected) or sorted(servers) != sorted(connections)
            or event["model"] != MODEL):
        raise RuntimeError("Unexpected Claude capabilities or model")


async def stream(process, meter, log, discovery=None):
    """Meter each completed API response once, excluding streamed text and private content."""
    ready = False
    pending = None
    calls = 0
    labels = {}
    sdk_calls = {}
    reset = None
    limited = False
    async for line in process.stdout:
        item = json.loads(line)
        kind = item["type"]
        if kind == "system" and item.get("subtype") == "init":
            admit(item, discovery)
            ready = True
        elif kind == "rate_limit_event":
            info = item.get("rate_limit_info") or {}
            if info.get("status") == "rejected":
                limited = True
                if isinstance(info.get("resetsAt"), int):
                    reset = info["resetsAt"]
        elif kind == "assistant":
            limited = limited or item.get("error") == "rate_limit"
            for block in item["message"].get("content", []):
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == TOOL:
                    labels[block["id"]] = category(block["input"].get("command"))
                elif discovery and isinstance(block, dict) and block.get("type") == "tool_use":
                    name = block["name"].removeprefix("mcp__cohesive__")
                    if name not in discovery["tools"]:
                        raise RuntimeError("Unexpected SDK call")
                    sdk_calls[block["id"]] = name
        elif kind == "stream_event":
            event = item["event"]
            if event["type"] == "message_start":
                if not ready or pending is not None or event["message"]["model"] != MODEL:
                    raise RuntimeError("Unexpected Claude message start")
                pending = event["message"]["usage"].copy()
            elif event["type"] == "message_delta":
                pending.update(event["usage"])
            elif event["type"] == "message_stop":
                delta = counts(pending)
                pending = None
                total = {k: (meter.usage or {}).get(k, 0) + v for k, v in delta.items()}
                crossed = meter.update(total, delta)
                log.write(json.dumps(dict(method=USAGE_EVENT, params=dict(tokenUsage=dict(
                    total=total, last=delta)))) + "\n")
                if crossed:
                    return "token-budget"
        elif kind == "user" and "tool_use_result" in item:
            result = item["tool_use_result"]
            # Parallel tools may return out of order. Never infer identity from proximity.
            ids = [block["tool_use_id"] for block in item.get("message", {}).get("content", [])
                   if isinstance(block, dict) and block.get("type") == "tool_result"]
            if len(ids) == 1 and ids[0] in sdk_calls:
                tool = sdk_calls.pop(ids[0])
                log.write(json.dumps(dict(method="item/completed", params=dict(item=dict(
                    type="mcpToolCall", server="cohesive", tool=tool)))) + "\n")
                continue
            if not isinstance(result, dict) or "structuredContent" not in result:
                raise RuntimeError("Claude shell transport failed")
            header, _, output = result["structuredContent"]["result"].partition("\n")
            code = int(header.removeprefix("Exit "))
            label = labels.pop(ids[0], "unknown") if len(ids) == 1 else "unknown"
            calls += 1
            log.write(json.dumps(dict(method="item/completed", params=dict(item=dict(
                type="commandExecution", exitCode=code, status="completed", **measure(label, output))))) + "\n")
        elif kind == "result":
            # Never include raw provider messages, tool arguments or model text in diagnostics.
            if item["is_error"]:
                if limited:
                    raise RuntimeError(f"Claude provider limit (reset epoch {reset})")
                raise RuntimeError("Claude provider failure")
            if item.get("permission_denials"):
                raise RuntimeError("Claude tool permission denied")
            if not calls:
                raise RuntimeError("Claude returned without using the participant shell")
            if pending or list(item["modelUsage"]) != [MODEL] or counts(item["usage"]) != meter.usage:
                raise ValueError("Claude final usage or model differs from stream")
            return "completed"
    raise RuntimeError("Claude exited without a result")


async def run(container, packet, output, policy, seconds, *, bounded=False, discovery=None, effort=None):
    """Bound one nonpersistent turn and persist only usage and command outcomes."""
    meter = Meter(policy)
    clock = asyncio.get_running_loop().time
    start = clock()
    with tempfile.TemporaryDirectory() as tmp, (output / "events.jsonl").open("x", buffering=1) as log:
        process = await asyncio.create_subprocess_exec(
            *invocation(container, bounded=bounded, discovery=discovery, effort=effort), "--", packet, cwd=tmp, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, limit=16777216)
        try:
            async with asyncio.timeout_at(start + seconds):
                stop = await stream(process, meter, log, discovery)
        except TimeoutError:
            stop = "wall-budget"
        finally:
            if process.returncode is None:
                process.kill()
            await process.communicate()
        log.write(json.dumps(dict(method="turn/completed", params=dict(turn=dict(status=stop)))) + "\n")
    return dict(stop=stop, usage=meter.usage, budget=meter.summary(), elapsedSeconds=round(clock()-start, 3))
