"""Run Gemini with the pinned participant shell, keeping API credentials outside Docker."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

from author_session import SECONDS
from budget import CALIBRATION, Meter, USAGE_EVENT
from cohesive_evals.evidence import dump

MODEL = "gemini-4-neon"
KEY = Path.home() / ".config/cohesive-evals/gemini-api-key"


def api_key():
    """Resolve an explicit Gemini credential without printing or archiving it."""
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key and KEY.is_file():
        if KEY.stat().st_mode & 0o077:
            raise PermissionError(f"Restrict {KEY} to its owner with chmod 600")
        key = KEY.read_text().strip()
    if not key:
        raise RuntimeError(f"Set GEMINI_API_KEY or supply an owner-only key at {KEY}")
    return key


@asynccontextmanager
async def workspace(work, image, mounts):
    """Start the same disconnected participant and bounded MCP shell used by Claude."""
    from agent_calibration import participant_command
    import claude_shell
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    name = "order-author-" + secrets.token_hex(6)
    launch = participant_command(name, work, image, True, mounts)
    subprocess.run([*launch, "sleep", "infinity"], check=True, stdout=subprocess.DEVNULL)
    try:
        server = StdioServerParameters(command=sys.executable, args=["-I", claude_shell.__file__, name])
        async with stdio_client(server) as streams, ClientSession(*streams) as shell:
            await shell.initialize()
            yield shell
    finally:
        subprocess.run(["docker", "stop", "-t", "1", name], check=True, stdout=subprocess.DEVNULL)


def usage(raw):
    """Count thinking and candidate tokens once, rejecting incomplete accounting."""
    values = (raw.prompt_token_count, raw.cached_content_token_count or 0,
              raw.candidates_token_count or 0, raw.thoughts_token_count or 0, raw.total_token_count)
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("Invalid Gemini usage")
    prompt, cached, candidate, thinking, total = values
    if cached > prompt or total != prompt + candidate + thinking:
        raise ValueError("Inconsistent Gemini token breakdown")
    return dict(inputTokens=prompt, cachedInputTokens=cached, outputTokens=candidate + thinking,
                totalTokens=total)


async def execute(shell, call, log):
    """Relay only the participant shell and retain response length without command content."""
    from google.genai import types

    if (call.name != "shell" or not isinstance(call.args, dict)
            or set(call.args) != {"command"} or not isinstance(call.args["command"], str)):
        raise ValueError("Unexpected Gemini tool call")
    response = await shell.call_tool("shell", arguments=call.args)
    if response.isError:
        raise RuntimeError("Participant shell failed")
    output = "\n".join(part.text for part in response.content)
    item = dict(type="commandExecution", outputBytes=len(output.encode()))
    print(json.dumps(dict(method="item/completed", params=dict(item=item))), file=log, flush=True)
    result = types.FunctionResponse(name="shell", id=call.id, response={"output": output})
    return types.Part(function_response=result)


async def run(client, shell, prompt, folder, *, policy=CALIBRATION):
    """Replay signed model parts verbatim and stop before executing any over-budget calls."""
    from google.genai import errors, types

    tool, = (await shell.list_tools()).tools
    if tool.name != "shell":
        raise ValueError("Unexpected participant capability")
    declaration = types.FunctionDeclaration(name=tool.name, description=tool.description,
                                             parameters_json_schema=tool.inputSchema)
    config = types.GenerateContentConfig(tools=[types.Tool(function_declarations=[declaration])],
                                         automatic_function_calling=dict(disable=True))
    history = [types.Content(role="user", parts=[types.Part(text=prompt)])]
    meter = Meter(policy)
    thinking = 0
    version = None
    start = time.monotonic()
    with (folder / "events.jsonl").open("x") as log:
        try:
            async with asyncio.timeout(SECONDS):
                while True:
                    try:
                        reply = await client.models.generate_content(model=MODEL, contents=history, config=config)
                    except errors.APIError as exc:
                        # Archive status only. Provider messages can include sensitive request details.
                        failure = dict(kind="provider", code=exc.code, updates=meter.updates)
                        dump(folder / "failure.json", failure)
                        raise RuntimeError(f"Gemini API error {exc.code} after {meter.updates} replies") from None
                    if not reply.model_version or version and reply.model_version != version:
                        raise ValueError("Missing or changing Gemini version")
                    version = reply.model_version
                    delta = usage(reply.usage_metadata)
                    thinking += reply.usage_metadata.thoughts_token_count or 0
                    totals = {k: (meter.usage or {}).get(k, 0) + v for k, v in delta.items()}
                    event = dict(method=USAGE_EVENT, params=dict(tokenUsage=dict(total=totals, last=delta)))
                    print(json.dumps(event), file=log, flush=True)
                    if meter.update(totals, delta):
                        stop = "token-budget"
                        break
                    candidate, = reply.candidates
                    if candidate.finish_reason != types.FinishReason.STOP or not candidate.content:
                        raise RuntimeError(f"Gemini stopped with {candidate.finish_reason}")
                    calls = [part.function_call for part in candidate.content.parts if part.function_call]
                    if not calls:
                        stop = "completed"
                        break
                    history.append(candidate.content)
                    parts = [await execute(shell, call, log) for call in calls]
                    history.append(types.Content(role="user", parts=parts))
        except TimeoutError:
            if time.monotonic() - start < SECONDS or not meter.usage:
                raise
            stop = "wall-budget"
    dump(folder / "session.json", dict(stop=stop, usage=meter.usage, budget=meter.summary(),
         elapsedSeconds=time.monotonic() - start, version=version, thinking=thinking))
