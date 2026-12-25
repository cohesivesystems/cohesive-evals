"""Check durable publication evidence independently of the qualified service."""

import unittest

from run_publication import HERE, MANIFEST, SCHEDULE, c3, compare_profiles, prior, read_json, sha
from verify_publication import check_event


class PublicationTests(unittest.TestCase):
    """Compare the new replay to the sealed assignment preview and the operator schedule."""

    @classmethod
    def setUpClass(cls):
        """Read the two grades once for the replay checks."""
        cls.grade = read_json(HERE / "results.json")
        cls.previous = read_json(HERE.parent / "assignment/results.json")

    def test_lineage(self):
        """Require sealed application inputs and unchanged control failures."""
        self.assertEqual(self.grade["kind"], "passed")
        self.assertEqual(self.grade["manifest"], MANIFEST)
        self.assertEqual(self.grade["previousSource"], self.previous["source"])
        self.assertEqual(self.grade["priorSource"], self.previous["priorSource"])
        for name, digest in self.grade["inputs"].items():
            self.assertEqual(sha(HERE / name), digest, name)
        self.assertEqual(self.grade["controls"], self.previous["controls"])

    def test_previews(self):
        """Include restarted policies and require witnesses for the new outbox footprint."""
        count = 0
        for revision, schedule in SCHEDULE.items():
            run = self.grade["runs"][str(revision)]
            old = self.previous["runs"][str(revision)]
            self.assertEqual(run["schedule"], list(schedule))
            self.assertEqual(run["parent"], old["parent"])
            self.assertEqual(run["attempts"], [])
            compare_profiles(revision, run["profiles"], old["profiles"])
            count += sum(len(run["profiles"][policy]["plans"]) for policy in schedule)
        self.assertEqual(count, 19)

    def test_assignment_publication(self):
        """A distinct warehouse produces the scheduled fact, even across restart and retry."""
        inherited = self.grade["inherited"]
        published = self.grade["published"]
        self.assertEqual(inherited["source"], self.grade["source"])
        self.assertEqual(published["source"], self.grade["source"])
        for key in ("upgrade", "assignments"):
            self.assertEqual(inherited[key], self.previous["inherited"][key])
        self.assertEqual(set(published["cases"]), {case.label for case in prior.CASES})
        for case in prior.CASES:
            expected = prior.expected("order", case)
            row = published["cases"][case.label]
            self.assertEqual(row["restartRetry"], 204)
            self.assertTrue(row["unchanged"])
            if expected["warehouseChanged"]:
                self.assertTrue(row["event"]["emission"])
                self.assertEqual(row["event"]["payload"], dict(
                    From=expected["before"]["warehouse"], To=expected["after"]["warehouse"],
                    Partner=expected["partner"]))
            else:
                self.assertIsNone(row["event"])

    def test_rejects_an_extra_event(self):
        """Reject duplicates and spurious emissions on owner-only changes, even before decoding."""
        for case in prior.CASES:
            expected = prior.expected("order", case)
            extra = [{}] * (1 + int(expected["warehouseChanged"]))
            with self.assertRaises(c3.c2.i7.prior.WrongObservation) as failure:
                check_event(extra, expected, case.label)
            self.assertEqual(failure.exception.result["assertion"], case.label + "/count")
