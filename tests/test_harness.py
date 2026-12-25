"""Verify effort forwarding and balanced trial orders without launching model sessions."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from cohesive_evals.harness import claude, codex
from cohesive_evals.harness.budget import CALIBRATION
from cohesive_evals.harness.schedule import blocks


class HarnessTests(IsolatedAsyncioTestCase):
    """Test reusable provider boundaries separately from any application fixture."""

    async def test_codex_effort(self):
        """Default dispatch leaves effort absent and an override reaches turn/start."""
        for effort in (None, "high"):
            start = AsyncMock(return_value={"turn": {"id": "t"}})
            with patch.object(codex, "rpc", start), patch.object(codex, "observe", AsyncMock()):
                await codex.run(None, "thread", [], "packet", None, CALIBRATION, effort=effort)
            params = start.await_args.args[-1]
            self.assertEqual(params.get("effort"), effort)
            self.assertEqual("effort" in params, effort is not None)

    def test_claude_effort(self):
        """Explicit effort is a distinct CLI argument on supported sessions only."""
        self.assertNotIn("--effort", claude.invocation("container"))
        argv = claude.invocation("container", effort="high")
        self.assertEqual(argv[argv.index("--effort") + 1], "high")
        with self.assertRaises(ValueError):
            claude.invocation("container", effort="unrecognized")

    def test_invalid_design(self):
        """Reject repeated trial identifiers and an empty schedule."""
        for models, count in [(["a", "a"], 1), (["a"], 0), ([], 1)]:
            with self.assertRaises(ValueError):
                list(blocks(models, ["a"], ["b"], count, 1))
