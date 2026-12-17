"""Protect the added outcome, historical prompt isolation and second-warehouse control."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cohesive_evals.evidence import dump, read_json
import registration_trial as baseline
import repeat
from second_site import DATA, PRIOR, dispatch_prompt, inputs, ticket, verify_gate


class SecondSiteTests(TestCase):
    """Test the small overlay without invoking a model or a database."""

    def test_ticket(self):
        """Only the business requirement changes, including in frozen patch verification."""
        old = baseline.ticket()
        requirement = (DATA / "requirement.md").read_text()
        self.assertEqual(ticket().replace("\n" + requirement, ""), old)
        self.assertNotIn("AddPostgresPartition", ticket())
        self.assertNotIn("InitializePartitionAsync", ticket())
        with dispatch_prompt():
            self.assertEqual(baseline.ticket(), ticket())
            self.assertEqual(repeat.ticket(), ticket())
        self.assertEqual(baseline.ticket(), old)
        self.assertEqual(repeat.ticket(), old)

    def test_overlay(self):
        """Only the published marker repair is applied over the already upgraded #357 starter."""
        with inputs():
            self.assertEqual(baseline.ORIGINAL, PRIOR)
            self.assertEqual((baseline.DATA / "starter.patch").resolve(), PRIOR / "partition/starter.patch")
            self.assertEqual(baseline.SDK["previous"], read_json(PRIOR / "pins.json")["sdk"]["revision"][:8])
        self.assertEqual(baseline.DATA, PRIOR)

    def test_second_gate(self):
        """A build failure, unrelated denial or wrong assertion cannot qualify a control."""
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / "guard-only").mkdir()
            for name in ("reference", "negative"):
                (root / "other" / name).mkdir(parents=True)
            reference = root / "other/reference/control.scope.json"
            negative = root / "other/negative/control.scope.json"
            dump(reference, {"kind": "passed"})
            rejection = dict(kind="behavioral", assertion="other.pause", expected=[204, None], observed=[422, {}])
            dump(negative, rejection)
            self.assertEqual(verify_gate(root)["guardOnly"], rejection)
            for change in (dict(kind="setup"), dict(assertion="other.resume"), dict(observed=[403, None])):
                dump(negative, rejection | change)
                with self.assertRaises(ValueError):
                    verify_gate(root)
            dump(negative, rejection)
            dump(reference, {"kind": "behavioral"})
            with self.assertRaises(ValueError):
                verify_gate(root)

    def test_blocking(self):
        """Preserve a startup failure without inventing a behavioral finding at the other site."""
        from second_site_results import second_result

        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            row = dict(slot="example", checks={"control.authority": {"kind": "setup"}})
            self.assertEqual(second_result(root, row), dict(kind="blocked", prerequisite="control.authority"))
            folder = root / "other/example"
            folder.mkdir(parents=True)
            dump(folder / "control.scope.json", dict(kind="passed"))
            with self.assertRaises(ValueError):
                second_result(root, row)
            row["checks"]["control.authority"]["kind"] = "behavioral"
            self.assertEqual(second_result(root, row), dict(kind="passed"))
