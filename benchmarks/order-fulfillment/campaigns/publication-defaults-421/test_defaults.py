"""Check campaign invariants and discovery counters without model requests."""
import unittest
from defaults import clarify, schedule, tools
from features import count


class DefaultTests(unittest.TestCase):
    """Exercise prompt matching, per-pair exposure and evidence rules."""

    def test_pairs(self):
        """Every pair must vary discovery only and use distinct workspaces."""
        order = list(schedule())
        self.assertEqual(len({r["id"] for r in order}), 10)
        for left, right in zip(order[::2], order[1::2], strict=True):
            self.assertEqual(left["repeat"], right["repeat"])
            self.assertEqual({left["condition"], right["condition"]}, {"previous", "improved"})
        self.assertEqual(sorted([*tools("previous"), "cloning"]), tools("improved"))

    def test_contract(self):
        """Reject missing or duplicated anchors and preserve the surrounding packet."""
        anchor = "A version is an opaque string."
        self.assertIn("printable ASCII", clarify(anchor))
        for invalid in ("", anchor * 2):
            with self.assertRaises(ValueError):
                clarify(invalid)

    def test_requests(self):
        """A template hint in tool output differs from an author command."""
        items = [dict(type="commandExecution", command="cohesive cloning; cohesive lookup T --detailed true",
                      aggregatedOutput="dotnet new cohesive-publication-test"),
                 dict(type="mcpToolCall", tool="cloning"),
                 dict(type="commandExecution", command="cat <<EOF\ncohesive cloning")]
        events = [dict(method="item/completed", params=dict(item=i)) for i in items]
        self.assertEqual(count(events), dict(cloningCli=1, cloningMcp=1, detailed=1, templateHint=True,
                                             templateCreated=False, testRestoreError=False))

    def test_transient_failure(self):
        """Record a restore failure even when the author later repairs the project."""
        item = dict(type="commandExecution", command="dotnet build tests/Foo",
                    aggregatedOutput="/work/tests/Foo/Foo.csproj : error NU1101: missing Microsoft.Extensions.X")
        self.assertTrue(count([dict(method="item/completed", params=dict(item=item))])["testRestoreError"])


if __name__ == "__main__":
    unittest.main()
