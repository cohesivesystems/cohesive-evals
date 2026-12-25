"""Test substitution routing and failure attribution without launching an author or database."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import substitution as scenario


class SubstitutionTests(unittest.TestCase):
    """Protect the distinction between hidden checks, controls and participant inputs."""

    def test_duplicate_headers(self):
        """Send each caller grant unchanged to the new endpoint."""
        with patch("checks.command", return_value=SimpleNamespace(stdout="{}\n403")) as command:
            self.assertEqual(scenario.send_post("host", "ready", ("supervisor",) * 2), (403, {}))
        self.assertEqual(command.call_args.args.count("X-Warehouse-Role: supervisor"), 2)
        self.assertTrue(command.call_args.args[-1].endswith("/orders/ready/substitute"))

    def test_authorization_precedes_unknown_order(self):
        """Reject an endpoint that leaks existence when the caller lacks a valid grant."""
        def leak(host, key, roles):
            """Return the wrong result only for the unknown key."""
            if key == "unknown":
                return 404, None
            return 403, {"code": "Forbidden"}

        checks = []
        with (
            patch.object(scenario, "serve"),
            patch.object(scenario, "sql"),
            patch.object(scenario, "snapshot"),
            patch.object(scenario, "send_post", return_value=(404, None)),
            self.assertRaises(scenario.WrongObservation) as failure,
        ):
            scenario.exercise("host", "db", "runtime", ("o", "r", "i", "oid", "rid"), checks, leak)
        self.assertEqual(len(checks), 2)
        self.assertEqual(failure.exception.result["assertion"], "grant-unknown-('Supervisor',)")

    def test_fixture(self):
        """Await both reads before invoking SequenceEqual and reject an ambiguous insertion point."""
        anchor = b"    using var missing ="
        fixture = scenario.fixture(anchor)
        self.assertIn(b"var after = await Snapshot", fixture)
        self.assertIn(b"before.SequenceEqual(after)", fixture)
        with self.assertRaises(ValueError):
            scenario.fixture(anchor * 2)
