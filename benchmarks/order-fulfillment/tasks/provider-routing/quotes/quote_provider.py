"""Serve delayed quotes and preserve the existing P4 account semantics and private ledger."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import time

from fallback_provider import Account
from provider import DATABASE
from release_provider import install


class Quoting(Account):
    """Log quote arrival and availability separately, including after a client disconnects."""

    def do_POST(self):
        """Serve one read-only offer from the private script or delegate reservation and release."""
        if self.path != "/quotes":
            return super().do_POST()
        body = json.loads(self.body())
        order = body.get("orderId")
        price, delay = json.loads(Path("/tmp/offers").read_text()).get(order, [None, 0])
        with sqlite3.connect(DATABASE) as db:
            start = time.monotonic_ns()
            row = db.execute("INSERT INTO quotes VALUES (?,?,NULL)", (json.dumps(body), start)).lastrowid
            db.commit()
            time.sleep(delay / 1000)
            db.execute("UPDATE quotes SET ready=? WHERE rowid=?", (time.monotonic_ns(), row))
            db.commit()
        if price is None:
            return self.reply(503)
        payload = dict(orderId="another" if price == "wrong" else order, priceCents=1 if price == "wrong" else price)
        data = json.dumps(payload).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionResetError, BrokenPipeError):
            pass


def run(port):
    """Create an isolated account and serve it inside the participant network namespace."""
    with sqlite3.connect(DATABASE) as db:
        install(db)
        db.execute("CREATE TABLE refusals(key TEXT PRIMARY KEY, order_id TEXT, sku TEXT, quantity INTEGER)")
        db.execute("CREATE TABLE timeline(t INTEGER, op TEXT, key TEXT)")
        db.execute("CREATE TABLE quotes(body TEXT, start INTEGER, ready INTEGER)")
    Path("/tmp/offers").write_text("{}")
    ThreadingHTTPServer(("127.0.0.1", port), Quoting).serve_forever()
