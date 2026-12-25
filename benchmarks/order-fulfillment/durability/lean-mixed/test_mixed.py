"""Exercise the mixed-store observer and verify the retained reports without Docker."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from cohesive_evals.evidence import dump, read_json, sha
import grade
from mixed_build import HERE, PIN, PROFILES, TRANSPORT, hashes, verify

EVIDENCE = HERE / "evidence"


class ObserverTests(TestCase):
    """Prevent wrong physical routes and invalid evidence from satisfying the grader."""

    def test_interruption_requires_assertions(self):
        """Optimized Python must stop before preparing any database or observation."""
        with TemporaryDirectory() as temp:
            output = Path(temp) / "loss"
            result = subprocess.run(
                [sys.executable, "-B", "-O", HERE / "interruption.py", temp, output],
                capture_output=True, text=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Run without Python optimization", result.stderr)
            self.assertFalse(output.exists())

    def test_component_boundaries(self):
        """Opaque identity data must survive quotes, delimiters and non-ASCII input."""
        keys = ['a,b', 'x"y', 'β']
        self.assertEqual(grade.routes("Mixed", keys), {"local": keys})
        self.assertEqual(list(grade.routes("BySku", keys)), keys)
        self.assertEqual(list(grade.routes("ByScopeSku", keys)),
                         ['["local","a,b"]', '["local","x\\"y"]', '["local","β"]'])
        with self.assertRaises(ValueError):
            grade.routes("unknown", keys)

    def test_misplaced_and_repeated_receipts(self):
        """Reject the same occurrence in two key partitions and receipts for sibling rows."""
        gateway = Mock()

        def document(key, owner, occurrence):
            """Make a one-row provider observation with a single independent receipt."""
            row = dict(sku=key, partition="local", available=2)
            receipt = dict(root="example/inventory", key=owner)
            return dict(partitionKey=key, value=dict(
                rows=[[key, row]], receipts=[[occurrence, 1, receipt]], version=2))

        layout = {"a": ["a"], "b": ["b"]}
        left = document("a", "a", "first")
        gateway.read.side_effect = [left, document("b", "b", "second")]
        self.assertEqual(list(grade.documents(gateway, layout)), ["a", "b"])
        for bad, reason in [(document("b", "a", "second"), "receipt partition"),
                            (document("b", "b", "first"), "duplicate inventory occurrence"),
                            (None, "missing inventory item")]:
            with self.subTest(reason=reason):
                gateway.read.side_effect = [left, bad]
                with self.assertRaises(grade.capacity.RequirementFailure) as caught:
                    grade.documents(gateway, layout)
                self.assertEqual(caught.exception.assertion, reason)

    def test_transport_integrity(self):
        """Changing even the Python gateway after preparation must invalidate the run."""
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for name in (*TRANSPORT, "probe", "production", "build.log",
                         *(p + ".cohesive" for p in (*PROFILES, grade.REFERENCE))):
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name)
            dump(folder / "build.json", dict(runtime=PIN, hashes=hashes(folder)))
            verify(folder)
            (folder / "rust/examples/realization.py").write_text("changed")
            with self.assertRaises(ValueError):
                verify(folder)

    def test_changed_scan_does_not_mutate_provider_input(self):
        """Only the second observed ETag should differ when the provider reuses a document."""
        gateway = Mock()
        gateway.call.return_value = (412, {})
        original = dict(_etag="current", value=dict(version=1))
        gateway.read.return_value = original
        before = {"one": original, "two": dict(_etag="other", value=dict(version=1))}
        after = {**before, "one": dict(_etag="new", value=dict(version=2))}

        def replay(*args, **kwargs):
            """Simulate the successful one-occurrence SDK probe."""
            gateway.lose_reply = False
            return "1 passed"

        def inspect(command, env, reason=None):
            """Read the same provider object through the changing-snapshot fault."""
            if reason == "snapshot changed":
                tags = [gateway.fault("one", original)[1]["etag"] for _ in range(3)]
                self.assertEqual(tags, ["current", "current-changed", "current"])

        with (patch.object(grade, "documents", side_effect=[before, after]),
              patch.object(grade, "capture", replay), patch.object(grade, "inspect", inspect)):
            grade.faults(Path("."), gateway, before, {"one": dict(_etag="old", value={})},
                         ["host", "model"], {"COHESIVE_POSTGRES_URL": "unused"})
        self.assertEqual(original["_etag"], "current")
        self.assertIsNone(gateway.fault)


class EvidenceTests(TestCase):
    """Link the three G0 runs to the same build and a separate recovery counterexample."""

    def test_profiles(self):
        """Check observed providers, historical results, route counts and replay controls."""
        base = read_json(grade.BASE / "report.json")
        control = base["conditions"]["regression"]
        self.assertTrue(base["passed"])
        self.assertEqual(base["conditions"]["build"]["runtime"], PIN)
        reference = read_json(EVIDENCE / "Mixed.json")["conditions"]
        for profile in PROFILES:
            with self.subTest(profile=profile):
                report = read_json(EVIDENCE / (profile + ".json"))
                self.assertTrue(report["passed"])
                self.assertEqual(report["postgresImageId"], base["postgresImageId"])
                run = report["conditions"]
                self.assertEqual(run["profile"], profile)
                self.assertEqual(run["inputs"], grade.inputs())
                self.assertEqual(run["build"], reference["build"])
                self.assertEqual(run["build"]["runtime"], PIN)
                for name in ("mixed_build.py", "Boundary.lean"):
                    self.assertEqual(run["build"]["hashes"][name], sha(HERE / name))
                self.assertEqual(run["cosmosImage"]["digest"], grade.DIGEST)
                self.assertEqual(run["cosmosImage"], reference["cosmosImage"])
                public, inventory = run["public"], run["inventory"]
                for key in ("checks", "observations"):
                    self.assertEqual(public[key], control[key])
                self.assertEqual(inventory["invariants"], sha(grade.FACTS))
                self.assertEqual(inventory["commands"], 180)
                self.assertEqual(public["inventoryReceipts"], 5)
                self.assertEqual(public["staleWrite"], 412)
                self.assertEqual(public["replayPublications"], 1)
                self.assertEqual(public["rejectedScans"], [] if profile == "Mixed"
                                 else ["missing", "sibling", "changed"])
                for phase, count in [(public, 11), (inventory, 9)]:
                    self.assertEqual(phase["partitions"], 1 if profile == "Mixed" else count)
                    self.assertEqual(phase["sql"]["inventory"], 0)
                    self.assertEqual(phase["sql"]["inventoryReceipts"], 0)
                    self.assertTrue(phase["sql"]["orders"] and phase["sql"]["reservations"])

    def test_recovery_gap(self):
        """A retained inventory receipt must never count as durable workflow admission."""
        observation = read_json(EVIDENCE / "interruption.json")
        report = read_json(EVIDENCE / "Mixed.json")
        with TemporaryDirectory() as temp:
            file = Path(temp) / "build.json"
            dump(file, report["conditions"]["build"])
            self.assertEqual(observation["build"], sha(file))
        self.assertEqual(observation["inputs"], grade.inputs())
        self.assertEqual(observation["control"], sha(HERE / "interruption.py"))
        self.assertEqual(observation["cosmosImage"], report["conditions"]["cosmosImage"])
        self.assertEqual(observation["postgresImageId"], report["postgresImageId"])
        self.assertIs(observation["qualifiedForDurableExecution"], False)
        self.assertEqual((observation["acknowledged"], observation["originalResult"]), (202, 404))
        self.assertEqual((observation["stockBefore"], observation["stockAfter"]), (5, 2))
        self.assertEqual((observation["order"], observation["reservations"],
                          observation["inventoryReceipts"]), ("Draft", 0, 1))


if __name__ == "__main__":
    main()
