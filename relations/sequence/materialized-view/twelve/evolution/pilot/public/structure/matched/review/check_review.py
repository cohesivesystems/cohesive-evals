"""Independent controls for typed arrays, order, abstentions and change impact."""
import json
import unittest

from oracle import expected
from score import score
from study import plan


class ReviewControls(unittest.TestCase):
    """Lock the business examples independently of the fixture and candidate implementations."""

    def test_expected(self):
        """Check both eligibility rules against the hand-enumerated answers."""
        common = dict(a=["", ""], b=["West"], c=[None], e=["West", "West"], f=["North"],
                      g=["Annex"], j=[], k=["C"], m=["A"])
        self.assertEqual(expected(11), dict(common, d=[""], h=["A","D","G"], i=["A","C","E","G"],
                                            l=["B","G"], impact=["P1","P3","P6","P7","P10"]))
        self.assertEqual(expected(12), dict(common, d=[], h=["A","D"], i=["A","C","E"],
                                            l=[], impact=["P1","P3","P10"]))

    def test_scoring(self):
        """Accept root permutations, preserve empty names and penalize missed and extra impacts."""
        answer = dict(expected(12), confidence=88)
        self.assertTrue(all(score(12, json.dumps(answer))["correct"].values()))
        answer.update(a=[""], b=[None], c=[], d=None, h=["D","A"], impact=["P10","P2"])
        grade = score(12, json.dumps(answer))
        self.assertEqual([k for k, v in grade["correct"].items() if not v], ["a","b","c","d","impact"])
        self.assertEqual(grade["abstained"], ["d"])
        self.assertEqual((grade["truePositive"], grade["falsePositive"], grade["falseNegative"]), (1,1,2))

    def test_invalid(self):
        """Do not silently accept malformed answers, duplicate keys, or ambiguous lists."""
        answer = dict(expected(11), confidence=100)
        for change in (dict(confidence=True), dict(h=["G","G"]), dict(k="C"), dict(impact=["P11"])):
            self.assertEqual(score(11, json.dumps(answer | change))["kind"], "malformed")
        self.assertEqual(score(11, '{"b":[],' + json.dumps(answer)[1:])["kind"], "malformed")

    def test_pairs(self):
        """Require one deployment of each arm per trial and balanced order within stage."""
        rows = list(plan())
        self.assertEqual(len({r["name"] for r in rows}), 16)
        for stage in (11, 12):
            arms = [r["arm"] for r in rows if r["stage"] == stage]
            self.assertEqual(arms[::2].count("Cohesive"), 2)


if __name__ == "__main__":
    unittest.main()
