"""Verify Claude isolation and accounting from synthetic streams without a subscription."""
import asyncio
from dataclasses import replace
import io
import json
from types import SimpleNamespace
import unittest

from budget import CALIBRATION, Meter, token_update
from claude_author import MODEL, TOOL, admit, counts, invocation, stream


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

    async def replay(self):
        """Feed complete JSON notifications into the actual controller reader."""
        pipe = asyncio.StreamReader()
        for event in self.events:
            pipe.feed_data((json.dumps(event) + "\n").encode())
        pipe.feed_eof()
        return await stream(SimpleNamespace(stdout=pipe), self.meter, self.log)

    def test_isolation(self):
        """Only the declared model and one connected participant shell can be admitted."""
        argv = invocation("order-author-0123456789ab")
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertIn("--restricted", argv)
        self.assertIn("--strict-mcp-config", argv)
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
