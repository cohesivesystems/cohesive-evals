"""Test live inspection classification and rejection of inconsistent parity evidence."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "publication-inspection-384"))
from compare_activity import revised
from performance_tools import costs


class PerformanceTests(unittest.IsolatedAsyncioTestCase):
    """Keep benchmark grading independent from participant-supplied metrics."""

    def test_tool_classification(self):
        """Keep planner calls separate from both database probes and runtime state."""
        self.assertEqual("performance", revised(dict(type="mcpToolCall", tool="performance")))
        for command, expected in (
            ("cohesive performance --relation picking_stock", "performance"),
            ("cohesive publication; cohesive performance --relation picking_stock", "mixed"),
            ("cohesive database; cohesive performance --relation picking_line", "mixed"),
        ):
            self.assertEqual(expected, revised(dict(type="commandExecution", command=command)))

    async def test_changed_stats(self):
        """An unexpected scan during EXPLAIN invalidates the qualification."""
        async def compare(serial, name, **args):
            """Simulate a table scan while requesting the plan."""
            plan = "column" in args
            return dict(genericPlan=[{}] if plan else None, indexes=[{}], sequentialScans=int(plan))

        with self.assertRaisesRegex(ValueError, "sequentialScans"):
            await costs(compare)
