"""Run an isolated Codex controller and meter its completed turn events."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
import json
import secrets
import shutil
import subprocess
import tempfile

from .budget import Meter, ORIGINAL, USAGE_EVENT, token_update
from .sandbox import SDK, participant_command

MODEL = "gpt-6.2-sol"
SECONDS = 45 * 60


def read_config(mcp_manifest, participant=None):
    """Disable inherited servers and optionally register only the evaluator-owned semantic sidecar."""
    inventory = json.loads(subprocess.check_output(["codex", "mcp", "list", "--json"], text=True))
    values = {}
    for server in inventory:
        key, value = ("command", "/usr/bin/false") if server["transport"]["type"] == "stdio" else ("url", "http://127.0.0.1:1")
        values[server["name"]] = {key: value, "enabled": False}
    if mcp_manifest:
        server = json.loads(mcp_manifest.read_text())["mcpServers"]["cohesive"]
        # Only evaluator-generated manifests can opt in to the offline participant's loopback.
        if "container:__participant__" in server.get("args", []):
            if not participant or not participant.startswith("order-author-"):
                raise ValueError("Missing isolated author container")
            server["args"] = ["container:" + participant if arg == "container:__participant__" else arg
                              for arg in server["args"]]
        values["cohesive"] = dict(server, command=shutil.which("docker"), cwd=tempfile.gettempdir(), enabled=True)
    return [arg for name, settings in values.items() for key, value in settings.items()
            for arg in ("-c", f"mcp_servers.{name}.{key}={json.dumps(value)}")]


async def rpc(app, serial, method, params, *, jsonrpc=False, notify=None):
    """Request one action and consume startup notifications until its matched response arrives."""
    request = dict(id=serial, method=method, params=params)
    if jsonrpc:
        request["jsonrpc"] = "2.0"
    app.stdin.write((json.dumps(request) + "\n").encode())
    await app.stdin.drain()
    while line := await asyncio.wait_for(app.stdout.readline(), 60):
        response = json.loads(line)
        if response.get("id") == serial:
            if "error" in response:
                raise RuntimeError(f"{method}: {response['error']}")
            return response["result"]
        if notify is not None:
            notify(response)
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
        launch = participant_command(container, work, image, writable, [*extra_args, "-v", f"{binary}:/tools/exec-server:ro"])
        subprocess.run([*launch,
                        "/tools/exec-server", "--listen", "ws://127.0.0.1:8765", "--ws-auth", "capability-token",
                        "--ws-token-sha256", hashlib.sha256(token.encode()).hexdigest()], check=True, stdout=subprocess.DEVNULL)
        stack.callback(subprocess.run, ["docker", "stop", container], check=True, stdout=subprocess.DEVNULL)
        listener = await asyncio.start_server(lambda r, w: socket_bridge(container, r, w), "127.0.0.1", 0)
        stack.callback(listener.close)
        app = await asyncio.create_subprocess_exec("codex", "app-server", "--stdio", "--disable", "apps",
            "--disable", "plugins", "--disable", "remote_plugin", "--enable", "skip_host_skill_discovery",
            "--disable", "multi_agent", "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0",
            *read_config(mcp, container), cwd=tempfile.gettempdir(), limit=16777216, stdin=-1, stdout=-1)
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


async def observe(app, thread, turn, output, start, policy=ORIGINAL, *, seconds=SECONDS,
                  completed=None, repair=None, params=None):
    """Meter a thread through an optional verification handoff using one deadline and one ledger."""
    meter = Meter(policy)
    reason = None
    phase = None
    recheck = repair.changed if callable(getattr(type(repair), "changed", None)) else None
    with (output / "events.jsonl").open("x") as log:
        def account(event):
            """Capture notifications even if they arrive before the interrupt acknowledgement."""
            method = event.get("method")
            if method in ("item/completed", USAGE_EVENT, "turn/completed", "error"):
                log.write(json.dumps(event) + "\n")
                log.flush()
            if completed is not None and method == "item/completed":
                completed(output, event["params"]["item"])
            update = token_update(event)
            if update is not None:
                meter.update(*update)

        async def pause():
            """Wait for both interrupt acknowledgement and turn completion before copying files."""
            finished = False

            def drain(event):
                """Handle either notification ordering without swallowing a usage update."""
                nonlocal finished
                account(event)
                if event.get("method") == "turn/completed" and event["params"]["turn"]["id"] == turn:
                    finished = True

            await rpc(app, 98, "turn/interrupt", dict(threadId=thread, turnId=turn), notify=drain)
            while not finished:
                raw = await asyncio.wait_for(app.stdout.readline(), 60)
                if not raw:
                    raise RuntimeError("Controller exited before verification")
                drain(json.loads(raw))

        active = True
        try:
            async with asyncio.timeout_at(start + seconds):
                while raw := await app.stdout.readline():
                    event = json.loads(raw)
                    account(event)
                    method = event.get("method")
                    if meter.crossing is not None:
                        reason = "token-budget"
                        break
                    if method == "turn/completed":
                        reason = event["params"]["turn"]["status"]
                        active = False
                    boundary = method == USAGE_EVENT and meter.charged >= policy.limit * 4 // 5
                    initial = phase is None and (boundary or reason == "completed")
                    # Recheck once, on the first completed edit. A budget-interrupted edit
                    # without a completion event still gets the independent final replay.
                    correction = (phase is not None and recheck is not None
                                  and "recheck" not in phase and method in ("item/completed", "turn/completed")
                                  and recheck(output, event))
                    if repair and (initial or correction) and meter.usage:
                        if active:
                            await pause()
                            active = False
                        if meter.crossing is not None:
                            reason = "token-budget"
                            break
                        remaining = policy.limit - meter.charged
                        message, evidence = await repair(output, remaining)
                        entry = dict(evidence, charged=meter.charged, remaining=remaining,
                                     seconds=round(asyncio.get_running_loop().time() - start, 3))
                        entry["continued"] = message is not None
                        if initial:
                            phase = entry
                        else:
                            phase["recheck"] = entry
                        if message is None:
                            reason = "completed"
                            break
                        next_input = [dict(type="text", text=message, text_elements=[])]
                        result = await rpc(app, 6 if initial else 7, "turn/start", dict(params, input=next_input), notify=account)
                        turn = result["turn"]["id"]
                        active = True
                        reason = None
                    elif reason is not None:
                        break
                else:
                    raise RuntimeError("Controller exited during authoring")
        except TimeoutError:
            reason = "wall-budget"
        if active and reason in ("token-budget", "wall-budget"):
            await rpc(app, 99, "turn/interrupt", dict(threadId=thread, turnId=turn))
    if reason == "completed" and meter.usage is None:
        raise ValueError("Completed author turn without usage")
    result = dict(stop=reason, usage=meter.usage, budget=meter.summary() if meter.usage else None,
                  elapsedSeconds=round(asyncio.get_running_loop().time()-start, 3))
    if repair:
        result["verification"] = phase
    return result


async def run(app, thread, env, packet, output, policy, *, effort=None, seconds=SECONDS, completed=None, repair=None):
    """Start a bounded author turn, inheriting model effort only when it was left unspecified."""
    start = asyncio.get_running_loop().time()
    params = dict(threadId=thread, environments=env,
                  sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
                  input=[dict(type="text", text=packet, text_elements=[])])
    if effort is not None:
        params["effort"] = effort
    result = await rpc(app, 5, "turn/start", params)
    return await observe(app, thread, result["turn"]["id"], output, start, policy, seconds=seconds, completed=completed,
                         repair=repair, params=params)
