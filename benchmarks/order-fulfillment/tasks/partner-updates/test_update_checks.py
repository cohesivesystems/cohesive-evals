"""Exercise the wire fixture and challenge the independent I2 checks before authoring references."""

from contextlib import ExitStack
from http.server import HTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

import feed
from update_checks import A, B, STEPS, check_progress, verify
from grade import WrongObservation


class PartnerFeedTests(unittest.TestCase):
    """Drive the real provider across idle windows and verify each independent observation."""

    def test_follow_encoded_tokens_and_wait_for_new_content(self):
        """The same idle token must later expose a page, with no public control route."""
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            stack.enter_context(patch.object(feed, "ROOT", root))
            server = stack.enter_context(HTTPServer(("127.0.0.1", 0), feed.Feed))
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
            base = f"http://127.0.0.1:{server.server_port}/orders"
            client = build_opener(ProxyHandler({}))

            def fetch(cursor):
                """Follow the wire token without knowing its format or ordering."""
                suffix = "" if cursor is None else "?" + urlencode(dict(cursor=cursor))
                with client.open(base + suffix, timeout=2) as response:
                    return json.load(response)

            with self.assertRaises(HTTPError) as invalid:
                fetch("unknown")
            self.assertEqual(400, invalid.exception.code)
            page = fetch(None)
            events = page["orders"]
            self.assertEqual(["ext-17", "ext-18"], [e["externalId"] for e in events])
            for step, numbers in zip(STEPS, ([18, 19], [19, 17], [17, 17], [17])):
                if step.cursor > 2:
                    (root / f"open-{step.cursor - 1}").touch()
                page = fetch(page["nextCursor"])
                self.assertEqual([f"ext-{n}" for n in numbers], [e["externalId"] for e in page["orders"]])
                events.extend(page["orders"])
                for _ in range(2):
                    cursor = page["nextCursor"]
                    self.assertEqual(dict(orders=[], nextCursor=cursor), fetch(cursor))
                trace = [json.loads(line) for line in (root / "requests.jsonl").read_text().splitlines()]
                check_progress(step, trace)
            self.assertEqual(events[1], events[2])
            self.assertEqual(events[1]["publishedAt"], events[3]["publishedAt"])
            self.assertEqual([(1, 2), (2, 3), (2, 3), (1, 2), (3, 1)],
                             [(e["revision"], e["quantity"]) for e in events if e["externalId"] == "ext-17"])
            self.assertGreater(events[-2]["publishedAt"], events[-3]["publishedAt"])

    def test_skipped_page_and_stopped_polling(self):
        """Final balances cannot hide a missing page or a worker that stopped on an empty page."""
        trace = [dict(index=0, idle=False), dict(index=2, idle=True)]
        with self.assertRaisesRegex(WrongObservation, "overlap/pages"):
            check_progress(STEPS[0], trace)
        trace.insert(1, dict(index=1, idle=False))
        with self.assertRaisesRegex(WrongObservation, "overlap/resume"):
            check_progress(STEPS[0], trace + [trace[0]])
        with self.assertRaisesRegex(WrongObservation, "overlap/poll-again"):
            check_progress(STEPS[0], trace)


def observations(decrease):
    """Supply synthetic operator responses independently of the provider or a candidate model."""
    stock = []
    result = {"/inventory/sample-stock/activity": stock,
              "/inventory/sample-stock": dict(available=2 if decrease else 0)}
    for index, summary in enumerate(["7 → 5", "5 → 3", "3 → 2", "2 → 1", "1 → 0", "0 → 2"]):
        if index == 5 and not decrease:
            break
        actor = "partner-b" if index == 1 else "partner-a"
        operation = "submit-order" if index < 4 else "amend-order"
        action = dict(actor=actor, source="partner", operation=operation, changeId=f"action-{index}")
        stock.append(dict(summary="Available " + summary, attribution=action))

    for key, source, external, units in [("a", "partner-a", "ext-17", 2), ("b", "partner-b", "ext-17", 2),
                                         ("c", "partner-a", "ext-18", 1), ("d", "partner-a", "ext-19", 1)]:
        prefix = f"/orders/{key}/"
        opening = dict(status="Submitted", held=False, remaining=units, released=0, cancelled=0)
        history = []
        activity = []
        if key == "a":
            for index, new in enumerate([3, 1] if decrease else [3], 4):
                summary = f"Remaining {units} → {new}"
                history.append(dict(summary=summary, fields=dict(remaining=dict(before=units, after=new))))
                activity.append(dict(summary=summary, attribution=stock[index]["attribution"].copy()))
                units = new
        result[prefix + "history"] = dict(id=key, opening=opening, changes=history)
        result[prefix + "activity"] = activity
        result[prefix + "origin"] = dict(orderId=key, partner=source, externalId=external, revision=1 + len(history))
        result[prefix + "shipping"] = dict(id=key, status="Submitted", held=False, remaining=units, released=0)
        item = dict(sku="sample-stock", quantity=units, availableStock=2 if decrease else 0)
        result[prefix + "details"] = dict(reservations=[item])
    return result


class UpdateTests(unittest.TestCase):
    """Prove the grader rejects isolated storage, replay, source and audit errors by name."""

    def test_valid_amendments_and_repeated_activity(self):
        """An exact replay preserves previous IDs, entries and change correlation."""
        ids = {A: "a", B: "b"}
        previous = []
        for step in STEPS[1:]:
            data = observations(step.name == "decrease")
            ids, previous = verify(step, data.__getitem__, list("abcd"), (4, 4, step.available), ids, previous)

    def test_broken_observations(self):
        """Each mutation must fail its intended assertion, independent of iteration order."""
        for label, mutate in [
            ("partner-a/ext-17/origin", lambda d: d["/orders/a/origin"].update(revision=1)),
            ("partner-b/ext-17/shipping", lambda d: d["/orders/b/shipping"].update(remaining=3)),
            ("partner-a/ext-17/reservation", lambda d: d["/orders/a/details"]["reservations"][0].update(quantity=2)),
            ("partner-a/ext-17/activity", lambda d: d["/orders/a/activity"][0]["attribution"].update(changeId="other")),
            ("partner-a/ext-17/opening", lambda d: d["/orders/a/history"]["opening"].update(remaining=3)),
            ("stock-4", lambda d: d["/inventory/sample-stock/activity"][4]["attribution"].update(actor="forged")),
            ("stock-count", lambda d: d["/inventory/sample-stock/activity"].pop()),
        ]:
            with self.subTest(label=label):
                data = observations(False)
                mutate(data)
                with self.assertRaises(WrongObservation) as caught:
                    verify(STEPS[2], data.__getitem__, list("abcd"), (4, 4, 0), {A: "a", B: "b"}, [])
                self.assertEqual("stale/" + label, caught.exception.assertion)

    def test_replacement_and_hidden_order(self):
        """An unchanged total cannot justify replacing the order, nor can a good API hide extra rows."""
        data = observations(False)
        with self.assertRaisesRegex(WrongObservation, "increase/partner-a/ext-17/identity"):
            verify(STEPS[1], data.__getitem__, list("abcd"), (4, 4, 0), {A: "old"}, [])
        with self.assertRaisesRegex(WrongObservation, "increase/effects"):
            verify(STEPS[1], data.__getitem__, list("abcd"), (5, 4, 0), {}, [])
