"""Verify the original container adapter still runs both halves of the shared release scenario."""
from contextlib import contextmanager
from dataclasses import asdict
import unittest
from unittest.mock import patch

import grade_release
from release_oracle import Order, step


class ReleaseDriverTests(unittest.TestCase):
    """Protect the container calling convention while sharing checks across host types."""

    def test_migration_and_restart(self):
        """Require both migrations before launch and retain a failure from the second host."""
        events = []
        order = Order()

        @contextmanager
        def serve(name):
            """Capture launch order and verify the allowance carried into the second launch."""
            if events.count("migrate") == 2:
                self.assertEqual(order.released, 1)
            events.append("start")
            yield
            events.append("stop")

        def http(name, operation="shipping", quantity=None, key="legacy"):
            """Return one deliberate missing-order defect and otherwise follow the oracle."""
            nonlocal order
            self.assertEqual(name, "candidate")
            if key == "missing":
                return (500 if events.count("start") == 2 else 404), None
            status = 200
            if operation != "shipping":
                status, order = step(order, operation, quantity)
            return status, dict(id=key, **asdict(order))

        with patch.object(grade_release, "serve", serve), patch.object(grade_release, "http", http), \
             patch.object(grade_release, "command", side_effect=lambda *args: events.append(args[-1])):
            result = grade_release.exercise("candidate", ["migrate"])
        self.assertEqual(events, ["migrate", "start", "stop"] * 2)
        self.assertEqual(result["failures"], [dict(assertion="missing-1", expected=404, observed=500)])


if __name__ == "__main__":
    unittest.main()
