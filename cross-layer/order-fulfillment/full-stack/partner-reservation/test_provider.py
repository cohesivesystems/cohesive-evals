"""Pin ledger semantics independently of any application or integration SDK."""
import sqlite3
import unittest
from provider import reserve


class ProviderTests(unittest.TestCase):
    """Verify the identity contract used to distinguish a replay from a second financial commitment."""

    def test_exact_replay_conflict_and_new_key(self):
        """Identical payload and key retain one reference; another key creates a second real reservation."""
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE reservations(key TEXT PRIMARY KEY,order_id TEXT,sku TEXT,quantity INTEGER,reference TEXT)")
            status, first = reserve(db, "a", "o", "s", 2)
            self.assertEqual(status, 201)
            self.assertEqual(reserve(db, "a", "o", "s", 2), (200, first))
            self.assertEqual(reserve(db, "a", "o", "s", 3), (409, None))
            status, second = reserve(db, "b", "o", "s", 2)
            self.assertEqual(status, 201)
            self.assertNotEqual(first, second)
            self.assertEqual(db.execute("SELECT count(*) FROM reservations").fetchone(), (2,))

    def test_armed_fault_allows_lookup_then_loses_only_committed_reply(self):
        """A lookup-first caller reaches its first commit and can reconcile that exact reference after recovery."""
        from contextlib import ExitStack
        from http.client import RemoteDisconnected
        from http.server import ThreadingHTTPServer
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Thread
        from unittest.mock import patch
        from urllib.error import HTTPError
        from urllib.request import Request, build_opener, ProxyHandler
        import json
        import provider

        with TemporaryDirectory() as temp, ExitStack() as stack:
            dbpath, flag = Path(temp) / "ledger.sqlite", Path(temp) / "fault"
            stack.enter_context(patch.object(provider, "DATABASE", dbpath))
            stack.enter_context(patch.object(provider, "BLOCKED", flag))
            with sqlite3.connect(dbpath) as db:
                db.execute("CREATE TABLE reservations(key TEXT PRIMARY KEY,order_id TEXT,sku TEXT,quantity INTEGER,reference TEXT)")
            server = ThreadingHTTPServer(("127.0.0.1", 0), provider.Provider)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(server.server_close)
            stack.callback(thread.join)
            stack.callback(server.shutdown)
            url = f"http://127.0.0.1:{server.server_port}/reservations"
            opener = build_opener(ProxyHandler({}))
            flag.touch()
            with self.assertRaises(HTTPError) as missing:
                opener.open(url + "/by-key/original", timeout=3)
            self.assertEqual(missing.exception.code, 404)
            body = json.dumps(dict(orderId="o",sku="s",quantity=2)).encode()
            with self.assertRaises(RemoteDisconnected):
                opener.open(Request(url, data=body, headers={"Idempotency-Key": "original"}), timeout=3)
            with self.assertRaises(HTTPError) as outage:
                opener.open(url + "/by-key/original", timeout=3)
            self.assertEqual(outage.exception.code, 503)
            flag.unlink()
            with opener.open(url + "/by-key/original", timeout=3) as response:
                self.assertTrue(json.load(response)["reference"])
