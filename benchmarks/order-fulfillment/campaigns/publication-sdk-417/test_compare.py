"""Exercise schedule and feature attribution locally, without model requests."""
import unittest

from adoption import calls, compare
from report import usage


class ComparisonTests(unittest.TestCase):
    def test_paired_schedule(self):
        """Each repeat contains one previous and one improved deployment."""
        order = list(compare.schedule())
        self.assertEqual(len({r["id"] for r in order}), 10)
        for a, b in zip(order[::2], order[1::2], strict=True):
            self.assertEqual(a["repeat"], b["repeat"])
            self.assertEqual({a["condition"], b["condition"]}, {"previous", "improved"})

    def test_cli_and_mcp(self):
        """Avoid double counting batch commands as ordinary lookup or help as template use."""
        commands = [dict(type="commandExecution", command="cohesive lookup-many A,B; cohesive lookup C",
                         aggregatedOutput='{"symbols":[]}'),
                    dict(type="mcpToolCall", tool="lookup_many", status="completed", result={"symbols":[]}),
                    dict(type="commandExecution", command="dotnet new cohesive-publication-test --help")]
        events = [dict(method="item/completed", params=dict(item=i)) for i in commands]
        self.assertEqual(calls(events), dict(compactCli=1, compactMcp=1, compactResponses=2, templateCommands=0))
        self.assertEqual(usage(events)["lookup"], 1)
