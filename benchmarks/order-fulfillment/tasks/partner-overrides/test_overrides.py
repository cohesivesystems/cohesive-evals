"""Pin the retired-page boundary, operator evidence and mutation contracts without either candidate."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from qualify_overrides import HERE, controls, prior
from override_checks import decision, reschedule
from grade import WrongObservation

sys.path.insert(0, str(HERE.parent / "partner-reservation"))


class OverrideTests(unittest.TestCase):
    """Verify the independent HTTP fixtures and the expected evidence for both upgrade paths."""

    def test_retired_pages(self):
        """Require the I6 terminal token and a gated, repeatable amendment when a reply is lost."""
        # The source normally runs in a fresh container. Keep its configuration out of other tests.
        with patch.dict(sys.modules):
            sys.modules.pop("cartons", None)
            sys.modules.pop("amendments", None)
            import amendments
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                for token in (None, "ct+/&=漢", "fixed&", "live+/=2"):
                    with self.assertRaises(ValueError):
                        amendments.site.respond("/changes", {"after": token}, root)
                token = "end!4"
                for index in range(2):
                    body = {"after": token}
                    idle, event = amendments.site.respond("/changes", body, root)
                    self.assertEqual(event, ["cartons", index, "idle"])
                    self.assertEqual(idle["continuation"], token)
                    (root / f"cartons-{index}").touch()
                    page, event = amendments.site.respond("/changes", body, root)
                    self.assertEqual(page["changes"][0]["version"], index + 4)
                    self.assertEqual((page, event), amendments.site.respond("/changes", body, root))
                    token = page["continuation"]

    def test_explanation_is_historical(self):
        """Neither current operator nor presentation text can replace the earlier protected fact."""
        old = decision("2027-02-03", "2027-02-02", "operator-a")
        self.assertEqual(old | {"label": "Dispatch date"},
                         decision("2027-02-03", "2027-02-02", "operator-a", "Dispatch date"))
        for changes in ({"retained": "2027-02-05"}, {"protectedBy": "operator-b"}, {"field": "Ship date"}):
            with self.assertRaises(WrongObservation):
                prior.checks.require("earlier", old | changes, old)

    def test_forged_actor(self):
        """Ensure the write challenge uses an opaque credential and hostile attribution hints."""
        with patch("override_checks.command") as call:
            call.return_value.stdout = "204"
            self.assertEqual(reschedule("host", "opaque", "/orders/1", "2027-02-02"), 204)
            args = call.call_args.args
            self.assertIn("Authorization: Bearer opaque", args)
            self.assertEqual(json.loads(args[args.index("-d") + 1])["protectedBy"], "forged")

    def test_same_control_panel(self):
        """Both references must reject equivalent mistakes at the same named business observations."""
        def panel(store):
            """Extract the expected assertion for each condition-specific edit."""
            return {name: edit[-1] for name, edit in controls(store).items()}

        self.assertEqual(len(panel("postgres")), 7)
        self.assertEqual(panel("postgres"), panel("conventional"))


if __name__ == "__main__":
    unittest.main()
