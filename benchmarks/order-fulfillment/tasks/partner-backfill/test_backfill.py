"""Exercise the threaded partner fixture and the independent ordering assertions offline."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

import backlog
from backfill_checks import check_trace
from grade import WrongObservation


class BackfillTests(unittest.TestCase):
    """Require observable concurrent progress and distinct source positions."""

    def test_real_gates(self):
        """Hold an actual HTTP response open while following encoded live tokens."""
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            stack.enter_context(patch.object(backlog, "ROOT", root))
            server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), backlog.Backlog))
            thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
            pool = stack.enter_context(ThreadPoolExecutor(1))
            stack.callback((root / "archive-1").touch)
            base = f"http://127.0.0.1:{server.server_port}/"

            def fetch(path, cursor=None):
                """Request one page with the previous token and no ambient proxies."""
                url = base + path + ("" if cursor is None else "?" + urlencode(dict(cursor=cursor)))
                with build_opener(ProxyHandler({})).open(url, timeout=4) as reply:
                    return json.load(reply)

            def trace():
                """Read the fixture's ordered observations for this test only."""
                return [json.loads(line) for line in (root / "trace").read_text().splitlines()]

            archive = "history/orders"
            first = fetch(archive)
            self.assertEqual(["ext-18", "ext-19"], [r["externalId"] for r in first["orders"]])
            token = first["nextCursor"]
            with self.assertRaises(HTTPError) as bad:
                fetch("orders", token)
            self.assertEqual(400, bad.exception.code)
            pending = pool.submit(fetch, archive, token)
            deadline = time.monotonic() + 2
            while ["archive", 1, "waiting"] not in trace():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            live = None
            for index, quantity in enumerate([3, 1]):
                self.assertEqual([], fetch("orders", live)["orders"])
                (root / f"live-{index}").touch()
                page = fetch("orders", live)
                self.assertEqual(quantity, page["orders"][0]["quantity"])
                live = page["nextCursor"]
            self.assertFalse(pending.done())
            (root / "archive-1").touch()
            stale = pending.result()
            self.assertEqual((2, 3), tuple(stale["orders"][0][k] for k in ("revision", "quantity")))
            (root / "archive-2").touch()
            last = fetch(archive, stale["nextCursor"])
            self.assertEqual("ext-20", last["orders"][0]["externalId"])
            self.assertEqual([], fetch(archive, last["nextCursor"])["orders"])
            for _ in range(3):
                self.assertEqual([], fetch("orders", live)["orders"])
            check_trace(trace())

    def test_bad_interleavings(self):
        """Reject sequential work, repeated archive completion, missing pages and a stopped live stream."""
        end = ["archive", 3, "idle"]
        calls = [["archive", 0, "page"], ["archive", 1, "waiting"], ["live", 0, "page"],
                 ["live", 1, "page"], ["archive", 1, "page"], ["archive", 2, "waiting"],
                 ["archive", 2, "page"], end] + [["live", 2, "idle"]] * 3
        check_trace(calls)
        for label, broken in [
            ("live/during", calls[2:4] + calls[:2] + calls[4:]),
            ("archive/finite", calls + [end]),
            ("live/pages", calls[:2] + calls[3:]),
            ("live/after", calls[:-1]),
        ]:
            with self.subTest(label=label), self.assertRaises(WrongObservation) as failure:
                check_trace(broken)
            self.assertEqual(label, failure.exception.assertion)
