"""Check recorded verdicts, projection sources and observed page boundaries."""
import hashlib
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
         cls.incremental, cls.oneowner, cls.fanout, cls.shortpage,
         cls.recovery, cls.premature, cls.carriers, cls.ignored) = cls.data["cases"]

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
        # The staged cases may only rebind the SDK dependency table.
        suite = (ROOT / "scorer/Cases.cs").read_bytes().replace(
            b"cohesive_root_dependencies", b"cohesive_paged_dependencies")
        for case in self.data["cases"]:
            self.assertEqual(case["program"], self.reference["program"])
            self.assertEqual(case["suite"], hashlib.sha256(suite).hexdigest())
        self.assertEqual(self.carriers["model"], sha(HERE / "Carriers.lean"))
        self.assertNotEqual(self.carriers["artifact"], self.recovery["artifact"])
        for field in ("model", "artifact"):
            self.assertEqual(self.carriers[field], self.ignored[field])
        for case in self.data["cases"][2:10]:
            for field in ("model", "artifact"):
                self.assertEqual(case[field], self.enriched[field])
        for positive, negative in zip(self.data["cases"][2::2], self.data["cases"][3::2], strict=True):
            self.assertEqual(positive["bridge"], self.enriched["bridge"])
            self.assertNotEqual(positive["bridge"], negative["bridge"])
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
        self.assertEqual(self.recovery["condition"], "recovery")
        self.assertEqual(self.premature["condition"], "premature")
        passed = {f"MV-{i:02}": "passed" for i in range(1, 15)}
        self.assertEqual(self.recovery["checks"], passed)
        self.assertEqual(self.premature["checks"], {
            **passed, TARGET[5]["id"]: "incorrect resume cursor", "MV-13": "incorrect resume cursor"
        })
        self.assertEqual(self.carriers["condition"], "carriers")
        self.assertEqual(self.ignored["condition"], "ignored")
        passed = {f"MV-{i:02}": "passed" for i in range(1, 16)}
        self.assertEqual(self.carriers["checks"], passed)
        self.assertEqual(self.ignored["checks"], {**passed, TARGET[6]["id"]: "unexpected root refresh"})
        self.assertEqual(self.data["targets"], [TARGET[i]["id"] for i in range(1, 7)])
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

    def test_recovery(self):
        """Verify staged and visible generations, actual resume batches and retired dependencies."""
        pages = self.recovery["pages"]
        self.assertEqual(pages[:51], self.fanout["pages"])
        self.assertEqual(len(pages), 69)
        roots = ["A", "B9", "D", "F", "K", "Q", "Z"]
        edges = ["A/east", "A/shared", "B9/shared", "D/shared", "F/shared", "K/shared", "Q/late"]
        events = [p for p in pages if "outcome" in p]
        self.assertEqual([p["outcome"] for p in events], ["build", "published", "build", "published", "apply"])
        initial, first, replacement, second, retry = [p["generations"] for p in events]
        self.assertEqual([len(p["generations"]) for p in events], [1, 1, 2, 1, 1])
        for failed, published in ((initial, first), (replacement, second)):
            candidate = failed[-1]
            self.assertEqual(candidate, dict(id=candidate["id"], cursor="B9", roots=roots[:2], edges=edges[:3]))
            self.assertEqual(published[0]["id"], candidate["id"])
            self.assertIsNone(published[0]["cursor"])
        self.assertNotEqual(replacement[0]["id"], replacement[1]["id"])
        # The live predecessor and the failed move retain their complete original projection.
        for live in (first[0], replacement[0], retry[0]):
            self.assertEqual(live, dict(id=live["id"], cursor=None, roots=roots, edges=edges))
        self.assertEqual(second[0]["roots"], [key for key in roots if key != "K"])
        self.assertEqual(second[0]["edges"], [edge for edge in edges if edge != "K/shared"])
        self.assertEqual([p for p in pages if "resume" in p], [
            dict(resume="B9", acquired=[["D", "F"], ["K", "Q"], ["Z"]]),
            dict(resume="B9", acquired=[["D", "F"], ["Q", "Z"]]),
        ])
        self.assertEqual([p["refresh"] for p in pages[51:] if "refresh" in p], [
            [["A", "B9"], ["D", "F"], ["K"]], [["A", "B9"], ["D", "F"]],
            [["B9", "F"]], [["A", "F"]], [["A", "D"], ["F", "K"]],
        ])

    def test_premature_cursor(self):
        """The injected cursor must advance past the surviving page in both failed builds."""
        pages = self.premature["pages"]
        self.assertFalse(any("resume" in p for p in pages))
        staged = [p["generations"][-1] for p in pages if p.get("outcome") == "build"]
        self.assertEqual(len(staged), 2)
        for generation in staged:
            self.assertEqual(generation["cursor"], "F")
            self.assertEqual(generation["roots"], ["A", "B9"])
            self.assertEqual(generation["edges"], ["A/east", "A/shared", "B9/shared"])

    def test_carrier_dependencies(self):
        """Check the durable edges in each interrupted, resumed and rolled-back generation."""
        events = [p for p in self.carriers["pages"] if "outcome" in p]
        self.assertEqual([p["outcome"] for p in events], ["build", "published", "build", "published", "apply"])
        initial = ["A/shared", "B9/shared", "D/shared", "F/shared", "K/shared", "Q/late"]
        # The replacement omits K and clears A's reference. Z never has a Carrier.
        replacement = ["B9/shared", "D/shared", "F/shared", "Q/late"]
        self.assertEqual([[g["carriers"] for g in p["generations"]] for p in events], [
            [initial[:2]], [initial], [initial, replacement[:1]], [replacement], [initial],
        ])

    def check_prior_deliveries(self, earlier):
        """Remove only Carrier observations and recover the entire stage-five trace."""
        replay = []
        for original in earlier:
            if "carrierBatches" in original:
                self.assertIn(original["reverseInput"], (None, "facilities"))
                continue
            page = original.copy()
            if "generations" in page:
                page["generations"] = [
                    {k: v for k, v in g.items() if k != "carriers"} for g in page["generations"]
                ]
            replay.append(page)
        self.assertEqual(replay, self.recovery["pages"])

    def test_carrier_pages(self):
        """Reconstruct MV-15 from server binds independently of the Lean relation."""
        pages = self.carriers["pages"]
        original = [["A", "B9"], ["D", "F"], ["K"]]
        remaining = [["A", "B9"], ["F", "K"]]
        build = (None, None, [["A", "B9"], ["D", "F"], ["K", "Q"], ["Z"]])
        # Initial build, late insert, shared rename, D moves, shared removal and
        # recreation, Facility rename, late rename, then the independent rebuild.
        expected = [
            build,
            ("carriers", "late", [["Q"]]),
            ("carriers", "shared", original),
            (None, None, [["D"]]),
            ("carriers", "shared", remaining),
            ("carriers", "shared", remaining),
            ("facilities", "shared", original),
            ("carriers", "late", [["D", "Q"]]),
            build,
        ]
        start = len(pages) - 2 * len(expected)
        self.check_prior_deliveries(pages[:start])
        trace = pages[start:]
        for i, (source, key, roots) in enumerate(expected):
            lookup, delivery = trace[2 * i:2 * i + 2]
            self.assertEqual(lookup["reverseInput"], source)
            self.assertEqual(lookup["roots"], roots)
            late = {"Q", "D"} if i >= 3 else {"Q"}
            batches = {}
            for slot, owners in enumerate(roots):
                keys = {"late" if owner in late else "shared" for owner in owners if owner != "Z"}
                if keys:
                    batches[str(slot)] = sorted(keys)
            self.assertEqual(lookup["carrierBatches"], batches)
            if source:
                self.assertEqual(delivery["reverse"], [key])
                self.assertEqual(delivery["refresh"], roots)
                self.assertEqual(delivery["cursors"], [""] + [batch[-1] for batch in roots])
                self.assertEqual(delivery["limits"], [2] * (len(roots) + 1))
                self.assertEqual(delivery["commits"], 1)
        # The private defect still performs the insert but skips the first rename.
        self.assertEqual(self.ignored["pages"], pages[:start + 4])
