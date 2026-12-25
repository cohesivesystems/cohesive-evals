"""Test exact packet matching and separate index exposure from implementation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_counts
from index_results import ENTRY, index_exposure
from index_study import HERE, HEADING, annotate, baseline, study


class IndexChecks(unittest.TestCase):
    """Verify the single intended change and reuse the original source and grade checks."""

    def test_inputs(self):
        """Require identical non-project bytes and the original grade and assignment schedule."""
        old = read_json(baseline.HERE / "manifest.json")
        new = read_json(HERE / "manifest.json")
        for folder, doc in ((baseline.HERE, old), (HERE, new)):
            for path, digest in doc["sealed"].items():
                self.assertEqual(sha(folder / path), digest)
        self.assertEqual(new, dict(old, previous=sha(baseline.HERE / "manifest.json"),
                                   sealed=new["sealed"], records=new["records"]))
        for slot, a, b in zip(study.schedule(), old["records"], new["records"], strict=True):
            self.assertTrue(all(b[k] == v for k, v in slot.items()))
            self.assertEqual(a["files"].keys(), b["files"].keys())
            self.assertEqual(b, dict(a, files=b["files"]))
            changed = {k for k in a["files"] if a["files"][k] != b["files"][k]}
            self.assertEqual(changed, {"work/Search.csproj"} if slot["arm"] == "Cohesive" else set())

    def test_exposure(self):
        """A file listing, API mention or heading alone is insufficient to establish entry retrieval."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            project = Path(tmp) / "sample.csproj"
            project.write_text('<Project Sdk="Microsoft.NET.Sdk">\n  <ItemGroup />\n</Project>')
            annotate(project)
            for text, heading, entry in (("Search.csproj IncrementalGroups", False, False),
                                         (HEADING, True, False), (ENTRY, False, True),
                                         (project.read_text(), True, True)):
                item = dict(type="commandExecution", aggregatedOutput=text)
                path.write_text(json.dumps(dict(method="item/completed", params=dict(item=item))))
                flags = index_exposure(path)
                self.assertEqual(flags["indexInOutput"], heading)
                self.assertEqual(flags["entryInOutput"], entry)

    def test_example_below_heading(self):
        """A command returning the SDK example after the index can omit the heading."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            lines = []
            for text in (ENTRY, "stock.CountDistinct(...)", "stock.CountDistinct(...) stock.CountWhere(...)"):
                item = dict(type="commandExecution", aggregatedOutput=text)
                lines.append(json.dumps(dict(method="item/completed", params=dict(item=item))))
            path.write_text("\n".join(lines[:2]))
            self.assertFalse(index_exposure(path)["guideExampleInOutput"])
            path.write_text("\n".join(lines))
            self.assertTrue(index_exposure(path)["entryBeforeExample"])
            edit = json.dumps(dict(method="item/completed", params=dict(item=dict(type="fileChange"))))
            path.write_text("\n".join([lines[0], edit, *lines[1:]]))
            self.assertTrue(index_exposure(path)["entryBeforeEdit"])
            self.assertFalse(index_exposure(path)["exampleBeforeEdit"])
            path.write_text("\n".join(reversed(lines)))
            self.assertFalse(index_exposure(path)["entryBeforeExample"])

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Reuse grade prefixes, source hashes, effort accounting and API-use validation."""
        with patch.object(check_counts, "HERE", HERE):
            check_counts.CountsChecks.test_results(self)


if __name__ == "__main__":
    unittest.main()
