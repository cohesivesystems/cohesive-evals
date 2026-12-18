"""Check recorded verdicts, projection sources and observed page boundaries."""
import unittest

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import IMAGE
from prepare import SDK
from probe import HERE, ROOT, TARGET


class Evidence(unittest.TestCase):
    """Detect changed inputs, missing cases and accidental weakening of the control."""

    @classmethod
    def setUpClass(cls):
        """Read the checked-in report without a database or a local SDK."""
        cls.report = read_json(HERE / "report.json")
        cls.data = cls.report["conditions"]
        (cls.reference, cls.defect, cls.enriched, cls.dropped,
         cls.incremental, cls.oneowner, cls.fanout, cls.shortpage) = cls.data["cases"]

    def test_inputs(self):
        """Bind the archive revision, harness, grader and application to this record."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.report["postgresImage"], IMAGE)
        self.assertEqual(self.data["build"]["sdk"], SDK)
        self.assertEqual(self.data["builder"], sha(ROOT.parents[2] / "cohesive_evals/lean_rust.py"))
        for name, digest in self.data["inputs"].items():
            self.assertEqual(sha(ROOT / name), digest, name)
        self.assertEqual(self.reference["model"], sha(HERE / "Stage1.lean"))
        self.assertEqual(self.enriched["model"], sha(HERE / "Search.lean"))
        self.assertEqual(self.enriched["bridge"], sha(HERE / "Bridge.cs"))
        self.assertNotEqual(self.enriched["bridge"], self.dropped["bridge"])
        for field in ("program", "artifact", "model"):
            self.assertEqual(self.enriched[field], self.dropped[field])
            self.assertEqual(self.enriched[field], self.incremental[field])
            self.assertEqual(self.incremental[field], self.oneowner[field])
            self.assertEqual(self.incremental[field], self.fanout[field])
            self.assertEqual(self.fanout[field], self.shortpage[field])
        self.assertEqual(self.incremental["bridge"], self.fanout["bridge"])
        self.assertNotEqual(self.fanout["bridge"], self.shortpage["bridge"])
        self.assertEqual(self.enriched["bridge"], self.incremental["bridge"])
        self.assertNotEqual(self.incremental["bridge"], self.oneowner["bridge"])
        self.assertEqual(self.reference["program"], self.defect["program"])
        self.assertNotEqual(self.reference["artifact"], self.defect["artifact"])

    def test_verdicts(self):
        """Require the named failure on the mutation and all reference obligations."""
        self.assertEqual(self.reference["condition"], "reference")
        self.assertEqual(self.defect["condition"], "truncated")
        self.assertEqual(self.reference["checks"], {f"MV-0{i}": "passed" for i in range(1, 4)})
        self.assertEqual(self.enriched["condition"], "enriched")
        self.assertEqual(self.dropped["condition"], "dropped")
        self.assertEqual(self.enriched["checks"], {f"MV-0{i}": "passed" for i in range(1, 6)})
        self.assertEqual(self.incremental["condition"], "incremental")
        self.assertEqual(self.oneowner["condition"], "oneowner")
        passed = {f"MV-0{i}": "passed" for i in range(1, 9)}
        self.assertEqual(self.incremental["checks"], passed)
        self.assertEqual(self.oneowner["checks"], {**passed, TARGET[3]["id"]: "unexpected root refresh"})
        self.assertEqual(self.fanout["condition"], "fanout")
        self.assertEqual(self.shortpage["condition"], "shortpage")
        passed = {f"MV-{i:02}": "passed" for i in range(1, 12)}
        self.assertEqual(self.fanout["checks"], passed)
        self.assertEqual(self.shortpage["checks"], {
            **passed, TARGET[4]["id"]: "unexpected root refresh", "MV-11": "unexpected root refresh"
        })
        self.assertEqual(self.data["targets"], [TARGET[i]["id"] for i in (1, 2, 3, 4)])
        self.assertEqual(self.defect["checks"][TARGET[1]["id"]], "persisted document A")
        self.assertEqual(self.dropped["checks"][TARGET[2]["id"]], "document Q differs from source projection")

    def test_pages(self):
        """Reconstruct the stage-one fixture schedule and the overflow checkpoint."""
        expected = [(2, 0), (2, 7), (1, 3), (1, 7), (2, 6), (2, 7), (5, 5), (5, 7), (2, 7)]
        *builds, overflow = self.reference["pages"]
        for (size, count), build in zip(expected, builds, strict=True):
            batches = [min(size, count - start) for start in range(0, count, size)]
            self.assertEqual(build["limits"], [size] * (len(batches) + 1))
            self.assertEqual(build["batches"], batches)
            self.assertEqual(build["stopReads"], len(batches))
        self.assertEqual(overflow, {"overflowCursor": "B9"})
        self.assertTrue(all(not build["facilities"] for build in builds))

    def test_directory_batches(self):
        """Reconstruct every distinct Facility request independently of the SDK."""
        pages = self.enriched["pages"]
        self.assertEqual(pages[9], {"overflowCursor": "B9"})
        expected = [(2, 0), (2, 7), (1, 3), (1, 7), (2, 6), (2, 7), (5, 5), (5, 7),
                    (2, 7), (2, 7), (5, 7), (1, 7)]
        # A references shared repeatedly and east once. Q has a dangling key. Z has no Stops.
        owners = [{"shared", "east"}, {"shared"}, {"shared"}, {"shared"}, {"shared"}, {"late"}, set()]
        for (size, count), page in zip(expected, pages[:9] + pages[10:], strict=True):
            batches = [owners[start:min(start + size, count)] for start in range(0, count, size)]
            self.assertEqual(page["limits"], [size] * (len(batches) + 1))
            self.assertEqual(page["batches"], list(map(len, batches)))
            self.assertEqual(page["stopReads"], len(batches))
            keys = [sorted(set.union(*batch)) for batch in batches]
            self.assertEqual(page["facilities"], [group for group in keys if group])

    def test_deliveries(self):
        """Check server-observed point keys, owners and lookup sets across all deliveries."""
        pages = self.incremental["pages"]
        self.assertEqual(pages[:13], self.enriched["pages"])
        self.assertEqual(len(pages), 33)  # 13 earlier observations, 3 builds, 14 changes, 3 rebuilds
        changes = [p for p in pages if "refresh" in p]
        expected = [
            ("new", []), ("new", []), ("new", ["east"]), ("new", []), ("new", []),
            ("Z", ["east"]), ("Z", ["shared"]), ("Z Q", ["late", "shared"]),
            ("Q", ["shared"]), ("Q", []),
        ] + [("B9", ["shared"])] * 4
        for i, (page, (keys, facilities)) in enumerate(zip(changes, expected, strict=True)):
            batches = [[key] for key in keys.split()]
            # The deleted Load and the stale Stop both point at a missing root.
            owners = [] if i in (3, 4) else batches
            self.assertEqual(page, dict(refresh=batches, owners=owners, commits=1,
                                        facilities=[facilities] if facilities else []))
        mutant = [p for p in self.oneowner["pages"] if "refresh" in p]
        self.assertEqual(mutant[7]["refresh"], [["Q"]])
        self.assertEqual(mutant[:7], changes[:7])
        self.assertEqual(mutant[8:], changes[10:])

    def test_reverse_pages(self):
        """Reconstruct owner batches, cursors and directory requests including cold restart."""
        pages = self.fanout["pages"]
        self.assertEqual(pages[:33], self.incremental["pages"])
        self.assertEqual(len(pages), 51)
        reverse = [page for page in pages if "reverse" in page]
        shared = ["east", "shared"]
        # Repeated references to shared within A should still select A once.
        expected = [
            ("shared", ["A", "B9", "D", "F", "K"], [shared, ["shared"], ["shared"]]),
            *[("late", ["Q"], [["late"]])] * 3,
            ("shared", ["A", "D", "F"], [shared, ["shared"]]),
            ("east", ["A", "Z"], [shared]),
            ("unused", [], []),
        ]
        # The last two changes run in new scorer processes after the cold read.
        expected.extend(expected[-2:])
        for page, (key, owners, requests) in zip(reverse, expected, strict=True):
            batches = [owners[i:i + 2] for i in range(0, len(owners), 2)]
            cursors = [""] + [batch[-1] for batch in batches]
            self.assertEqual(page, dict(reverse=[key], limits=[2] * len(cursors), cursors=cursors,
                                        refresh=batches, owners=batches, facilities=requests, commits=1))

    def test_storage_control(self):
        """Check exactly which dependencies the private storage fault removed."""
        pages = self.shortpage["pages"]
        self.assertEqual([p["truncated"] for p in pages if "truncated" in p], [["D", "F", "K"], ["F"]])
        shared = [p for p in pages if p.get("reverse") == ["shared"]]
        self.assertEqual([p["refresh"] for p in shared], [[["A", "B9"]], [["A", "D"]]])
