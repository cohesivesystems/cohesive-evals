"""Check the C7 records offline against sealed C6 sources and the independent receiver traces."""

import unittest

from admission_checks import HERE, SCHEDULE, c2, c4, c6, chain, prior, reconcile
from qualify_c7 import read_json, sha
import test_withdrawal_evidence as withdrawal


class AdmissionEvidenceTests(unittest.TestCase):
    """Protect the admission schedule and replay all recorded move and withdrawal evidence."""

    @classmethod
    def setUpClass(cls):
        """Read the published evidence and the stable partner order keys once."""
        cls.data = read_json(HERE / "results.json")
        cls.orders = read_json(c2.HERE.parent / "results.json")["references"]

    def test_lineage(self):
        """Tie the grades to the exact checks, reference sources, SDK and application patches."""
        previous = read_json(c6.HERE / "results.json")
        for name, digest in self.data["inputs"].items():
            self.assertEqual(sha(HERE / name), digest, name)
        self.assertEqual(self.data["sdk"], previous["sdk"])
        self.assertEqual(self.data["manifest"], previous["manifest"])
        self.assertEqual(set(self.data["references"]), set(c4.ARMS))
        for arm, grade in self.data["references"].items():
            self.assertEqual(grade["arm"], arm)
            self.assertEqual(grade["kind"], "passed")
            self.assertEqual(grade["parent"], previous["references"][arm]["source"])
            self.assertEqual(grade["previews"], {"9": 10, "10": 9})
            if arm == "conventional":
                self.assertIsNone(grade["overlay"])
                self.assertEqual(grade["source"], grade["parent"])
            else:
                self.assertEqual(grade["overlay"], sha(HERE / (arm + ".patch")))
                self.assertNotEqual(grade["source"], grade["parent"])

    def test_inherited(self):
        """Reapply the seven C4 receiver, nine C5 transfer and five C6 withdrawal assertions."""
        withdrawal.WithdrawalEvidenceTests.test_inherited(self)
        withdrawal.WithdrawalEvidenceTests.test_withdrawal(self)

    def test_admission(self):
        """Require both barriers, a preserved prefix and exactly one departure per completed move."""
        for arm, grade in self.data["references"].items():
            order = self.orders[arm]["repeat"]["handoff"]["keys"][prior.i8.POST]
            self.assertEqual(set(grade["admissions"]), set(SCHEDULE))
            for label, prefix in SCHEDULE.items():
                with self.subTest(arm=arm, scenario=label):
                    run = grade["admissions"][label]
                    self.assertEqual(run["challenges"], [[403, 409, 204]] * 2)
                    self.assertEqual(run.get("overlap"), [204, 409] if label == "overlap" else None)
                    moves = chain(label)
                    active = moves[:prefix + 1]
                    first = reconcile(order, active, run["first"], run["blocked"], prefix)
                    second = reconcile(order, active, run["first"], run["replacement"], prefix)
                    final = reconcile(order, moves, run["notifications"], run["attempts"], len(moves))
                    self.assertEqual(first, second)
                    self.assertEqual(first, final[:-1])
                    self.assertEqual(run["first"], run["notifications"][:len(run["first"])])
                    self.assertEqual(run["replacement"][:len(run["blocked"])], run["blocked"])
                    self.assertEqual(run["attempts"][:len(run["replacement"])], run["replacement"])
                    if arm == "cohesive":
                        self.assertEqual(run["gates"], ["before-insert"] * 2)
                        self.assertEqual(run["blocked"], run["replacement"])
                        self.assertFalse(any(r["key"].startswith(first[-1] + "-") for r in run["blocked"]))
                    else:
                        self.assertEqual(run["gates"], ["before-provider-commit"] * 2)
                        for batch in (run["blocked"], run["replacement"][len(run["blocked"]):]):
                            self.assertTrue(any(r["action"] == "deferred" and r["key"] == first[-1] + "-reserve"
                                                for r in batch))

    def test_policy_diagnostics(self):
        """Keep single-change probes distinct from full Alchemy qualification."""
        controls = self.data["controls"]["alchemy"]
        self.assertEqual(controls["firstProbeBuild"]["kind"], "build")
        guard = controls["guardOnly"]
        self.assertEqual(guard["kind"], "behavioral")
        self.assertEqual(guard["assertion"], "transfer")
        self.assertEqual(guard["observed"], [200, dict(guard["expected"][1], status="Reserving")])
        self.assertFalse(any(row["key"].startswith(guard["observed"][1]["eventId"] + "-")
                             for row in guard["attempts"]))
        probe = controls["keyOnly"]
        self.assertEqual(probe["kind"], "diagnostic")
        self.assertEqual(probe["parent"], self.data["references"]["alchemy"]["parent"])
        self.assertEqual(probe["overlay"], sha(HERE / "controls/key.patch"))
        self.assertEqual(set(probe["admissions"]), {"empty"})
        run = probe["admissions"]["empty"]
        order = self.orders["alchemy"]["repeat"]["handoff"]["keys"][prior.i8.POST]
        reconcile(order, chain("empty"), run["notifications"], run["attempts"], 2)

    def test_baselines(self):
        """Distinguish conflicting assignments, missed follow-up work and startup incompatibility."""
        controls = self.data["controls"]
        for label in ("empty", "previous"):
            self.assertEqual(controls["cohesive"][label],
                             dict(kind="behavioral", assertion="competing", expected=409, observed=204))
            failed = controls["alchemy"][label]
            self.assertEqual(failed["kind"], "behavioral")
            self.assertEqual(failed["assertion"], "transfer")
            status, body = failed["expected"]
            self.assertEqual((status, body["status"]), (200, "Transferred"))
            self.assertEqual(failed["observed"], [200, dict(body, status="Reserving")])
            self.assertTrue(all(not row["key"].startswith(body["eventId"] + "-") for row in failed["attempts"]))
        self.assertEqual(controls["cohesive"]["overlap"],
                         dict(kind="behavioral", assertion="overlap", expected=[204, 409], observed=[204, 204]))
        self.assertEqual(controls["orderField"]["kind"], "setup")
