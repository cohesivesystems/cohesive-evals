"""Check time alignment and prevent assigning a whole parallel batch to its last action."""
import unittest

from activities import measure
from cohesive_evals.harness.budget import USAGE_EVENT


def completed(kind, **fields):
    """Build one synthetic action without participant content."""
    return dict(method="item/completed", params=dict(item=dict(type=kind, **fields)))


def usage(count):
    """Emit a cumulative reading and one request of matching size."""
    last = dict(inputTokens=10, cachedInputTokens=4, outputTokens=2, totalTokens=12)
    total = {key: value * count for key, value in last.items()}
    return dict(method=USAGE_EVENT, params=dict(tokenUsage=dict(total=total, last=last)))


class Activities(unittest.TestCase):
    """Exercise cache separation and fail closed on missing request updates."""

    def test_alignment(self):
        """The first input precedes the tool, and the second request reads its result."""
        rows = measure([completed("mcpToolCall"), usage(1), usage(1), completed("fileChange"), usage(2)])
        self.assertEqual(rows["opening"]["uncached"], 6)
        self.assertEqual(rows["discovery"]["cached"], 4)
        self.assertEqual(rows["discovery"]["uncached"], 6)
        self.assertEqual(rows["edit"]["output"], 2)
        self.assertEqual(rows["edit"]["uncached"], 0)

    def test_parallel(self):
        """SDK and build calls sharing a request are ambiguous."""
        rows = measure([completed("mcpToolCall"), completed("commandExecution", command="dotnet build"), usage(1)])
        self.assertEqual(rows["mixed"]["requests"], 1)

    def test_inspection(self):
        """Combine equivalent database tool calls while distinguishing general SDK discovery."""
        rows = measure([completed("mcpToolCall", tool="database"),
                        completed("commandExecution", command="cohesive database --fixture picking"),
                        usage(1), completed("mcpToolCall", tool="learn"), usage(2)])
        self.assertEqual(rows["inspection"]["uncached"], 6)
        self.assertEqual(rows["discovery"]["output"], 2)

    def test_gap(self):
        """An omitted usage update must not become a large single activity."""
        with self.assertRaises(ValueError):
            measure([usage(1), usage(3)])
