"""Guard against false positives in the rolling migration qualification."""
import json
import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

import grade_quantity as grade
import promote


class QuantityTests(unittest.TestCase):
    """Exercise failure and replay paths without running a warehouse cluster."""

    def test_no_overlap(self):
        """A scanner that starts after the last batch cannot demonstrate live compatibility."""
        with (patch.object(grade.subprocess, "Popen"),
              patch.object(grade, "scalar", side_effect=["900", "388", "t", "0"]),
              patch.object(grade, "put"), patch.object(grade, "app", return_value=(200, {"milli": 375})),
              patch.object(grade, "scanner", return_value=3)):
            with self.assertRaisesRegex(RuntimeError, "missed overlap"):
                grade.resume_fill("host", "db", {"scannerMs": []})

    def test_blocking(self):
        """Both a database lock timeout and a successful slow update violate the bound."""
        for result, name in [(CompletedProcess([], 1, "", "lock timeout"), "scanner-blocked"),
                             (CompletedProcess([], 0, "SET\nDO\n500", ""), "scanner-duration")]:
            with patch.object(grade.subprocess, "run", return_value=result):
                with self.assertRaises(grade.WrongObservation) as failure:
                    grade.scanner("db", 1)
                self.assertEqual(name, failure.exception.result["assertion"])

    def test_rounded_echo(self):
        """A rounded response is a named failure even when the server returned success."""
        reply = CompletedProcess([], 0, '{"milli":1000}\n200', "")
        with patch.object(grade, "command", return_value=reply):
            with self.assertRaisesRegex(grade.WrongObservation, "echo-"):
                grade.put("host", grade.LINE, 375)

    def test_promotion_replay(self):
        """Switch both alias bindings in one request and leave an already switched alias alone."""
        for old in ("old", "new"):
            aliases = [(200, {old: {}}), (200, {"new": {}})]
            with (patch.object(promote, "app", side_effect=[(202, None), grade.ACTIVE]),
                  patch.object(promote, "request", side_effect=aliases),
                  patch.object(promote, "command") as command):
                command.return_value.stdout = '{"acknowledged":true}'
                promote.promote("host")
                if old == "new":
                    command.assert_not_called()
                else:
                    command.assert_called_once()
                    actions = json.loads(command.call_args.args[-2])["actions"]
                    self.assertEqual(actions, [
                        {"remove": {"index": "old", "alias": promote.PUBLIC, "must_exist": True}},
                        {"add": {"index": "new", "alias": promote.PUBLIC}},
                    ])

    def test_ambiguous_target(self):
        """An unexpected alias fan-out cannot silently choose an arbitrary generation."""
        with (patch.object(promote, "app", side_effect=[(202, None), grade.ACTIVE]),
              patch.object(promote, "request", return_value=(200, {"one": {}, "two": {}})),
              patch.object(promote, "command") as command):
            with self.assertRaisesRegex(RuntimeError, "exactly one"):
                promote.promote("host")
            command.assert_not_called()
