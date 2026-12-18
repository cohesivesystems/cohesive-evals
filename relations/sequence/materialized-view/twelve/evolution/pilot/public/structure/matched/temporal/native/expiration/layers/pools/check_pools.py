"""Verify stage 23 pairing, named controls and the independent prediction rubric offline."""
from collections import Counter
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from pools import BASE, HERE, IDS, starter
from qualify_pools import FAULTS
from read_pools import oracle, score


class PoolChecks(unittest.TestCase):
    """Audit the exact eight parents and repeated review conditions without live services."""

    def test_packets(self):
        """Check both cohorts against stage 22 sources, inherited contracts and budgets."""
        current = read_json(HERE / "manifest.json")
        old = read_json(BASE / "manifest.json")
        reading = read_json(HERE / "reading.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        self.assertEqual(reading["previous"], current["previous"])
        for field in ("model", "tokens", "seconds", "binary", "image"):
            self.assertEqual(current[field], old[field])
        for filename, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / filename), digest)
        self.assertEqual(current["sdk"], (HERE / "sdk.txt").read_text().strip())
        self.assertEqual(current["feeds"]["Conventional"], old["feeds"]["Conventional"])
        self.assertEqual(len(set(IDS)), 90)
        parents = Counter()
        for slot, prior, review in zip(current["records"], old["records"], reading["records"], strict=True):
            self.assertEqual(slot["name"], review["name"])
            self.assertEqual(slot["name"], prior["name"])
            self.assertEqual(slot["condition"], prior["condition"])
            self.assertEqual(slot["starter"], sha(starter(None, slot)))
            self.assertEqual(slot["starter"], slot["files"]["work/Search.cs"])
            self.assertEqual(slot["starter"], review["files"]["work/Search.cs"])
            self.assertEqual(prior["files"]["work/Contract.cs"], review["files"]["work/Contract.cs"])
            self.assertEqual(slot["reference"], sha(HERE / (slot["arm"] + ".cs")))
            self.assertEqual(slot["positive"], dict(kind="passed", passed=90, failed=None, reopened=True))
            self.assertEqual(slot["control"], dict(kind="behavior", passed=84, failed="EV-23-1", reopened=None))
            parents[slot["arm"], slot["trial"], slot["starter"]] += 1
        self.assertEqual(sorted(parents.values()), [2] * 8)

    def test_mutations(self):
        """Recreate each seeded defect against its reference and match its first failure."""
        with patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "FAULTS", FAULTS):
            check_expiry.ExpirationChecks.test_faults(self)

    def test_review(self):
        """Require exact summaries and distinguish refreshed loads from changed aggregates."""
        answer = oracle()
        self.assertEqual(answer, read_json(HERE / "reading.json")["answers"])
        self.assertEqual(score(answer), dict(kind="graded", names=11, pools=11, summaries=5,
                                            owners=10, refresh=10, changed=10))
        self.assertTrue(all(set(c) <= set(r) for c, r in zip(answer["changed"], answer["refresh"], strict=True)))
        self.assertEqual(score(dict(answer, changed=answer["refresh"]))["changed"], 6)
        answer["summaries"][0].reverse()
        self.assertEqual(score(answer)["summaries"], 4)
        answer["summaries"][0][0][1] = True
        self.assertEqual(score(answer)["kind"], "malformed")
