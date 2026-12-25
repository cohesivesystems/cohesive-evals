"""Check the I4 cursor oracle without an application, database or SDK."""

import unittest

from recovery_checks import check_restart, check_resume
from grade import WrongObservation


class ResumeTests(unittest.TestCase):
    """Keep acknowledgement order distinct from page contents and timing."""

    def test_both_feeds_resume(self):
        """Allow interleaved polls but reject a reset or skipped page in either stream."""
        rows = [["live", 1, "page"], ["live", 2, "idle"], ["archive", 1, "waiting"]]
        check_resume(rows)
        for stream in ("archive", "live"):
            for wrong in (0, 2):
                with self.assertRaises(WrongObservation) as caught:
                    check_resume([[stream, wrong, "page"], *rows])
                self.assertEqual(caught.exception.assertion, "resume/" + stream)

    def test_exhaustion(self):
        """A new archive GET fails even when it has no business effect."""
        live = [["live", 2, "idle"]] * 3
        check_restart(live)
        for extra in (["archive", 3, "idle"], ["live", 0, "idle"]):
            with self.assertRaises(WrongObservation) as caught:
                check_restart([*live, extra])
            self.assertEqual(caught.exception.assertion, "complete/" + extra[0])
