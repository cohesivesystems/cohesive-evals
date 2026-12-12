"""Admit a real model's shell or semantic calls on a disposable read-only participant workspace."""
import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

from participant import SDK

SHELL = "Use one shell call to print pwd, uname -s and dotnet --version in that order. Make no changes."
SEMANTICS = ("Use the Cohesive semantic tools to find and inspect the order shipping transition. "
             "Report its identifier and one guard you actually observed. Make no changes.")


def read_config(mcp_manifest):
    """Disable inherited servers and optionally register only the evaluator-owned semantic sidecar."""
    inventory = json.loads(subprocess.check_output(["codex", "mcp", "list", "--json"], text=True))
    values = {}
    for server in inventory:
        key, value = ("command", "/usr/bin/false") if server["transport"]["type"] == "stdio" else ("url", "http://127.0.0.1:1")
        values[server["name"]] = {key: value, "enabled": False}
    if mcp_manifest:
        server = json.loads(mcp_manifest.read_text())["mcpServers"]["cohesive"]
        values["cohesive"] = dict(server, command=shutil.which("docker"), cwd=tempfile.gettempdir(), enabled=True)
    return [arg for name, settings in values.items() for key, value in settings.items()
            for arg in ("-c", f"mcp_servers.{name}.{key}={json.dumps(value)}")]


async def rpc(app, serial, method, params):
    """Request one action and consume startup notifications until its matched response arrives."""
    app.stdin.write((json.dumps(dict(id=serial, method=method, params=params)) + "\n").encode())
    await app.stdin.drain()
    while line := await asyncio.wait_for(app.stdout.readline(), 60):
        response = json.loads(line)
        if response.get("id") == serial:
            if "error" in response:
                raise RuntimeError(f"{method}: {response['error']}")
            return response["result"]
    raise RuntimeError(f"Controller exited during {method}")


async def terminate(proc):
    """End one owned subprocess even when its remote inference session is retrying."""
    if proc.returncode is None:
        proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), 5)
    except TimeoutError:
        proc.kill()
        await proc.wait()


async def socket_bridge(container, reader, writer):
    """Forward one authenticated websocket into container loopback through Docker's stdin channel."""
    command = ('exec 3<>/dev/tcp/127.0.0.1/8765; cat <&3 & pid=$!; cat >&3; '
               'kill "$pid" 2>/dev/null || true')
    proc = await asyncio.create_subprocess_exec("docker", "exec", "-i", container, "bash", "-c", command,
                                                stdin=-1, stdout=-1)

    async def pump(source, target):
        """Copy bytes to EOF with backpressure, then close this stream direction."""
        while data := await source.read(65536):
            target.write(data)
            await target.drain()
        target.close()

    try:
        await asyncio.gather(pump(reader, proc.stdin), pump(proc.stdout, writer))
    finally:
        writer.close()
        await terminate(proc)


def expected_inventory(mcp, sdk_lookup=False, pinned_tools=None):
    """Use the exact precommitted inventory, retaining the older optional sdk tool for unpinned runs."""
    if not mcp:
        return {}
    if pinned_tools is not None:
        if sdk_lookup or not pinned_tools or pinned_tools != sorted(set(pinned_tools)):
            raise ValueError("Expected one sorted, unique MCP inventory")
        return {"cohesive": pinned_tools}
    tools = ["check", "compare", "compatibility", "impact", "inspect", "learn", "references", "resolve", "workspace"]
    return {"cohesive": sorted([*tools, "sdk"]) if sdk_lookup else tools}


@asynccontextmanager
async def controller(work, binary, model, mcp, *, writable=False, extra_args=(), image=SDK, sdk_lookup=False,
                     pinned_tools=None):
    """Yield a capability-checked controller bound exclusively to the participant container."""
    container = "order-author-" + secrets.token_hex(6)
    token = secrets.token_urlsafe(32)
    async with AsyncExitStack() as stack:
        subprocess.run(["docker", "run", "--rm", "-d", "--name", container, "--network", "none", "--read-only",
                        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1654:1654",
                        "--pids-limit", "256", "--memory", "3g", "--cpus", "2",
                        "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
                        *extra_args, "-v", f"{binary}:/tools/exec-server:ro", "-v", f"{work}:/work:{'rw' if writable else 'ro'}", "-w", "/work", image,
                        "/tools/exec-server", "--listen", "ws://127.0.0.1:8765", "--ws-auth", "capability-token",
                        "--ws-token-sha256", hashlib.sha256(token.encode()).hexdigest()], check=True, stdout=subprocess.DEVNULL)
        stack.callback(subprocess.run, ["docker", "stop", container], check=True, stdout=subprocess.DEVNULL)
        listener = await asyncio.start_server(lambda r, w: socket_bridge(container, r, w), "127.0.0.1", 0)
        stack.callback(listener.close)
        app = await asyncio.create_subprocess_exec("codex", "app-server", "--stdio", "--disable", "apps",
            "--disable", "plugins", "--disable", "remote_plugin", "--enable", "skip_host_skill_discovery",
            "--disable", "multi_agent", "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0",
            *read_config(mcp), cwd=tempfile.gettempdir(), limit=16777216, stdin=-1, stdout=-1)
        stack.push_async_callback(terminate, app)
        await rpc(app, 1, "initialize", dict(clientInfo=dict(name="order-calibration", version="1"),
                                             capabilities=dict(experimentalApi=True)))
        app.stdin.write(b'{"method":"initialized"}\n')
        await rpc(app, 2, "environment/add", dict(environmentId="participant", authBearerToken=token,
            execServerUrl=f"ws://127.0.0.1:{listener.sockets[0].getsockname()[1]}", connectTimeoutMs=7000))
        env = [dict(environmentId="participant", cwd="/work", runtimeWorkspaceRoots=["/work"])]
        thread = (await rpc(app, 3, "thread/start", dict(environments=env, cwd="/work", model=model,
            runtimeWorkspaceRoots=["/work"], ephemeral=True, approvalPolicy="never", sandbox="workspace-write",
            selectedCapabilityRoots=[])))["thread"]["id"]
        status = await rpc(app, 4, "mcpServerStatus/list", dict(threadId=thread, limit=100))
        exposed = {s["name"]: sorted(s["tools"]) for s in status["data"]
                   if s["tools"] or s.get("resources") or s.get("resourceTemplates")}
        expected = expected_inventory(bool(mcp), sdk_lookup, pinned_tools)
        if exposed != expected or status.get("nextCursor"):
            raise RuntimeError("Controller capability inventory did not match the arm")
        yield app, container, thread, env, exposed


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
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--mcp", type=Path)
    args = parser.parse_args()
    result = asyncio.run(calibrate(args.workspace.resolve(), args.exec_server.resolve(), args.model, args.mcp))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
