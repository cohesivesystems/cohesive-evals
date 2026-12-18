"""Check extraction and parity classification without loading private packages."""
import unittest
from unittest.mock import patch

from replay import compare, members, requests


class ReplayTests(unittest.TestCase):
    def test_symbols_only(self):
        """Ignore shell content and flags while accepting CLI and MCP lookup names."""
        items = [dict(type="commandExecution", command="cohesive lookup A.B --offset 6; cohesive lookup C"),
                 dict(type="mcpToolCall", tool="lookup", arguments=dict(symbol="D"))]
        events = [dict(method="item/completed", params=dict(item=item)) for item in items]
        self.assertEqual(list(requests(events)), ["A.B", "C", "D"])

    def test_overload_multiplicity(self):
        """A repeated entry cannot disappear even when two display strings coincide."""
        source = dict(package="P", version="1", namespace="N", optional=False)
        member = dict(source, signature="f()")
        self.assertEqual(members([member, member]), members([dict(source, signatures=["f()", "f()"])]))
        self.assertNotEqual(members([member]), members([dict(member, optional=True)]))

    @patch("replay.call")
    def test_missing_symbol_guidance(self, call):
        """Missing symbols can still carry guidance and disagreements must stop the audit."""
        page = dict(symbol="Missing", total=0, nextOffset=None, groups=[], guidanceIndex=0)
        batch = dict(symbols=[page], guidance=["guide"])
        single = dict(total=0, nextOffset=None, items=[], guidance="other")
        call.side_effect = [(batch, 50), (single, 70)]
        with self.assertRaises(ValueError):
            compare(None, None, None, ["Missing"])
