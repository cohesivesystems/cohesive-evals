"""Validate the new SDK feed, unchanged application packets and stage 26 repeat evidence."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_dispatch
import check_owners
import dispatch_results
from contextual_results import adoption
from contextual_study import FAULTS, HERE, INDEX, prior, starter


class ContextualChecks(unittest.TestCase):
    """Apply the same SDK-only drift checks as stage 25 to these stage 26 packets."""

    def test_inputs(self):
        """Recheck the allowed packet changes and the new measured reference interval."""
        with (patch.object(check_owners, "HERE", HERE), patch.object(check_owners, "prior", prior),
              patch.object(check_owners, "INDEX", INDEX), patch.object(check_owners, "starter", starter)):
            check_owners.OwnerChecks.test_inputs(self)
        for ref in read_json(HERE / "references.json").values():
            self.assertTrue(0 < ref["bytes26"] <= 16 * 1024 * 1024)

    def test_faults(self):
        """Each targeted mutation must trigger its designated dispatch obligation."""
        for fault, row in zip(FAULTS, read_json(HERE / "faults.json"), strict=True):
            self.assertEqual(fault[:3], (row["name"], row["arm"], row["failed"]))

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Reconcile the full paired archive and both native API markers."""
        with (patch.object(check_dispatch, "HERE", HERE), patch.object(dispatch_results, "HERE", HERE),
              patch.object(check_dispatch.prior, "INDEX", INDEX)):
            check_dispatch.DispatchChecks.test_results(self)
        self.assertEqual(adoption(), read_json(HERE / "adoption.json"))


if __name__ == "__main__":
    unittest.main()
