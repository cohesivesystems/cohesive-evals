"""Independently pin ticket aggregation, release semantics, cutoff and ordinal comparisons."""
import unittest
from page_oracle import Order, page


class PickPageTests(unittest.TestCase):
    """Keep public ordering and eligibility decisions stable across all implementations."""

    def test_ticket(self):
        """A released whole ticket qualifies only when all repeated SKU lines are covered."""
        orders = dict(a=Order("Packed", 2, True, 2))
        args = (orders, {"a": ("L", 1)}, {"a": [("x", 1), ("x", 1)]})
        self.assertEqual(page("L", *args, {("L", "x"): 1}), [])
        self.assertEqual(page("L", *args, {("L", "x"): 2}), [dict(orderId="a", priority=1)])
        orders["a"] = Order("Packed", 2, True, 1)
        self.assertEqual(page("L", *args, {("L", "x"): 2}), [])

    def test_cutoff(self):
        """Compare UTF-16 code units at the boundary between positions fifty and fifty-one."""
        ids = [str(i) for i in range(49)] + ["\ue000", "\U00010000"]
        rows = page("L", {k: Order("Packed",1) for k in ids}, {k: ("L",1) for k in ids},
                    {k: [("x",1)] for k in ids}, {("L","x"):1})
        self.assertEqual(len(rows), 50)
        self.assertEqual(rows[-1]["orderId"], "\U00010000")


class ExclusionTests(unittest.TestCase):
    """Check each supplemental observation independently from the page oracle and candidate code."""

    def test_stale_tickets(self):
        """Replay the public writer statements and check exact expected pages at each lifecycle cut."""
        from contextlib import closing
        import json
        import sqlite3
        from unittest.mock import call, patch
        import qualify

        def row(key, priority):
            """Build one literal expected HTTP item."""
            return dict(orderId=key, priority=priority)

        finished, changing, control = row("finished", 30), row("changing", 20), row("control", 10)
        pages = [[finished, changing, control], [changing, control], [control], [control],
                 [changing, control], [control], [control]]
        with (closing(sqlite3.connect(":memory:")) as db,
              patch.object(qualify, "command") as command,
              patch.object(qualify, "serve") as serve,
              patch.object(qualify, "sql", side_effect=sqlite3.Connection.executescript),
              patch.object(qualify, "http", return_value=(200, {})) as http,
              patch.object(qualify, "get", side_effect=[(200, items) for items in pages]) as get):
            db.executescript((qualify.HERE / "writer.sql").read_text())
            result = qualify.exclusions("app", db)
            seed = json.loads(command.call_args_list[0].args[-1])
            self.assertEqual([o["id"] for o in seed["orders"]], ["finished", "changing", "control"])
            self.assertEqual(db.execute("SELECT priority FROM picking_assignment WHERE order_id='legacy'").fetchone(),
                             (40,))
            self.assertEqual(db.execute("SELECT sku FROM picking_line WHERE order_id='changing'").fetchall(),
                             [("x",)])
            self.assertEqual(db.execute("SELECT * FROM picking_stock WHERE sku='y'").fetchall(), [])
        self.assertEqual(serve.call_count, 2)
        self.assertEqual(http.call_args_list, [call("app", "ship", 2, "finished"),
                                               call("app", "ship", 1, "changing"),
                                               call("app", "unpack", None, "changing")])
        self.assertEqual(get.call_args_list, [call("app", "/locations/A/pick-list")] * 7)
        self.assertEqual(result["kind"], "passed")
        self.assertEqual(len(result["checks"]), 7)

    def test_reject_stale_pages(self):
        """Name both a leaked cancellation and an inner join that discards a required SKU."""
        from unittest.mock import patch
        import qualify

        finished = dict(orderId="finished", priority=30)
        changing = dict(orderId="changing", priority=20)
        control = dict(orderId="control", priority=10)
        initial = [finished, changing, control]
        leaked = [dict(orderId="legacy", priority=40), *initial]
        for label, prior, wrong, wanted in (
            ("cancelled-ticket", [], leaked, initial),
            ("missing-line-must-not-repair-total", [initial, [changing, control], [control]],
             [changing, control], [control]),
        ):
            # Each passing cut consumes two clock reads. Expire the first wrong page immediately.
            clock = [0, 0] * len(prior) + [0, 2]
            with (self.subTest(label=label), patch.object(qualify, "command"),
                  patch.object(qualify, "serve"), patch.object(qualify, "sql"),
                  patch.object(qualify, "http", return_value=(200, {})),
                  patch.object(qualify, "get", side_effect=[(200, rows) for rows in [*prior, wrong]]),
                  patch.object(qualify.time, "monotonic", side_effect=clock),
                  self.assertRaises(qualify.WrongObservation) as failure):
                qualify.exclusions("app", "db")
            self.assertEqual(failure.exception.result, dict(kind="behavioral", assertion=label,
                                                            expected=(200, wanted), observed=(200, wrong)))
