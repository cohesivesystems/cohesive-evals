"""Route one Responses API coding session through an offline Load Search workspace."""

from dataclasses import asdict, dataclass
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run
from relations.runner.run import audit, manifest
from .campaign import copy_candidate
from .qualify import ROOT
from .sandbox import open_workspace


INSTRUCTIONS = (
    "Implement the requested change in the existing C# repository at /workspace. "
    "Use the shell tool to read or modify files and run the visible tests. "
    "The workspace has an offline dependency cache. Finish with a brief summary of changes and checks."
)
SHELL = {
    "type": "function", "name": "shell", "strict": True,
    "description": "Run one POSIX shell command in the isolated repository. Returns exit status and command output.",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                   "required": ["command"], "additionalProperties": False},
}
MAX_COMMAND_CHARS = 16_384
MAX_TOOL_OUTPUT_BYTES = 12_288


@dataclass(frozen=True)
class Profile:
    """Explicit, condition-independent model settings and local budgets."""

    model: str
    effort: str
    wallSeconds: int
    commandSeconds: int
    turns: int
    outputTokens: int

    def __post_init__(self):
        """Reject ambiguous or ineffective budget settings before launch."""
        if not isinstance(self.model, str) or not self.model.strip() or not isinstance(self.effort, str) or not self.effort:
            raise ValueError("model and effort must be specified")
        limits = (self.wallSeconds, self.commandSeconds, self.turns, self.outputTokens)
        if any(type(limit) is not int or limit < 1 for limit in limits) or self.outputTokens < 16:
            raise ValueError("budgets must be positive integers and outputTokens must be at least 16")


class NoRedirect(HTTPRedirectHandler):
    """Keep authorized requests on the single pinned API endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Reject redirects so authentication cannot follow a changed endpoint."""
        return None


class OpenAITransport:
    """Use the official Responses endpoint from the evaluator host."""

    def __init__(self, api_key):
        """Keep authentication out of child processes, persisted requests and tool data."""
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required on the evaluator host")
        self._api_key = api_key
        self._opener = build_opener(NoRedirect())

    def __call__(self, payload, timeout):
        """Return a JSON response. Classify network/API errors without logging headers or bodies."""
        request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                          headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"})
        try:
            with self._opener.open(request, timeout=timeout) as response:
                body = response.read(8 * 1024 * 1024 + 1)
        except HTTPError as error:
            raise AdapterError("infrastructure", f"Responses API returned HTTP {error.code}") from error
        except (URLError, OSError, TimeoutError) as error:
            raise AdapterError("infrastructure", f"Responses API transport failed: {type(error).__name__}") from error
        if len(body) > 8 * 1024 * 1024:
            raise AdapterError("protocol", "Responses API response exceeded the size limit")
        try:
            return json.loads(body)
        except ValueError as error:
            raise AdapterError("protocol", "Responses API response was not JSON") from error


class ReplayTransport:
    """Deliver recorded Responses-shaped turns without an API request."""

    def __init__(self, responses):
        """Own a finite sequence and reject unexpected extra turns."""
        self._responses = iter(responses)

    def __call__(self, payload, timeout):
        """Return the next scripted turn for tool loop qualification."""
        try:
            return next(self._responses)
        except StopIteration as error:
            raise AdapterError("protocol", "Scripted client ran out of responses") from error


def tool_return(session, call, index, seconds):
    """Execute one validated shell command inside the running container."""
    try:
        arguments = json.loads(call["arguments"])
        command = arguments["command"]
        if (call["name"] != "shell" or set(arguments) != {"command"} or not isinstance(command, str)
                or not command or len(command) > MAX_COMMAND_CHARS or "\0" in command
                or not isinstance(call["call_id"], str) or not call["call_id"]):
            raise ValueError("invalid shell call")
    except (ValueError, KeyError, TypeError) as error:
        raise AdapterError("protocol", "Invalid shell arguments") from error
    status, log = session.command(f"tool-{index:03}", "/bin/sh", "-c", command,
                                  timeout=seconds, allow_failure=True)
    size = log.stat().st_size
    with log.open("rb") as stream:
        stream.seek(max(0, size - MAX_TOOL_OUTPUT_BYTES))
        tail = stream.read().decode("utf-8", errors="replace")
    output = {"exitCode": status, "outputTail": tail, "truncated": size > MAX_TOOL_OUTPUT_BYTES}
    return {"type": "function_call_output", "call_id": call["call_id"], "output": json.dumps(output)}, {
        "command": command, "exitCode": status, "log": log.name, "truncated": output["truncated"],
    }


