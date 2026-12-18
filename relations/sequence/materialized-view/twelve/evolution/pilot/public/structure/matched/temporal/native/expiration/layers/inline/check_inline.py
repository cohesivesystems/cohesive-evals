"""Reconstruct each inline packet from archived sources and recompute matched results offline."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_pointer
from inline_study import BASE, HERE, discovery, schedule, verify_view

ARMS = ("Conventional", "Cohesive", "Inline")


def summary(rows):
    """Use the same endpoint definitions as the two preceding matched comparisons."""
    with patch.object(check_pointer, "ARMS", ARMS):
        return check_pointer.summary(rows)


def reconstruct(source):
    """Independently reproduce the two comment placements using archived SDK output."""
    result = []
    for line in source.splitlines(keepends=True):
        if line.lstrip().startswith(b".AsOf("):
            plan = discovery.HERE / "Search.plan.txt" if b"AssignedAt" in line else HERE / "Route.plan.txt"
            indent = line[:line.index(b".AsOf(")]
            result.extend(indent + b"// " + text for text in plan.read_bytes().splitlines(keepends=True))
        result.append(line)
    return b"".join(result)


class InlineChecks(unittest.TestCase):
    """Validate the presentation change and both contemporaneous controls."""

    def test_inputs(self):
        """Verify prompt, application, contract, guide and compiled descriptions for all repeats."""
        before = read_json(BASE / "reading.json")
        now = read_json(HERE / "reading.json")
        self.assertEqual(now["previous"], sha(BASE / "reading.json"))
        for field in ("model", "binary", "answers", "script"):
            self.assertEqual(before[field], now[field])
        for name, digest in now["sealed"].items():
            self.assertEqual(sha(HERE / name), digest)
        for old, row in zip(schedule(before), now["records"], strict=True):
            files = dict(old["files"])
            if old["condition"] == "Inline":
                path = BASE.parent / "native/results" / f"Cohesive-{row['trial']}-1-final.cs"
                self.assertEqual(sha(path), files["work/Search.cs"])
                source = path.read_bytes()
                view = reconstruct(source)
                verify_view(source, view)
                files["work/Search.cs"] = sha256(view).hexdigest()
            self.assertEqual(row, dict(old, files=files))

    def test_drift(self):
        """Reject a changed selector and a missing annotation even when C# still parses."""
        original = (BASE.parent / "native/results/Cohesive-1-1-final.cs").read_bytes()
        with self.assertRaises(ValueError):
            verify_view(original, reconstruct(original).replace(b"n => n.ExpiresAt", b"n => n.EffectiveFrom"))
        with self.assertRaises(ValueError):
            verify_view(original, original)

    def test_matched(self):
        """Reconcile complete triplets, exact sets, renames and the separate formatting check."""
        rows = read_json(HERE / "reviews.json")["runs"]
        key = read_json(HERE / "reading.json")["answers"]["refresh"]
        complete = [block["block"] for block in summary(rows)["blocks"] if block["delta"] is not None]
        self.assertEqual(complete, [2, 5, 6, 8])
        for arm, expected in zip(ARMS, [(34, 15, 37), (30, 12, 30), (31, 15, 33)], strict=True):
            selected = [r for r in rows if r["block"] in complete and r["condition"] == arm]
            answers = [r["answer"]["refresh"] for r in selected]
            exact = sum(r["grade"]["refresh"] for r in selected)
            renames = sum(a[i] == key[i] for a in answers for i in check_pointer.RENAMES)
            normalized = sum("".join(sorted(v.replace(" ", ""))) == k
                             for a in answers for v, k in zip(a, key, strict=True))
            self.assertEqual((exact, renames, normalized), expected)

    def test_archive(self):
        """Regrade answers, reconcile cost and check exposure for all sessions."""
        with patch.object(check_pointer, "HERE", HERE), patch.object(check_pointer, "ARMS", ARMS):
            check_pointer.PointerChecks.test_results(self)
        for row in read_json(HERE / "reviews.json")["runs"]:
            self.assertEqual(row["exposed"], any(row["retrieved"].values()))
            self.assertEqual(row["stop"], "completed")


if __name__ == "__main__":
    unittest.main()
