"""Pin the independent I7.1 schedules, response framing and control expectations."""

from pathlib import Path
from subprocess import CalledProcessError, CompletedProcess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from qualify_release import HERE, controls, i7, oracle


class ReleaseTests(unittest.TestCase):
    """Exercise the grader without starting a candidate or a database."""

    def test_response_identity(self):
        """Read one case-insensitive header and reject ambiguous override identities."""
        with patch.object(oracle, "command") as command:
            prefix = "HTTP/1.1 200 OK\noVeRrIdE-iD: opaque\n"
            command.return_value = CompletedProcess([], 0, prefix + "\n{}")
            self.assertEqual(oracle.delivery("app", "key", "/order"), (200, {}, "opaque"))
            command.return_value = CompletedProcess([], 0, prefix + "Override-Id: other\n\n{}")
            with self.assertRaises(i7.prior.WrongObservation):
                oracle.delivery("app", "key", "/order")

    def test_reply_loss(self):
        """Timeout, an actual response and an unrequested disconnect cannot satisfy reply loss."""
        with patch.object(oracle, "command") as command:
            command.return_value = CompletedProcess([], 52, "")
            self.assertIsNone(oracle.delivery("app", "key", "/order", post=True, lose=True))
            with self.assertRaises(CalledProcessError):
                oracle.delivery("app", "key", "/order", post=True)
            for code, response in ((28, ""), (56, "HTTP/1.1 204")):
                command.return_value = CompletedProcess([], code, response)
                with self.assertRaises(CalledProcessError):
                    oracle.delivery("app", "key", "/order", post=True, lose=True)
            command.return_value = CompletedProcess([], 0, "HTTP/1.1 204 No Content\n\n")
            self.assertEqual(oracle.delivery("app", "key", "/order", post=True, lose=True), (204, None))

    def test_same_controls(self):
        """Every reference must answer the same four counterexamples at the same assertions."""
        expected = {
            "latest-skip": ("matching", "legacy/unknown"),
            "drop-equal": ("matching", "fallback/matching"),
            "clear-omitted": ("omitted", "release"),
            "stale-release": ("omitted", "stale/release"),
        }
        for store in ("postgres", "conventional"):
            edits = controls(store)
            self.assertEqual({k: (case, edit[-1]) for k, (case, edit) in edits.items()}, expected)

    def test_sealed_evidence(self):
        """Tie the comparison to the exact grader and require independent failures and inherited passes."""
        cases = []
        for arm in ("conventional", "cohesive"):
            result = read_json(HERE / f"{arm}-results.json")
            parent = read_json(i7.HERE / f"{arm}-results.json")
            self.assertEqual(result["kind"], "passed")
            self.assertEqual(result["arm"], arm)
            self.assertEqual(result["sdk"], parent["sdk"])
            for file, digest in result["inputs"].items():
                self.assertEqual(sha(HERE / file), digest, file)
            self.assertEqual(result["retained"]["earlier"], parent["retained"])
            for schedule in ("reference", "rollback"):
                self.assertEqual(result["retained"][schedule], parent["results"][schedule])
            grades = result["cases"]
            cases.append(grades)
            for case in ("known", "matching", "omitted"):
                self.assertEqual(grades[case]["kind"], "passed")
            for name, (_, edit) in controls(parent["store"]).items():
                self.assertEqual(grades[name]["kind"], "behavioral")
                self.assertEqual(grades[name]["assertion"], edit[-1])
        self.assertEqual(*cases)

    def test_partner_histories(self):
        """Check the inherited continuation and exact difference between the two revision-nine inputs."""
        with patch.dict(sys.modules), patch.object(sys, "path", [str(HERE.parent / "partner-reservation"), *sys.path]):
            sys.modules.pop("cartons", None)
            sys.modules.pop("proposals", None)
            import proposals
            with TemporaryDirectory() as folder, patch.object(proposals.site, "ROOT", Path(folder)), \
                    patch.object(proposals.site.Cartons, "do_POST"):
                source = proposals.Proposals.__new__(proposals.Proposals)
                source.do_POST()
                first = proposals.site.PAGES
                (proposals.site.ROOT / "match").touch()
                source.do_POST()
                second = proposals.site.PAGES
                self.assertEqual(proposals.site.TOKENS[0], "date&6")
                self.assertEqual(len(proposals.site.TOKENS), len(first) + 1)
                self.assertEqual(first[:2] + first[4:], second[:2] + second[4:])
                self.assertNotIn("requestedShipDate", first[2][0])
                self.assertEqual(second[2][0], first[2][0] | {"requestedShipDate": "2027-02-02"})
                for pages in (first, second):
                    self.assertEqual(pages[3], pages[2] + pages[1])


if __name__ == "__main__":
    unittest.main()
