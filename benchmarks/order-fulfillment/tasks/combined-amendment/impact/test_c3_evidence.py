"""Verify the C3 archive lineage, compact observation ledger and deliberate faults."""

import unittest

from impact_checks import expected, prior
from qualify_c3 import CONTROLS, HERE, MANIFEST, SCHEDULE, c2, read_json, sha


class EvidenceTests(unittest.TestCase):
    """Keep inherited execution, downstream selection and mutation evidence distinct."""

    @classmethod
    def setUpClass(cls):
        """Load the sealed C2 parent and recorded C3 observations for all checks."""
        cls.record = read_json(HERE / "results.json")
        cls.parents = read_json(c2.HERE / "results.json")["references"]

    def test_inputs(self):
        """Pin the original checks, adapters, probes, controls and SDK package manifest."""
        paths = {"task.md", "qualify_c3.py", "impact_checks.py", "test_impact.py", "witness.py",
                 "check_inherited.py", "../preview/results.json"}
        paths.update(f"{arm}.patch" for arm in self.parents)
        paths.update(f"controls/{name}.patch" for name in CONTROLS)
        self.assertEqual(self.record["inputs"], {name: sha(HERE / name) for name in paths})
        self.assertEqual(self.record["sdkManifest"], MANIFEST)

    def test_inherited(self):
        """An upgraded C3 app must still execute the five C2 assignments on disposable copies."""
        self.assertEqual(set(self.record["references"]), set(self.parents))
        for arm, grade in self.record["references"].items():
            with self.subTest(arm=arm):
                parent = self.parents[arm]
                self.assertEqual(grade["kind"], "passed")
                self.assertEqual(grade["priorSource"], parent["source"])
                self.assertNotEqual(grade["priorSource"], grade["source"])
                inherited = grade["inherited"]
                self.assertEqual(inherited["source"], grade["source"])
                self.assertEqual(inherited["upgrade"], parent["inherited"])
                self.assertEqual(inherited["assignments"], {
                    key: value for run in parent["runs"].values() for key, value in run["committed"].items()
                })

    def test_impact(self):
        """Reattach the verified C2 preview to every downstream plan and check exact answers."""
        for arm, grade in self.record["references"].items():
            self.assertEqual(set(grade["runs"]), {"9", "10"})
            for revision, run in grade["runs"].items():
                parent = self.parents[arm]["runs"][revision]
                self.assertEqual(run["parent"], parent["archive"])
                self.assertEqual(run["attempts"], [])
                self.assertEqual(run["schedule"], list(SCHEDULE[int(revision)]))
                self.assertEqual(set(run["profiles"]), set(run["schedule"]))
                for profile, observations in run["profiles"].items():
                    with self.subTest(arm=arm, revision=revision, profile=profile):
                        self.assertEqual(observations["feedCalls"], [0, 0])
                        self.assertTrue(set(parent["checked"]).issubset(observations["checked"]))
                        plans = observations["plans"]
                        self.assertEqual(set(plans), set(parent["forecasts"]))
                        for case in prior.CASES:
                            if case.current != int(revision):
                                continue
                            preview = parent["forecasts"][case.label]
                            plan = self.record["plans"][plans[case.label]]
                            self.assertEqual(dict(preview=preview, **plan), expected(preview["orderId"], case, profile))

    def test_controls(self):
        """Only the actual specified faults count as detection."""
        start = "base/r9-review7-operator-a/"
        faults = {
            "preference": ("preferred/r9-review7-operator-a/reservation",
                           dict(provider="harbor", warehouse="east", quantity=1)),
            "leak": (start + "recipients", ["all", "leaving", "wrong-partner", "zone"]),
            "owner": ("base/r10-review7-operator-a/status", "Ready"),
            "write": ("preview/writes", ["public.partner_orders"]),
            "probe": ("impact/calls", [["POST", "/canary"]] + [["GET", "/harbor/availability"]] * 4),
        }
        self.assertEqual(set(faults), set(self.record["controls"]))
        for name, (label, observed) in faults.items():
            control = self.record["controls"][name]
            self.assertEqual(control["arm"], CONTROLS[name])
            self.assertEqual((control["kind"], control["assertion"]), ("behavioral", label))
            self.assertEqual(control["observed"], observed)
            self.assertNotEqual(control["expected"], observed)


if __name__ == "__main__":
    unittest.main()
