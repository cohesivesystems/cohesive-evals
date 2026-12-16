"""Compare retained development evidence across fresh and upgraded installations."""
from pathlib import Path
from unittest import TestCase, main

from cohesive_evals.evidence import read_json, sha
from verify_http import fixture


class HttpEvidenceTests(TestCase):
    """Check equivalent public observations across two runs of the same release."""

    def test_shared_sdk_and_checkpoint(self):
        """Require one runtime and the same inherited deployment across the four runs."""
        base = fixture.lifecycle.HERE / "evidence"
        release = fixture.HERE / "evidence"
        http = Path(__file__).resolve().parent / "evidence"
        reports = [read_json(path) for path in (
            fixture.prepare.HERE / "report.json", base / "recovery.json",
            release / "recovery.json", http / "recovery.json")]
        reference = reports[0]["conditions"]
        for report in reports:
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], reports[0]["postgresImageId"])
            conditions = report["conditions"]
            self.assertEqual(conditions["build"]["runtime"], fixture.prepare.PIN)
            self.assertEqual(conditions["build"]["sourceArchive"], reference["build"]["sourceArchive"])
            for key in ("regression", "capacity", "mutations", "recovery"):
                with self.subTest(key=key):
                    self.assertEqual(conditions[key], reference[key])

        upgrade = read_json(release / "upgrade.json")
        self.assertTrue(upgrade["passed"])
        self.assertEqual(upgrade["conditions"]["build"]["old"], sha(base / "build.json"))
        self.assertEqual(reports[1]["conditions"]["build"], read_json(base / "build.json"))
        self.assertEqual(read_json(http / "shipping.json")["conditions"]["baseline"],
                         sha(base / "shipping.json"))

    def test_same_build_and_reference_behavior(self):
        """Check the build, complete edge trace digest, persisted effects and negative controls."""
        current = Path(__file__).resolve().parent / "evidence"
        previous = fixture.HERE / "evidence"
        shipping = read_json(current / "shipping.json")
        recovery = read_json(current / "recovery.json")
        self.assertTrue(shipping["passed"] and recovery["passed"])
        self.assertEqual(shipping["postgresImageId"], recovery["postgresImageId"])
        api = shipping["conditions"]
        durable = recovery["conditions"]
        self.assertEqual(api["build"], durable["build"])
        self.assertEqual(api["build"]["runtime"], fixture.prepare.PIN)
        # Preserve the public observation fingerprints recorded at evals
        # 92e0ec31 so two fresh runs cannot silently agree on a regression.
        self.assertEqual(api["bounded"]["trace"],
                         "1f42fc34fc115bfc407b996bd306636615e53d696a20757d78d240bb27a5de8e")
        self.assertEqual(durable["regression"]["observations"],
                         "bf1a72224eeacd3bf85cceeb335cc367214d7e1c197f5ff4abad31a52a54f155")
        old = read_json(previous / "upgrade.json")["conditions"]
        self.assertEqual(api["build"], old["build"]["new"])
        for key in ("bounded", "offline", "fresh"):
            with self.subTest(key=key):
                self.assertEqual(api[key], old[key])
        # The previous run also tested a migration. Only the public scenario
        # after migration is comparable to this fresh installation.
        self.assertEqual(api["restart"]["scenario"], old["carried"]["scenario"])
        reference = read_json(previous / "recovery.json")["conditions"]
        self.assertEqual(reference["build"], api["build"])
        self.assertEqual(read_json(current / "invariants.json"), read_json(previous / "invariants.json"))


if __name__ == "__main__":
    main()
