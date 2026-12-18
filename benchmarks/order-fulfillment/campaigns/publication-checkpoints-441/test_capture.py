"""Exercise publication pass retention, controller delivery and pair integrity offline."""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from paired_navigation import inventory, schedule
from passing_source import retain, scan_receipt, source_identity
from cohesive_evals.harness import codex


def action(number, scans=12000, exit_code=0):
    """Construct one representative command completion for replay-free tests."""
    return dict(type="commandExecution", command="/bin/sh -lc publication-test", id=str(number),
                completedAtMs=number, exitCode=exit_code, aggregatedOutput=f"PUBLICATION_TEST passed scans={scans}\n")


class CaptureTests(unittest.TestCase):
    """Check that a later edit or invalid receipt cannot replace the previous source."""

    def setUp(self):
        """Use a private temporary session independent from any model or credentials."""
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.work = self.root / "work"
        (self.work / "bin").mkdir(parents=True)
        (self.work / "bin/output").write_text("artifact")
        self.code = self.work / "Program.cs"
        self.code.write_text("first")

    def test_regression(self):
        """Keep separate snapshots with matching receipt digests, ignoring generated files."""
        retain(self.root, action(1))
        self.code.write_text("second")
        retain(self.root, action(2))
        self.code.write_text("broken")
        retain(self.root, action(3, exit_code=1))
        paths = sorted((self.root / "passes").iterdir())
        self.assertEqual(len(paths), 2)
        for path, expected in zip(paths, ("first", "second"), strict=True):
            self.assertEqual((path / "work/Program.cs").read_text(), expected)
            self.assertFalse((path / "work/bin").exists())
            self.assertEqual(json.loads((path / "receipt.json").read_text())["digest"], source_identity(path / "work"))

    def test_rejection(self):
        """Reject invalid counts, failed commands, template names and ambiguous markers."""
        for invalid in (action(1, 0), action(2, 48001), action(3, exit_code=1),
                        dict(action(4), command="dotnet new cohesive-publication-test"),
                        dict(action(5), aggregatedOutput=action(1)["aggregatedOutput"] * 2)):
            self.assertIsNone(scan_receipt(invalid))
        (self.work / "link").symlink_to(self.code)
        with self.assertRaises(ValueError):
            retain(self.root, action(1))
        self.assertFalse(list((self.root / "passes").iterdir()))

    def test_controller(self):
        """Run the actual observer against synthetic protocol lines without a controller process."""
        async def simulate():
            """Deliver one command and usage update followed by clean completion."""
            stream = asyncio.StreamReader()
            usage = dict(totalTokens=100, cachedInputTokens=0, inputTokens=90, outputTokens=10)
            for method, params in (("item/completed", dict(item=action(1))),
                                   ("thread/tokenUsage/updated", dict(tokenUsage=dict(total=usage, last=usage))),
                                   ("turn/completed", dict(turn=dict(status="completed")))):
                stream.feed_data((json.dumps(dict(method=method, params=params)) + "\n").encode())
            stream.feed_eof()
            return await codex.observe(SimpleNamespace(stdout=stream), "thread", "turn", self.root,
                                       asyncio.get_running_loop().time(), completed=retain)

        self.assertEqual(asyncio.run(simulate())["stop"], "completed")
        self.assertTrue((self.root / "passes/pass-0000/work/Program.cs").exists())

    def test_pairing(self):
        """Only the indexed deployment advertises navigation."""
        rows = list(schedule())
        self.assertEqual(len({row["id"] for row in rows}), 10)
        for a, b in zip(rows[::2], rows[1::2], strict=True):
            self.assertEqual(a["repeat"], b["repeat"])
            self.assertNotEqual(a["condition"], b["condition"])
        self.assertEqual(inventory("indexed"), sorted([*inventory("standard"), "navigate"]))

    def test_audit(self):
        """Reject missing, altered or extra retained trees when reconciling the event stream."""
        from evidence import audit
        events = [dict(method="item/completed", params=dict(item=action(1)))]
        with self.assertRaises(ValueError):
            audit(self.root, events)
        retain(self.root, action(1))
        paths, _ = audit(self.root, events)
        with self.assertRaises(ValueError):
            audit(self.root, [])
        (paths[0] / "work/Program.cs").write_text("altered")
        with self.assertRaises(ValueError):
            audit(self.root, events)

    def test_navigation_pages(self):
        """Count multiple bounded responses and ignore unrelated or partial JSON."""
        from evidence import navigation_pages
        page = dict(snapshot="digest", scope="Host source snapshot", items=[])
        output = "list " + json.dumps(page) + json.dumps(dict(page, items=[1])) + '{"snapshot":'
        item = dict(action(2), command="cohesive navigate --query picking", aggregatedOutput=output)
        self.assertEqual(navigation_pages([item]), dict(cliPages=2, emptyPages=1, firstPageHits=0))
