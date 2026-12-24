"""Verify SDK replay provenance and reuse the frozen independent delivery and fault assertions."""

from replay_policy import ARM, HERE, MANIFEST, c4, read_json, sha
import test_c4_evidence


class PolicyEvidenceTests(test_c4_evidence.DeliveryEvidenceTests):
    """Grade the new run on the same schedules, customer observations and rollback criteria."""

    @classmethod
    def setUpClass(cls):
        """Point inherited delivery and control tests at the fresh observations."""
        cls.data = read_json(HERE / "results.json")

    def test_seals(self):
        """Only Cohesive advances its application and SDK. Each database and forecast count stays fixed."""
        previous = read_json(c4.HERE / "results.json")
        self.assertEqual(set(self.data["references"]), set(c4.ARMS))
        for arm, grade in self.data["references"].items():
            original = previous["references"][arm]
            self.assertEqual(grade["arm"], arm)
            self.assertEqual(grade["kind"], "passed")
            self.assertEqual(grade["previews"], original["previews"])
            if arm != ARM:
                self.assertEqual(grade["source"], original["source"])
                self.assertEqual(grade["parent"], original["parent"])
                continue
            self.assertEqual(grade["parent"], original["source"])
            self.assertNotEqual(grade["source"], original["source"])
            self.assertEqual(grade["manifest"], MANIFEST)
            self.assertEqual(grade["sdk"], "766bfb77bacaa0d5117abf738bd8ffa45f331baf")
            self.assertEqual(grade["patch"], sha(HERE / "policy.patch"))
            self.assertEqual(grade["baseline"], sha(c4.HERE / "results.json"))

    def test_traffic(self):
        """Compare attempt counts and acknowledgement boundaries independently of event IDs and peer order."""
        previous = read_json(c4.HERE / "results.json")
        for arm, grade in self.data["references"].items():
            for label, fresh in grade["cases"].items():
                old = previous["references"][arm]["cases"][label]
                with self.subTest(arm=arm, scenario=label):
                    boundary = fresh.get("beforeRestart", 0)
                    self.assertEqual(boundary, old.get("beforeRestart", 0))
                    for part in (slice(None, boundary), slice(boundary, None)):
                        self.assertCountEqual(traffic(fresh, part), traffic(old, part))


def traffic(case, part):
    """Summarize customer attempts on one side of a restart, keeping duplicate calls visible."""
    return [(row["path"], row["body"]["from"], row["body"]["to"], row["ack"], row["fresh"])
            for row in case["attempts"][part]]
