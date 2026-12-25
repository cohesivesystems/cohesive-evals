"""Protect the added outcome, historical prompt isolation and second-warehouse control."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cohesive_evals.evidence import dump, read_json
import registration_trial as baseline
import repeat
from second_site import DATA, PRIOR, dispatch_prompt, inputs, ticket, verify_gate
from test_registration_trial import check_trial_inputs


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


class PublishedSecondSiteTests(TestCase):
    """Reconcile the four public first grades, original checks and separate startup control."""

    def test_evidence(self):
        """Require the published SDK pin, measured costs, unchanged trees and zero-byte patches."""
        from collections import Counter
        from test_repeat import submission_digest

        pins = read_json(DATA / "pins.json")
        check_trial_inputs(self, DATA)
        results = read_json(DATA / "results.json")
        previous = read_json(PRIOR / "results.json")
        comparison = read_json(DATA / "comparison.json")
        self.assertEqual(pins["prompt"], ticket())
        self.assertEqual(pins["sdk"], read_json(DATA / "sdk.json"))
        self.assertEqual([row["slot"] for row in results], list(baseline.ORDER))
        for old, row in zip(previous, results, strict=True):
            slot = row["slot"]
            self.assertEqual(old["slot"], slot)
            self.assertEqual(row["checks"].keys(), old["checks"].keys())
            self.assertEqual(row["patch"], submission_digest(DATA, slot))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["stop"], "token-budget")
            self.assertGreaterEqual(row["charged"], pins["budget"])
            self.assertEqual(old["trace"], comparison[slot]["previous"]["trace"])
            self.assertEqual(row["trace"], comparison[slot]["current"]["trace"])
            outcomes = Counter(check["kind"] for check in row["checks"].values())
            if slot == "1-source":
                self.assertEqual(outcomes, {"build": 1, "blocked": 26})
                self.assertEqual(row["secondWarehouse"]["kind"], "blocked")
                continue
            self.assertEqual(row["tree"], pins["starter"])
            self.assertEqual(row["changed"], [])
            self.assertEqual(outcomes, {"passed": 14, "behavioral": 13})
            self.assertEqual(row["secondWarehouse"]["assertion"], "control.pause")
            self.assertEqual(row["secondWarehouse"]["observed"], [404, None])

    def test_discovery_and_startup(self):
        """Keep shell visibility, targeted search and the later maintainer pass distinguishable."""
        from cohesive_evals.evidence import sha

        pairs = read_json(DATA / "comparison.json")
        for slot, pair in pairs.items():
            self.assertEqual(pair["previous"]["mentions"]["AddPostgresPartition"]["outputs"], [])
            seen = pair["current"]["mentions"]["AddPostgresPartition"]
            self.assertEqual(seen["commands"], [18] if slot == "1-cli" else [])
            self.assertEqual(bool(seen["outputs"]), slot == "1-cli")
        control = read_json(DATA / "startup-control.json")
        self.assertEqual(control["patch"], sha(PRIOR / "partition/1-cli.patch"))
        self.assertEqual(control["secondWarehouse"]["kind"], "passed")
        self.assertNotIn(control["tree"], [row["tree"] for row in read_json(DATA / "results.json")])
