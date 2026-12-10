"""Pin feature arithmetic and the clock used for reported score age."""
import unittest
from verify_scores import ORDER,SNAPS,features,view


class FeatureTests(unittest.TestCase):
    """Exercise independently derived model input and last-successful-score provenance."""

    def test_bounds_and_partial_minutes(self):
        """Released units saturate blocked units; negative and fractional minutes round to the documented bounds."""
        self.assertEqual(features(ORDER,SNAPS[1])["minutesToCutoff"],30)
        self.assertEqual(features(ORDER,SNAPS[1])["blockedUnits"],3)
        self.assertEqual(features(ORDER,SNAPS[5])["minutesToCutoff"],0)
        self.assertEqual(features(ORDER,SNAPS[5])["blockedUnits"],0)

    def test_age_tracks_scored_revision_during_outage(self):
        """The current revision can advance without changing score age or its associated version."""
        self.assertEqual(view(5,4,100)["ageSeconds"],1531)
        self.assertEqual(view(5,4,100,SNAPS[1][1])["ageSeconds"],0)
        self.assertIsNone(view(6,None,None)["ageSeconds"])
