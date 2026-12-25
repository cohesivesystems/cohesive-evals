"""Extend the private stock ledger with irrevocable key refusals and timestamped attempts."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sqlite3
import threading
import time
from urllib.parse import unquote

from provider import DATABASE, Provider, loss_threshold, reserve
from release_provider import Partner, install

MODE = Path("/tmp/response-mode")
LOCK = threading.Lock()


class Account(Partner):
    """Serialize the new refusal path with the inherited provider commit and replay paths."""

    def do_GET(self):
        """A miss is distinct from an explicit, retained refusal."""
        prefix = "/reservations/by-key/"
        if not self.path.startswith(prefix):
            return super().do_GET()
        self.decide(unquote(self.path[len(prefix):]), None)

    def do_POST(self):
        """Validate the original provider payload before creating an outcome."""
        if self.path != "/reservations":
            return super().do_POST()
        key = self.headers.get("Idempotency-Key")
        try:
            body = json.loads(self.body())
            order, sku, quantity = (body[k] for k in ("orderId", "sku", "quantity"))
            if not key or not all(isinstance(v, str) and v.strip() for v in (order, sku)):
                return self.reply(400)
            if type(quantity) is not int or quantity <= 0:
                return self.reply(400)
        except (TypeError, ValueError, KeyError):
            return self.reply(400)
        self.decide(key, (order, sku, quantity))

    def decide(self, key, intent):
        """Never manufacture a refusal for an accepted key. A bad proof does not settle anything."""
        with LOCK, sqlite3.connect(DATABASE) as db:
            mode = MODE.read_text() if MODE.exists() else "normal"
            db.execute("INSERT INTO attempts VALUES (?,?)", (self.command, key))
            db.execute("INSERT INTO timeline VALUES (?,?,?)", (time.monotonic_ns(), self.command, key))
            db.commit()
            if mode == "offline":
                return self.reply(503)
            prior = db.execute("SELECT order_id, sku, quantity FROM refusals WHERE key=?", (key,)).fetchone()
            if prior and intent and prior != intent:
                return self.reply(409)
            if prior:
                return self.proof(db, key)
            if not intent:
                return Provider.do_GET(self)
            if mode in ("bad-key", "bad-code"):
                return self.proof(db, key, mode)
            if mode in ("refuse", "lose-refusal") and not db.execute(
                    "SELECT 1 FROM reservations WHERE key=?", (key,)).fetchone():
                db.execute("INSERT INTO refusals VALUES (?,?,?,?)", (key, *intent))
                db.commit()
                if mode == "lose-refusal":
                    MODE.write_text("offline")
                    return self.drop()
                return self.proof(db, key)
            threshold = loss_threshold()
            status, reference = reserve(db, key, *intent, threshold=threshold)
            if status == 201 and threshold is not None:
                return self.drop()
            self.reply(status, reference)

    def proof(self, db, key, mode="normal"):
        """Record when a valid refusal first became observable, distinct from private commitment."""
        if mode == "normal":
            db.execute("INSERT INTO timeline VALUES (?,?,?)", (time.monotonic_ns(), "proof", key))
            db.commit()
        data = json.dumps(dict(key="wrong" if mode == "bad-key" else key,
                               code="Unknown" if mode == "bad-code" else "NotAccepted")).encode()
        self.send_response(422)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def drop(self):
        """Simulate an ambiguous committed outcome without transmitting an HTTP response."""
        self.connection.shutdown(socket.SHUT_RDWR)
        self.close_connection = True




def run(port):
    """Start one account with separate durable positive and negative results."""
    with sqlite3.connect(DATABASE) as db:
        install(db)
        db.execute("CREATE TABLE refusals(key TEXT PRIMARY KEY, order_id TEXT, sku TEXT, quantity INTEGER)")
        db.execute("CREATE TABLE timeline(t INTEGER, op TEXT, key TEXT)")
    ThreadingHTTPServer(("127.0.0.1", port), Account).serve_forever()


if __name__ == "__main__":
    run(8181)
