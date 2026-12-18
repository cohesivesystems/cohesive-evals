"""Test exposure, budget parity and aggregate command attribution using synthetic inputs."""
import unittest

from entry import BUDGET, GUIDE, policy, schedule
from report import sdk_action, usage


class EntryTests(unittest.TestCase):
    def test_only_guide_changes(self):
        """The guide affects instructions once, with identical charging and task text."""
        guided = policy("guided")
        self.assertEqual(policy("standard"), BUDGET)
        self.assertEqual((guided.step, guided.limit), (BUDGET.step, 40000))
        self.assertEqual(guided.prompt("task"), BUDGET.prompt("task") + "\n" + GUIDE.read_text())
        with self.assertRaises(ValueError):
            policy("unknown")

    def test_schedule(self):
        """Each pair has two different exposures and a shared repeat number."""
        order = list(schedule())
        self.assertEqual(len({row["id"] for row in order}), 10)
        for left, right in zip(order[::2], order[1::2], strict=True):
            self.assertEqual(left["repeat"], right["repeat"])
            self.assertEqual({left["condition"], right["condition"]}, {"standard", "guided"})

    def test_mixed_commands(self):
        """Include batched requests once per command and ignore examples inside heredocs."""
        item = dict(type="commandExecution", command="cohesive lookup Foo; cohesive snippet Bar; cat <<END\ncohesive learn test")
        counts = usage([dict(method="item/completed", params=dict(item=item))])
        self.assertEqual((counts["lookup"], counts["snippet"], counts["learn"]), (1, 1, 0))
        self.assertEqual(sdk_action(item), "sdkBatch")

    def test_guidance_and_pagination(self):
        """A repeated intact CLI guide counts once more, truncated JSON and help text do not."""
        from report import duplicate_guidance
        item = dict(type="commandExecution", command="cohesive lookup ElasticPublicationFixture --limit 30",
                    aggregatedOutput='{"items":[],"guidance":"sample"}\n{"items":[')
        event = dict(method="item/completed", params=dict(item=item))
        self.assertEqual(duplicate_guidance([event, event]), 6)
        self.assertEqual(usage([event])["oversizedFixtureLimits"], 1)
