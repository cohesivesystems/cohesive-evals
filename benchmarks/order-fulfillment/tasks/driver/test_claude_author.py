"""Verify Claude isolation and accounting from synthetic streams without a subscription."""
import asyncio
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from author_typescript import audit_events
from cohesive_evals.harness.activity import category
from cohesive_evals.harness.budget import CALIBRATION, Meter, token_update
from cohesive_evals.harness.claude import MODEL, TOOL, admit, counts, invocation, stream


class ClaudeTests(unittest.IsolatedAsyncioTestCase):
    """Guard against extra capabilities, accidental content logging and double-counting."""

    def setUp(self):
        """Construct one successful response with a cache write, a cache hit and one tool call."""
        self.init = dict(type="system", subtype="init", model=MODEL, tools=[TOOL],
                         mcp_servers=[dict(name="participant", status="connected")])
        usage = dict(input_tokens=10, cache_creation_input_tokens=50, cache_read_input_tokens=700, output_tokens=2)
        message = dict(model=MODEL, usage=usage)
        self.events = [
            self.init,
            dict(type="stream_event", event=dict(type="message_start", message=message)),
            dict(type="assistant", message=dict(message, content="private")),
            dict(type="stream_event", event=dict(type="message_delta", usage=dict(output_tokens=5))),
            dict(type="stream_event", event=dict(type="message_stop")),
            dict(type="user", tool_use_result=dict(structuredContent=dict(result="Exit 1\nprivate"))),
            dict(type="result", is_error=False, usage=dict(usage, output_tokens=5), modelUsage={MODEL: {}}),
        ]
        self.log = io.StringIO()
        self.meter = Meter(CALIBRATION)

    async def replay(self, discovery=None):
        """Feed complete JSON notifications into the actual controller reader."""
        pipe = asyncio.StreamReader()
        for event in self.events:
            pipe.feed_data((json.dumps(event) + "\n").encode())
        pipe.feed_eof()
        return await stream(SimpleNamespace(stdout=pipe), self.meter, self.log, discovery)

    async def test_opt_in_catalog(self):
        """Permit exactly the expected MCP names and record catalog calls without payloads."""
        discovery = dict(server=dict(command="docker", args=["run"]), tools=["learn"])
        self.init["tools"].append("mcp__cohesive__learn")
        self.init["mcp_servers"].append(dict(name="cohesive", status="connected"))
        with self.assertRaises(RuntimeError):
            admit(self.init)
        self.events.insert(5, dict(type="assistant", message=dict(content=[
            dict(type="tool_use", id="sdk", name="mcp__cohesive__learn", input=dict(query="private"))])))
        self.events.insert(6, dict(type="user", message=dict(content=[dict(type="tool_result", tool_use_id="sdk")]),
                                   tool_use_result=dict(structuredContent=dict(content="private"))))
        await self.replay(discovery)
        self.assertIn("mcpToolCall", self.log.getvalue())
        self.assertNotIn("private", self.log.getvalue())

    def test_isolation(self):
        """Only the declared model and one connected participant shell can be admitted."""
        argv = invocation("order-author-0123456789ab")
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertIn("--restricted", argv)
        self.assertIn("--strict-mcp-config", argv)
        bounded = invocation("order-author-0123456789ab", bounded=True)
        self.assertNotIn("--bounded", " ".join(argv))
        settings = json.loads(bounded[bounded.index("--mcp-config") + 1])
        self.assertEqual(settings["mcpServers"]["participant"]["args"][-1], "--bounded")
        for change in [dict(tools=[TOOL, "Bash"]), dict(mcp_servers=[]), dict(model="other")]:
            with self.assertRaises(RuntimeError):
                admit(dict(self.init, **change))

    async def test_accounting(self):
        """A streamed assistant copy adds no charge and only reads are free."""
        self.assertEqual(await self.replay(), "completed")
        self.assertEqual(self.meter.charged, 65)
        self.assertNotIn("private", self.log.getvalue())
        usage, command = map(json.loads, self.log.getvalue().splitlines())
        self.assertEqual(token_update(usage)[0], counts(self.events[-1]["usage"]))
        self.assertEqual(command["params"]["item"]["exitCode"], 1)

    async def test_cutoff(self):
        """Stop at the first completed message crossing the budget."""
        self.meter = Meter(replace(CALIBRATION, limit=64))
        self.assertEqual(await self.replay(), "token-budget")
        self.assertEqual(self.meter.summary()["overrun"], 1)
        self.assertEqual(len(self.log.getvalue().splitlines()), 1)

    async def test_mismatch(self):
        """A final total that cannot be reconciled invalidates the session."""
        self.events[-1]["usage"]["output_tokens"] += 1
        with self.assertRaises(ValueError):
            await self.replay()

    async def test_provider_failure(self):
        """Provider errors must never produce a gradeable completion."""
        self.events[-1]["is_error"] = True
        with self.assertRaises(RuntimeError):
            await self.replay()

    async def test_limit(self):
        """Report a provider reset without persisting private text or misgrading a failed turn."""
        self.events.insert(-1, dict(type="rate_limit_event", rate_limit_info=dict(status="rejected", resetsAt=456)))
        self.events[-1].update(is_error=True, subtype="success", result="private")
        with self.assertRaisesRegex(RuntimeError, "provider limit .*456") as caught:
            await self.replay()
        self.assertNotIn("private", str(caught.exception) + self.log.getvalue())

    async def test_denied_tool(self):
        """Keep permission failures distinct from provider limits and participant outcomes."""
        self.events[-1]["permission_denials"] = ["private"]
        with self.assertRaisesRegex(RuntimeError, "tool permission denied"):
            await self.replay()

    async def test_parallel_tool_labels(self):
        """Join interleaved tool responses by ID without storing input, output or identifiers."""
        self.events[2]["message"]["content"] = [
            dict(type="tool_use", name=TOOL, id="private-a", input=dict(command="cat docs/private")),
            dict(type="tool_use", name=TOOL, id="private-b", input=dict(command="dotnet build private")),
        ]
        self.events[5:6] = [
            dict(type="user", message=dict(content=[dict(type="tool_result", tool_use_id=key)]),
                 tool_use_result=dict(structuredContent=dict(result="Exit 0\nπprivate")))
            for key in ("private-b", "private-a")
        ]
        self.assertEqual(await self.replay(), "completed")
        self.assertNotIn("private", self.log.getvalue())
        commands = [json.loads(line)["params"]["item"] for line in self.log.getvalue().splitlines()[1:]]
        self.assertEqual([(i["category"], i["outputBytes"]) for i in commands], [("build", 9), ("sdk", 9)])


