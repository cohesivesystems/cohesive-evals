"""Verify that only the SDK and discovery material changed for the equipment hold repeat."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json
import check_holds
import check_owners
from filter_results import summary
from filter_study import HERE, INDEX, prior, starter


class FilterChecks(unittest.TestCase):
    """Reuse the SDK-only packet checks and the complete stage 27 evidence checks."""

    def test_inputs(self):
        """Require stable starters and scorer plus successful reference publication and reopen."""
        with (patch.object(check_owners, "HERE", HERE), patch.object(check_owners, "prior", prior),
              patch.object(check_owners, "INDEX", INDEX), patch.object(check_owners, "starter", starter)):
            check_owners.OwnerChecks.test_inputs(self)
        for ref in read_json(HERE / "references.json").values():
            self.assertTrue(0 < ref["bytes26"] <= 16 * 1024 * 1024)

    def test_array_control(self):
        """Check the old reference source and scorer were held fixed on the new feed."""
        original = read_json(prior.HERE / "references.json")
        for arm, ref in read_json(HERE / "array-references.json").items():
            for key in ("source", "scorer", "kind", "reopened"):
                self.assertEqual(original[arm][key], ref[key])

    def test_faults(self):
        """Require the same four defects to reach the original named checks."""
        with patch.object(check_holds, "HERE", HERE):
            check_holds.HoldChecks.test_faults(self)

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Reconcile source hashes, independent results, cache accounting and cumulative changes."""
        with (patch.object(check_holds, "HERE", HERE), patch.object(check_holds, "summary", summary),
              patch.object(check_holds.prior, "INDEX", INDEX)):
            check_holds.HoldChecks.test_results(self)


if __name__ == "__main__":
    unittest.main()