def run_turns(session, profile, transport, task, events):
    """Run a fresh stateless tool conversation within the profile's budgets."""
    end = monotonic() + profile.wallSeconds
    context = [{"role": "user", "content": task}]
    remaining_tokens = profile.outputTokens
    seen_calls = set()
    for index in range(1, profile.turns + 1):
        seconds = end - monotonic()
        if seconds <= 0:
            return "wallLimit"
        if remaining_tokens < 16:
            return "outputTokenLimit"
        payload = {
            "model": profile.model, "reasoning": {"effort": profile.effort}, "instructions": INSTRUCTIONS,
            "input": context, "tools": [SHELL], "parallel_tool_calls": False, "store": False,
            "include": ["reasoning.encrypted_content"], "max_output_tokens": remaining_tokens,
            "service_tier": "default",
        }
        answer = transport(payload, seconds)
        if not isinstance(answer, dict) or not isinstance(answer.get("output"), list):
            raise AdapterError("protocol", "Missing Responses output items")
        served = answer.get("model")
        usage = answer.get("usage")
        event = {"turn": index, "responseId": answer.get("id"), "servedModel": served,
                 "serviceTier": answer.get("service_tier"), "usage": usage, "status": answer.get("status")}
        events.append(event)
        if served != profile.model:
            raise AdapterError("protocol", "Reported model differs from the pinned model")
        tokens = usage.get("output_tokens") if isinstance(usage, dict) else None
        if type(tokens) is not int or not 0 <= tokens <= remaining_tokens:
            raise AdapterError("protocol", "Missing or inconsistent output-token usage")
        remaining_tokens -= tokens
        incomplete = answer.get("incomplete_details") or {}
        if (answer.get("status") == "incomplete" and isinstance(incomplete, dict)
                and incomplete.get("reason") == "max_output_tokens"):
            return "outputTokenLimit"
        if answer.get("status") != "completed":
            raise AdapterError("protocol", "Responses service did not complete the requested turn")
        if monotonic() >= end:
            return "wallLimit"
        items = answer["output"]
        if any(not isinstance(item, dict) or item.get("type") not in {"reasoning", "message", "function_call"} for item in items):
            raise AdapterError("protocol", "Unexpected output item outside the shell-only tool protocol")
        calls = [item for item in items if item["type"] == "function_call"]
        if not calls:
            event["messages"] = [item for item in items if item["type"] == "message"]
            if not event["messages"]:
                raise AdapterError("protocol", "Completed response had no tool call or message")
            return "finished"
        if len(calls) != 1 or not isinstance(calls[0].get("call_id"), str) or calls[0]["call_id"] in seen_calls:
            raise AdapterError("protocol", "Shell tool calls must be sequential and unique")
        seen_calls.add(calls[0]["call_id"])
        context.extend(items)
        seconds = end - monotonic()
        if seconds <= 0:
            return "wallLimit"
        try:
            tool_output, event["tool"] = tool_return(session, calls[0], index, min(profile.commandSeconds, seconds))
        except AdapterError as error:
            if isinstance(error.__cause__, subprocess.TimeoutExpired):
                event["tool"] = {"status": "timedOut", "log": f"tool-{index:03}.log"}
                return "wallLimit" if monotonic() >= end else "commandLimit"
            raise
        context.append(tool_output)
    return "turnLimit"


def execute(prepared, output, profile, transport, *, replay, start_before=None):
    """Preserve tool and timing evidence outside the workspace, then audit the submitted source."""
    with open_workspace(prepared, output) as session:
        record = {"profile": asdict(profile), "workspace": session.settings, "mode": "replay" if replay else "live",
                  "instructions": INSTRUCTIONS, "events": [], "status": "valid"}
        copy_candidate(session.output / "workspace", session.output / "source-before")
        started = monotonic()
        launch_time = datetime.now(timezone.utc)
        record["startedAt"] = launch_time.isoformat()
        try:
            if start_before is not None and launch_time >= start_before:
                record.update(status="invalid", termination="batchWindow")
            else:
                task = (session.output / "task.md").read_text()
                record["termination"] = run_turns(session, profile, transport, task, record["events"])
        except AdapterError as error:
            record.update(status="invalid", termination=error.category, detail=str(error))
        record["elapsedSeconds"] = monotonic() - started
    try:
        source = session.output / "source-after"
        copy_candidate(session.output / "workspace", source)
        config = json.loads((ROOT / "relations/runner/config.v0.1.json").read_text())
        record["sourceAfter"] = manifest(source)
        record["patchSha256"] = retain_patch(session.output)
        if not audit(source, config, session.settings["condition"], False, session.output / "post-workspace-audit.log"):
            record.update(status="invalid", termination="workspaceAudit")
    except (OSError, ValueError, AdapterError) as error:
        record.update(status="invalid", termination="workspaceAudit", detail=str(error))
    dump(session.output / "agent.json", record)
    return 0 if record["status"] == "valid" else 2


def retain_patch(output):
    """Capture a binary-safe diff independent of agent-controlled Git history."""
    patch = output / "submission.patch"
    with patch.open("wb") as stream:
        try:
            run("git", "diff", "--no-index", "--binary", "--no-ext-diff", "--no-textconv",
                "--", "source-before", "source-after", cwd=output, stdout=stream)
        except AdapterError as error:
            if not isinstance(error.__cause__, subprocess.CalledProcessError) or error.__cause__.returncode != 1:
                raise
    return sha(patch)


def main():
    """Replay a scripted model transcript while live admission remains pending."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--replay", required=True, type=Path, help="JSON array of scripted Responses API turns")
    args = parser.parse_args()
    profile = Profile(**json.loads(args.profile.read_text()))
    responses = json.loads(args.replay.read_text())
    if not isinstance(responses, list):
        parser.error("scripted responses must be a JSON array")
    raise SystemExit(execute(args.prepared, args.output, profile, ReplayTransport(responses), replay=True))


if __name__ == "__main__":
    main()