class ShellActivityTests(unittest.TestCase):
    """Check shared command classification and the frozen publication boundary."""

    def test_categories(self):
        """Keep ambiguous calls separate and ignore program text following a heredoc marker."""
        self.assertEqual(category("cat DURABLE-EXAMPLE/Program.cs"), "example")
        self.assertEqual(category("cat > file <<EOF\ndotnet build"), "edit")
        self.assertEqual(category("dotnet build && dotnet test"), "mixed")
        self.assertEqual(category("dotnet run --project tests"), "run")
        self.assertEqual(category(None), "unknown")

    def test_archive(self):
        """Retain only the approved scalar metrics from either controller, even on failed calls."""
        items = [dict(command="cat docs/private", aggregatedOutput="πprivate"),
                 dict(category="sdk", outputBytes=9), dict(command="ls private")]
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "raw", Path(tmp) / "audit"
            events = [dict(method="item/completed", params=dict(item=dict(type="commandExecution",
                      exitCode=1, status="completed", **item))) for item in items]
            source.write_text("".join(json.dumps(e) + "\n" for e in events))
            audit_events(source, target)
            self.assertNotIn("private", target.read_text())
            commands = [json.loads(line)["params"]["item"] for line in target.read_text().splitlines()]
            self.assertEqual(commands[0], commands[1])
            self.assertIsNone(commands[2]["outputBytes"])
            items[1]["category"] = "private"
            source.write_text(json.dumps(dict(method="item/completed",
                              params=dict(item=dict(type="commandExecution", **items[1])))))
            with self.assertRaises(ValueError):
                audit_events(source, Path(tmp) / "invalid")
