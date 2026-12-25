"""Check pairing and activity counters without private inputs."""
import unittest

from evidence399 import inspection
from paired import schedule


class PairedTests(unittest.TestCase):
    def test_pairs(self):
        """Both configurations share a repeat and have separate archived submissions."""
        order = list(schedule())
        self.assertEqual(len({item["id"] for item in order}), 10)
        for a, b in zip(order[::2], order[1::2], strict=True):
            self.assertEqual(a["repeat"], b["repeat"])
            self.assertEqual({a["condition"], b["condition"]}, {"inventory", "overview"})

    def test_inspection(self):
        """Count batched commands and distinguish a returned overview from a help request."""
        action = dict(type="commandExecution", command="cohesive database --help; cohesive database")
        event = dict(method="item/completed", params=dict(item=action))
        self.assertEqual(inspection([event]), dict(cliDatabase=2, cliHelp=1, mcpDatabase=0, overviewObserved=False))
        action["aggregatedOutput"] = '{"detail":{"fixture":"picking","rows":[]}}'
        self.assertTrue(inspection([event])["overviewObserved"])
