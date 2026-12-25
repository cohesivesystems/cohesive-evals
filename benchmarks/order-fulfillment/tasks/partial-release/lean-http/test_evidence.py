"""Compare retained development evidence across fresh and upgraded installations."""
from importlib import import_module
from pathlib import Path
from unittest import TestCase, main

from cohesive_evals.evidence import read_json, sha
import verify_http

prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
qualify = import_module("benchmarks.order-fulfillment.durability.lean-rust.qualify")
checkpoint = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.check")
lifecycle = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.lifecycle")
evaluate = import_module("benchmarks.order-fulfillment.tasks.partial-release.lean-rust.evaluate")
HERE = Path(__file__).resolve().parent
HTTP = HERE / "evidence"
RELEASE = HERE.parent / "lean-rust/evidence"
BASE = checkpoint.HERE / "evidence"


class HttpEvidenceTests(TestCase):
    """Check equivalent public observations across two runs of the same release."""

    def test_shared_sdk_and_checkpoint(self):
        """Require one runtime and the same inherited deployment across the four runs."""
        reports = [read_json(path) for path in (
            prepare.HERE / "report.json", BASE / "recovery.json",
            RELEASE / "recovery.json", HTTP / "recovery.json")]
        reference = reports[0]["conditions"]
        for report in reports:
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], reports[0]["postgresImageId"])
            conditions = report["conditions"]
            self.assertEqual(conditions["verifier"], qualify.verifier_inputs())
            self.assertEqual(conditions["build"]["runtime"], prepare.PIN)
            for name in ("prepare.py", *prepare.OVERLAYS.values()):
                self.assertEqual(conditions["build"]["hashes"][name], sha(prepare.HERE / name))
            self.assertEqual(conditions["build"]["sourceArchive"], reference["build"]["sourceArchive"])
            for key in ("regression", "capacity", "mutations", "recovery"):
                with self.subTest(key=key):
                    self.assertEqual(conditions[key], reference[key])

        upgrade = read_json(RELEASE / "upgrade.json")
        self.assertTrue(upgrade["passed"])
        self.assertEqual(upgrade["conditions"]["build"]["old"], sha(BASE / "build.json"))
        self.assertEqual(reports[1]["conditions"]["build"], read_json(BASE / "build.json"))
        self.assertEqual(read_json(HTTP / "shipping.json")["conditions"]["baseline"],
                         sha(BASE / "shipping.json"))

    def test_live_release_oracles(self):
        """Require canonical paths and the actual transition and exploration sources."""
        shipping = read_json(BASE / "shipping.json")
        self.assertTrue(shipping["passed"])
        self.assertEqual(shipping["conditions"]["verifier"], checkpoint.inputs())
        self.assertEqual(shipping["conditions"]["build"], sha(BASE / "build.json"))
        for report, inputs in ((RELEASE / "upgrade.json", evaluate.inputs),
                               (HTTP / "shipping.json", verify_http.inputs)):
            with self.subTest(report=report):
                recorded = read_json(report)["conditions"]["inputs"]
                self.assertEqual(recorded, inputs())
                for name in ("release", "protocol"):
                    key = f"cohesive_evals/oracles/{name}.py"
                    self.assertEqual(recorded[key], sha(checkpoint.REPO / key))
                self.assertIn("benchmarks/order-fulfillment/tasks/driver/grade_release.py", recorded)
                for key in recorded:
                    self.assertTrue(key.startswith(("benchmarks/", "cohesive_evals/")), key)
                    self.assertNotIn("full-stack/", key)
                    self.assertEqual((checkpoint.REPO / key).resolve().relative_to(checkpoint.REPO),
                                     Path(key))

    def test_retained_build_sources(self):
        """Require live source hashes for the generic host's two application fixtures."""
        prior = read_json(BASE / "build.json")["hashes"]
        released = read_json(RELEASE / "upgrade.json")["conditions"]["build"]["new"]["hashes"]
        for name in (*lifecycle.SOURCES, "baseline.patch", "lifecycle.py"):
            with self.subTest(source=name):
                self.assertEqual(prior[name], sha(lifecycle.HERE / name))
                self.assertEqual(released[name], prior[name])
        for name in ("Allowance.lean", "release.patch", "release.py"):
            with self.subTest(source=name):
                self.assertEqual(released[name], sha(RELEASE.parent / name))

    def test_physical_routes_checked_before_upgrade_and_on_retry(self):
        """Each placement error must independently roll back on both deployment pins."""
        drift = read_json(RELEASE / "upgrade.json")["conditions"]["drift"]
        for phase in ("prior", "retry"):
            for root in ("order", "inventory", "reservation"):
                self.assertIn(f"{phase} {root} route rollback", drift)
                self.assertIn(f"{phase} {root} restored", drift)

    def test_same_build_and_reference_behavior(self):
        """Check the build, complete edge trace digest, persisted effects and negative controls."""
        shipping = read_json(HTTP / "shipping.json")
        recovery = read_json(HTTP / "recovery.json")
        self.assertTrue(shipping["passed"] and recovery["passed"])
        self.assertEqual(shipping["postgresImageId"], recovery["postgresImageId"])
        api = shipping["conditions"]
        durable = recovery["conditions"]
        self.assertEqual(api["build"], durable["build"])
        self.assertEqual(api["build"]["runtime"], prepare.PIN)
        # Preserve the public observation fingerprints recorded at evals
        # 92e0ec31 so two fresh runs cannot silently agree on a regression.
        self.assertEqual(api["bounded"]["trace"],
                         "1f42fc34fc115bfc407b996bd306636615e53d696a20757d78d240bb27a5de8e")
        self.assertEqual(durable["regression"]["observations"],
                         "bf1a72224eeacd3bf85cceeb335cc367214d7e1c197f5ff4abad31a52a54f155")
        old = read_json(RELEASE / "upgrade.json")["conditions"]
        self.assertEqual(api["build"], old["build"]["new"])
        for key in ("bounded", "offline", "fresh"):
            with self.subTest(key=key):
                self.assertEqual(api[key], old[key])
        # The previous run also tested a migration. Only the public scenario
        # after migration is comparable to this fresh installation.
        self.assertEqual(api["restart"]["scenario"], old["carried"]["scenario"])
        reference = read_json(RELEASE / "recovery.json")["conditions"]
        self.assertEqual(reference["build"], api["build"])
        self.assertEqual(read_json(HTTP / "invariants.json"), read_json(RELEASE / "invariants.json"))


if __name__ == "__main__":
    main()
