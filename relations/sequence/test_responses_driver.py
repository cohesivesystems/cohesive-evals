"""Check the model protocol, tool boundary and termination rules without contacting OpenAI."""

from io import BytesIO
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from cohesive_evals.errors import AdapterError
from .responses_driver import MAX_TOOL_OUTPUT_BYTES, OpenAITransport, Profile, execute, run_turns


PROFILE = Profile("scripted-exact-model", "low", 60, 10, 3, 64)


def response(*items, model=PROFILE.model, tokens=10, status="completed", reason=None):
    """Create one Responses-shaped fixture with explicit model and token metadata."""
    return {"id": "scripted", "model": model, "usage": {"output_tokens": tokens},
            "status": status, "incomplete_details": {"reason": reason} if reason else None, "output": list(items)}


def shell(command, call_id="shell-1"):
    """Create a strict shell function call without invoking a shell."""
    return {"type": "function_call", "name": "shell", "call_id": call_id,
            "arguments": json.dumps({"command": command})}


class DriverTests(unittest.TestCase):
    """Exercise sensitive protocol behavior against a bounded fake shell."""

    def test_stateless_tool_round_trip(self):
        """Reuse returned reasoning and tool IDs. Clip tool output sent to the model."""
        reasoning = {"type": "reasoning", "encrypted_content": "opaque-fixture"}
        call = shell("false")
        final = {"type": "message", "role": "assistant", "content": []}
        requests = []

        def transport(payload, timeout):
            """Copy each payload before the controller mutates conversation context."""
            requests.append(json.loads(json.dumps(payload)))
            return response(reasoning, call) if len(requests) == 1 else response(final)

        with TemporaryDirectory() as directory:
            log = Path(directory) / "tool.log"
            log.write_bytes(b"x" * (MAX_TOOL_OUTPUT_BYTES + 1))
            session = Mock()
            session.command.return_value = (7, log)
            events = []
            self.assertEqual("finished", run_turns(session, PROFILE, transport, "Task", events))
        session.command.assert_called_once_with("tool-001", "/bin/sh", "-c", "false", timeout=10, allow_failure=True)
        self.assertFalse(requests[0]["store"])
        self.assertFalse(requests[0]["parallel_tool_calls"])
        self.assertEqual([{"role": "user", "content": "Task"}], requests[0]["input"])
        self.assertEqual([reasoning, call], requests[1]["input"][1:3])
        tool_output = requests[1]["input"][3]
        self.assertEqual(("function_call_output", "shell-1"), (tool_output["type"], tool_output["call_id"]))
        self.assertEqual({"exitCode": 7, "outputTail": "x" * MAX_TOOL_OUTPUT_BYTES, "truncated": True},
                         json.loads(tool_output["output"]))
        self.assertEqual(54, requests[1]["max_output_tokens"])
        self.assertEqual(7, events[0]["tool"]["exitCode"])

    def test_fallback_never_runs_the_tool(self):
        """Reject a reported model change before executing the returned shell call."""
        session = Mock()
        transport = Mock(return_value=response(shell("whoami"), model="wrong-model"))
        with self.assertRaisesRegex(AdapterError, "differs from the pinned model"):
            run_turns(session, PROFILE, transport, "Task", [])
        session.command.assert_not_called()

    def test_budget_exhaustion_never_runs_the_tool(self):
        """Keep max-output exhaustion distinct from model completion and shell failure."""
        session = Mock()
        transport = Mock(return_value=response(shell("whoami"), status="incomplete",
                                               tokens=PROFILE.outputTokens, reason="max_output_tokens"))
        self.assertEqual("outputTokenLimit", run_turns(session, PROFILE, transport, "Task", []))
        session.command.assert_not_called()

    def test_unauthorized_tool_name_never_runs_the_tool(self):
        """Reject unexpected tools without falling back to a host command."""
        session = Mock()
        call = shell("whoami")
        call["name"] = "host_shell"
        with self.assertRaisesRegex(AdapterError, "Invalid shell arguments"):
            run_turns(session, PROFILE, Mock(return_value=response(call)), "Task", [])
        session.command.assert_not_called()

    def test_openai_request_shape(self):
        """Pin the host endpoint and send credentials in the request header alone."""
        transport = OpenAITransport("test-key")
        transport._opener = Mock()
        transport._opener.open.return_value = BytesIO(b'{"model":"scripted-exact-model"}')
        self.assertEqual({"model": PROFILE.model}, transport({"model": PROFILE.model}, 12))
        request = transport._opener.open.call_args.args[0]
        self.assertEqual("https://api.openai.com/v1/responses", request.full_url)
        self.assertEqual("Bearer test-key", request.get_header("Authorization"))
        self.assertEqual({"model": PROFILE.model}, json.loads(request.data))
        self.assertEqual(12, transport._opener.open.call_args.kwargs["timeout"])

    def test_workspace_start_after_batch_deadline_makes_no_request(self):
        """Expire a trial whose workspace became ready after the scheduled start cutoff."""
        with TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "workspace").mkdir()
            (output / "task.md").write_text("Fixture task.")
            session = Mock(output=output, settings={"condition": "conventional"})
            transport = Mock()
            before = datetime.now(timezone.utc) - timedelta(seconds=1)
            with patch("relations.sequence.responses_driver.open_workspace", return_value=nullcontext(session)):
                code = execute(output / "prepared", output, PROFILE, transport, replay=True, start_before=before)
            self.assertEqual(2, code)
            record = json.loads((output / "agent.json").read_text())
            self.assertEqual(("invalid", "batchWindow"), (record["status"], record["termination"]))
            transport.assert_not_called()
