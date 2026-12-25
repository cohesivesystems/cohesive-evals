"""Compare retained development evidence with the original handwritten shipping adapter."""
from unittest import TestCase, main

from cohesive_evals.evidence import read_json
import fixture


class HttpEvidenceTests(TestCase):
    """Check equivalent public observations across two different deployment pins."""

    def test_same_build_and_reference_behavior(self):
        """Check the build, complete edge trace digest, persisted effects and negative controls."""
        current = fixture.HERE / "evidence"
        previous = fixture.release.HERE / "evidence"
        shipping = read_json(current / "shipping.json")
        recovery = read_json(current / "recovery.json")
        self.assertTrue(shipping["passed"] and recovery["passed"])
        self.assertEqual(shipping["postgresImageId"], recovery["postgresImageId"])
        api = shipping["conditions"]
        durable = recovery["conditions"]
        self.assertEqual(api["build"], durable["build"])
        self.assertEqual(api["build"]["runtime"], fixture.PIN)
        old = read_json(previous / "upgrade.json")["conditions"]
        for key in ("bounded", "offline", "fresh"):
            with self.subTest(key=key):
                self.assertEqual(api[key], old[key])
        # The previous run also tested a migration. Only the public scenario
        # after migration is comparable to this fresh installation.
        self.assertEqual(api["restart"]["scenario"], old["carried"]["scenario"])
        reference = read_json(previous / "recovery.json")["conditions"]
        for key in ("regression", "capacity", "mutations", "recovery"):
            with self.subTest(key=key):
                self.assertEqual(durable[key], reference[key])
        self.assertEqual(read_json(current / "invariants.json"), read_json(previous / "invariants.json"))


if __name__ == "__main__":
    main()
