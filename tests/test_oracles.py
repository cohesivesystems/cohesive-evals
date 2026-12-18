"""Compare the v1 protocol with independent fixture expectations and the frozen Python models."""

import json
import subprocess
import sys
import unittest

from cohesive_evals.oracles import release, remainder
from cohesive_evals.oracles.protocol import OracleError, decode, python_reply, transition

CLI = [sys.executable, "-m", "cohesive_evals.oracles"]


class OracleTests(unittest.TestCase):
    """Exercise the complete bounded model and the executable interchange boundary."""

    def test_release_edges(self):
        """Every reachable release edge agrees on status, rejection and after-state."""
        for _, state, operation, amount, status, after in release.explore():
            self.assertEqual(transition("partial-release", state, operation, amount), (status, after))

    def test_ledger_edges(self):
        """Cover all reachable cancellation states, retries and restart observations."""
        seen = set()
        pending = [remainder.Ledger()]
        while pending:
            state = pending.pop()
            if state in seen:
                continue
            seen.add(state)
            for operation in ("cancel", "ship", "restart"):
                expected = remainder.apply(state, operation)
                self.assertEqual(transition("remainder", state, operation), expected)
                pending.append(expected[1])

    def test_external_race(self):
        """A process per step preserves both serializations and the exact credit."""
        def complete(state, command):
            """Execute one ledger operation across the real process boundary."""
            return transition("remainder", state, command, executable=CLI)

        self.assertEqual(remainder.serial_outcomes(complete), {
            (409, 200, remainder.Ledger(1, 2, 0, 0, 9)),
            (200, 200, remainder.Ledger(2, 1, 0, 0, 8)),
        })
        state = remainder.Ledger()
        self.assertEqual(complete(state, "restart"), (None, state))

    def test_external_release(self):
        """Grant, ship and reject against a fresh interpreter for every request."""
        state = release.Order()
        for operation, quantity, status, remaining, allowance in [
            ("release-quantity", 2, 200, 3, 2), ("ship", 1, 200, 2, 1),
            ("ship", 2, 409, 2, 1), ("release-quantity", -1, 400, 2, 1),
        ]:
            code, state = transition("partial-release", state, operation, quantity, executable=CLI)
            self.assertEqual((code, state.remaining, state.released), (status, remaining, allowance))

    def test_invalid_input(self):
        """Refuse unknown commands, ambiguous fields, primitive coercion and missing state."""
        request = dict(version=1, task="partial-release", command="ship", quantity=1,
                       state=dict(status="Packed", held=True, remaining=3, released=2))
        for change in [dict(version=True), dict(version=2), dict(task="wrong"), dict(command="wrong"),
                       dict(quantity=True), dict(quantity=None), dict(quantity=2**31), dict(state={}),
                       dict(extra=True), dict(state=dict(request["state"], remaining=False))]:
            with self.subTest(change=change), self.assertRaises(OracleError):
                python_reply({**request, **change})
        with self.assertRaises(OracleError):
            decode(b'{"version":1,"version":1}')
        proc = subprocess.run(CLI, input=b"{}\n", capture_output=True)
        self.assertEqual((proc.returncode, proc.stdout), (2, b""))

    def test_external_errors(self):
        """An invalid backend is an evaluator failure, never an application rejection."""
        reply = dict(version=1, status=200, state=vars(release.Order()))
        for change in [dict(status=True), dict(version=2), dict(status=404), dict(state={}),
                       dict(state=dict(reply["state"], held=0))]:
            script = f"print({json.dumps({**reply, **change})!r})"
            with self.subTest(change=change), self.assertRaises(OracleError):
                transition("partial-release", release.Order(), "pack", executable=[sys.executable, "-c", script])
        for script in ["raise SystemExit(1)", "print('junk')", "import time; time.sleep(5)"]:
            with self.subTest(script=script), self.assertRaises(OracleError):
                transition("partial-release", release.Order(), "pack",
                           executable=[sys.executable, "-c", script], timeout=0.3)
