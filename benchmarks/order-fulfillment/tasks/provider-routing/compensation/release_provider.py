"""An independent release ledger sharing an account with the unchanged reservation API."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import socket
import sqlite3
from urllib.parse import unquote

from observed_provider import ObservedProvider
from provider import DATABASE

LOSS = Path("/tmp/lose-release")
OFFLINE = Path("/tmp/block-release")


def install(db):
    """Keep original commitments immutable and record attempts separately from receipts."""
    db.executescript("""
        CREATE TABLE reservations(key TEXT PRIMARY KEY, order_id TEXT, sku TEXT, quantity INTEGER, reference TEXT UNIQUE);
        CREATE TABLE attempts(method TEXT, key TEXT);
        CREATE TABLE releases(key TEXT PRIMARY KEY, order_id TEXT, original TEXT UNIQUE, receipt TEXT UNIQUE);
        CREATE TABLE release_calls(method TEXT, key TEXT, order_id TEXT, original TEXT, status INTEGER);
    """)


def release(db, key, order, original):
    """Under the caller's lock, validate ownership before deduplicating or committing."""
    row = db.execute("SELECT order_id,reference FROM reservations WHERE key=?", (key,)).fetchone()
    if row != (order, original):
        return 409, None
    prior = db.execute("SELECT receipt FROM releases WHERE key=?", (key,)).fetchone()
    if prior:
        return 200, prior[0]
    receipt = "rel-" + secrets.token_hex(12)
    db.execute("INSERT INTO releases VALUES(?,?,?,?)", (key, order, original, receipt))
    return 201, receipt


class Partner(ObservedProvider):
    """Fail after the release commits and block reconciliation until the grader restores it."""

    def do_GET(self):
        """Route release lookups without mixing operation namespaces."""
        prefix = "/releases/by-key/"
        if self.path.startswith(prefix):
            return self.handle_release(unquote(self.path[len(prefix):]))
        return super().do_GET()

    def do_POST(self):
        """Require a matching order and original provider reference for each release."""
        if self.path != "/releases":
            return super().do_POST()
        try:
            body = json.loads(self.body())
            order, original = body["orderId"], body["reservationReference"]
            if not all(isinstance(item, str) and item for item in (order, original)):
                return self.reply(400)
        except (KeyError, ValueError, TypeError):
            return self.reply(400)
        return self.handle_release(self.headers.get("Idempotency-Key"), order, original)

    def handle_release(self, key, order=None, original=None):
        """Serialize the fault with the write so concurrent lookups cannot reveal a lost receipt."""
        with sqlite3.connect(DATABASE) as db:
            db.execute("BEGIN IMMEDIATE")
            lose = LOSS.exists()
            if OFFLINE.exists() or (lose and db.execute("SELECT 1 FROM releases LIMIT 1").fetchone()):
                status, receipt = 503, None
            elif self.command == "GET":
                row = db.execute("SELECT receipt FROM releases WHERE key=?", (key,)).fetchone()
                status, receipt = (200, row[0]) if row else (404, None)
            else:
                status, receipt = release(db, key, order, original)
            db.execute("INSERT INTO release_calls VALUES(?,?,?,?,?)", (self.command, key, order, original, status))
        if lose and status == 201:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
            return
        self.reply(status, receipt)


def run(port):
    """Start one isolated account on the private loopback."""
    with sqlite3.connect(DATABASE) as db:
        install(db)
    ThreadingHTTPServer(("127.0.0.1", port), Partner).serve_forever()


if __name__ == "__main__":
    run(8181)
