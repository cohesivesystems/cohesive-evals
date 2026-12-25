"""Exercise the pinned Gemini SDK and benchmark accounting offline with synthetic HTTP replies."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from google import genai
import httpx

from budget import CALIBRATION, GROWTH
from collect import counters
from cohesive_evals.evidence import read_json
from gemini_author import MODEL, run


class GeminiTests(unittest.IsolatedAsyncioTestCase):
    """Use mock transport and a recording shell to test the real SDK request loop."""

    async def asyncSetUp(self):
        """Allocate isolated logs and a shell capability that executes nothing."""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        tool = SimpleNamespace(name="shell", description="Offline shell", inputSchema={"type": "object"})
        self.shell = AsyncMock()
        self.shell.list_tools.return_value = SimpleNamespace(tools=[tool])
        self.shell.call_tool.return_value = SimpleNamespace(isError=False, content=[SimpleNamespace(text="OK")])
        self.bodies = []

    async def simulate(self, replies, *, policy=CALIBRATION):
        """Run a single scripted conversation without provider access."""
        def respond(request):
            """Record serialized requests and deliver consecutive synthetic results."""
            self.assertIn(MODEL, request.url.path)
            self.bodies.append(json.loads(request.content))
            reply = replies.pop(0)
            if isinstance(reply, int):
                return httpx.Response(reply, json={"error": {"code": reply, "message": "private"}})
            return httpx.Response(200, json=reply)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            async with genai.Client(api_key="fake", vertexai=False, http_options=dict(
                    httpx_async_client=http, retry_options=dict(attempts=1))).aio as client:
                await run(client, self.shell, "task", self.folder, policy=policy)

    @staticmethod
    def response(prompt=100, tool=True):
        """Synthesize a signed tool request or a normal stop with separate thinking counts."""
        parts = [dict(functionCall=dict(name="shell", args=dict(command="ls")),
                      thoughtSignature="YWJj")] if tool else [dict(text="done")]
        candidate = dict(content=dict(role="model", parts=parts), finishReason="STOP")
        usage = dict(promptTokenCount=prompt, cachedContentTokenCount=5, candidatesTokenCount=10,
                     thoughtsTokenCount=20, totalTokenCount=prompt + 30)
        return dict(modelVersion=MODEL, candidates=[candidate], usageMetadata=usage)

    async def test_tool_and_accounting(self):
        """Preserve the signature and charge thoughts exactly once across cached turns."""
        await self.simulate([self.response(), self.response(tool=False)])
        history = self.bodies[1]["contents"]
        self.assertEqual(history[1]["parts"][0]["thoughtSignature"], "YWJj")
        self.assertEqual(history[2]["parts"][0]["functionResponse"]["response"]["output"], "OK")
        session = read_json(self.folder / "session.json")
        totals = counters(self.folder, session)
        self.assertEqual((totals["charged"], totals["cached"], totals["output"]), (250, 10, 60))
        self.assertEqual((totals["commands"], totals["shellBytes"]), (1, 2))
        self.assertEqual(session["thinking"], 40)

    async def test_budget(self):
        """Retain the overrun and prevent the tool from executing at the crossing."""
        await self.simulate([self.response(60000)])
        self.shell.call_tool.assert_not_awaited()
        session = read_json(self.folder / "session.json")
        self.assertEqual(session["stop"], "token-budget")
        self.assertEqual(session["budget"]["overrun"], 25)

    async def test_growth_budget(self):
        """Ignore initial prompt size and stop before executing the crossing request."""
        await self.simulate([self.response(60000), self.response(120000)], policy=GROWTH)
        self.shell.call_tool.assert_awaited_once()
        session = read_json(self.folder / "session.json")
        self.assertEqual("token-budget", session["stop"])
        self.assertEqual(60030, session["budget"]["charged"])

    async def test_payment_required(self):
        """A blocked project returns no submission and consumes no author actions."""
        with self.assertRaisesRegex(RuntimeError, "API error 402"):
            await self.simulate([402], policy=GROWTH)
        self.shell.call_tool.assert_not_awaited()
        self.assertEqual(read_json(self.folder / "failure.json"), dict(kind="provider", code=402, updates=0))
        self.assertFalse((self.folder / "session.json").exists())

    async def test_quota(self):
        """A denied request cannot become a participant failure or leak the provider message."""
        with self.assertRaisesRegex(RuntimeError, "API error 429"):
            await self.simulate([429])
        self.assertEqual(read_json(self.folder / "failure.json"), dict(kind="provider", code=429, updates=0))
        self.assertFalse((self.folder / "session.json").exists())

    async def test_missing_accounting(self):
        """Do not guess token totals when the API fields disagree."""
        reply = self.response()
        reply["usageMetadata"]["totalTokenCount"] = 120
        with self.assertRaisesRegex(ValueError, "token breakdown"):
            await self.simulate([reply])
        self.shell.call_tool.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
