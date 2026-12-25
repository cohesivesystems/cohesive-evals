"""Exercise every fulfillment query with fixed facts and fresh executable backends."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cohesive_evals.oracles.protocol import OracleError, python_reply
from cohesive_evals.oracles.queries import CONTRACTS, query

CLI = [sys.executable, "-m", "cohesive_evals.oracles"]
TASKS = Path(__file__).resolve().parents[1] / "benchmarks/order-fulfillment/tasks"


def cases():
    """Supply hand-computed answers, including ties, composite keys and nullable fields."""
    order = dict(status="Packed", remaining=2, held=True, released=2)
    facts = dict(orders={"x": order}, assignments={"x": ["A", 1]},
                 lines={"x": [["y", 1], ["y", 1]]}, stock=[["A", "y", 2]])
    split = dict(facts, lines={"a": ["x", "y", 1, None], "b": ["x", "y", 1, "B"]})
    page = [dict(orderId="x", priority=1)]
    instant = "2026-11-01T08:30:00Z"
    receipt = ["event", "x", "ship", 1, instant]
    row = dict(minutes=25, value=8, scoreRevision=1)
    yield "ranked", "page", dict(facts, site="A"), page
    yield "split", "page", dict(split, site="A"), page
    yield "split", "allocations", dict(split, order="x"), [
        dict(warehouse="A", units=1), dict(warehouse="B", units=1)]
    yield "explanations", "assess", dict(facts, key="a", order="x"), dict(
        order, assessmentId="a", orderId="x", warehouse="A", priority=1,
        reason="Offered", items=[dict(sku="y", required=2, available=2)])
    yield "analytics", "report", dict(
        site="A", day="2026-11-01", zones={"A": "America/Los_Angeles"},
        orders=[["x", "A", 2, instant, instant]], deliveries=[receipt, receipt]), dict(
            warehouse="A", date="2026-11-01", dueOrders=1, onTimeOrders=0, onTimeBasisPoints=0, heldUnits=0)
    yield "optimization", "optimum", dict(rows={"x": row, "y": row}, capacity=40), dict(
        value=8, winners=[["x"], ["y"]])
    yield "action-discovery", "offer", dict(order, orderId="x"), dict(orderId="x", actions=[
        dict(name="hold"), dict(name="pack"), dict(name="release"),
        dict(name="ship", minQuantity=1, maxQuantity=2), dict(name="unpack")])
    yield "shipment-planner", "plan", dict(order="x", requested=4, shippable=2), dict(
        orderId="x", requested=4, shipNow=2, supervisorReview=2)
    yield "dispatch-view", "quantity", order, 2
    yield "acknowledged-shipment", "ship", dict(order=order, quantity=3), dict(order=order, outcome="Rejected")
    yield "predictive", "features", dict(order="x", row=[1, instant, instant, 2, True, 1, 4]), dict(
        orderId="x", revision=1, modelVersion="carrier-v3", remainingUnits=2,
        blockedUnits=1, priority=4, minutesToCutoff=0)
    yield "predictive", "view", dict(current=3, scored=1, risk=90, asof=instant, observed=instant), dict(
        currentRevision=3, scoreRevision=1, riskBasisPoints=90, modelVersion="carrier-v3", ageSeconds=0)
    yield "baseline", "fulfill", dict(status="Draft", sku="y", quantity=3, available=1, limit=2,
        quarantined=True, reservedSku=None, reservedQuantity=None), "InventoryQuarantined"
    yield "packed", "decision", dict(state="Cancelled", command="submit"), "OrderCancelled"
    yield "lifecycle-sequences", "step", dict(state=["Packed", False, 1], command="Ship:1"), dict(
        accepted=True, state=["Shipped", False, 0])
    yield "materialized-availability", "rows", dict(orders=["x"], reservations=[], inventory={}), [
        ["x", None, None, None, None]]
    yield "pick-list", "page", dict(location="A", stock={"y": 1}, orders=[
        dict(id="x", priority=1, packed=True, held=False, lines=[["y", 1], ["y", 1]])]), []
    clear = dict(Status="Packed", Hold=False)
    shipped = dict(Status="Shipped", Hold=False, Id="order-A", Accepted=True)
    yield "case-discovery", "ship", clear, shipped
    yield "partial-shipping", "ship", dict(clear, Quantity=1, Remaining=1), dict(shipped, Remaining=0)


class QueryTests(unittest.TestCase):
    """Pin independent outcomes and distinguish transport failures from domain answers."""

    def test_all_operations(self):
        """Both modes must match the same concrete answer for every registered operation."""
        covered = set()
        for task, operation, data, expected in cases():
            covered.add((task, operation))
            for backend in (None, CLI):
                with self.subTest(task=task, operation=operation, backend=backend):
                    self.assertEqual(query(task, operation, data, executable=backend), expected)
        self.assertEqual(covered, set(CONTRACTS))

    def test_invalid_requests(self):
        """Reject unexpected keys, ambiguous stock and mis-typed values before execution."""
        task, operation, data, _ = next(cases())
        request = dict(version=1, task=task, operation=operation, input=data)
        for change in [dict(version=True), dict(operation="other"), dict(task=[]), dict(extra=1),
                       dict(input=dict(data, stock=data["stock"] * 2)),
                       dict(input=dict(data, lines={"x": [["y", True]]}))]:
            with self.subTest(change=change), self.assertRaises(OracleError):
                python_reply({**request, **change})

    def test_backend_errors(self):
        """Never accept extra output fields, invalid nested types, enum values or an empty argv."""
        for task, operation, data, answer in cases():
            with self.subTest(task=task, operation=operation), self.assertRaises(OracleError):
                with patch("cohesive_evals.oracles.queries._external", return_value=dict(version=1, result=False)):
                    query(task, operation, data, executable=CLI)
        with patch.dict(os.environ, COHESIVE_EVAL_ORACLE="[]"), self.assertRaises(OracleError):
            query(task, operation, data)
        for result in [[dict(orderId="x", priority=True)], [dict(orderId="x", priority=0, extra=0)]]:
            with self.assertRaises(OracleError):
                query(*next(cases())[:3], executable=[sys.executable, "-c",
                      f"print({json.dumps(dict(version=1, result=result))!r})"])

    def test_standalone_override(self):
        """A real task adapter consumes a substituted prediction without falling back to Python."""
        program = """import json, sys
request = json.load(sys.stdin)
assert request['task'] == 'dispatch-view' and request['operation'] == 'quantity'
print(json.dumps(dict(version=1, result=7)))"""
        script = "from verify_view import quantity; print(quantity('Packed', True, 8, 2))"
        env = dict(os.environ, COHESIVE_EVAL_ORACLE=json.dumps([sys.executable, "-c", program]))
        output = subprocess.check_output([sys.executable, "-c", script], cwd=TASKS / "dispatch-view", env=env)
        self.assertEqual(output.strip(), b"7")

    def test_grader_setup_failure(self):
        """A failed executable during suite validation must never invalidate participant assertions."""
        step = dict(command="release-quantity:1", accepted=True, status="Packed",
                    held=True, remaining=3, released=1)
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "suite.json"
            output = Path(folder) / "result.json"
            source.write_text(json.dumps([dict(name="release", steps=[step])]))
            subprocess.run([sys.executable, TASKS / "lifecycle-suite/grade_suite.py",
                            folder, "conventional", source, output,
                            "--oracle", sys.executable, "-c", "raise SystemExit(3)"], check=True)
            result = json.loads(output.read_text())
            self.assertEqual(result["kind"], "setup")
            self.assertFalse(result["eligible"])
            self.assertIn("Oracle process failed", result["detail"])
