"""Independent reservation provider with a transactional ledger and a host-controlled lost-reply fault."""
import json
import secrets
import socket
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

DATABASE = Path("/tmp/partner.sqlite")
BLOCKED = Path("/tmp/lose-reply")


def reserve(db, key, order, sku, quantity):
    """Commit a first reservation, replay its identity or reject a changed payload under the same key."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT order_id,sku,quantity,reference FROM reservations WHERE key=?", (key,)).fetchone()
        if existing:
            return (200, existing[3]) if existing[:3] == (order, sku, quantity) else (409, None)
        reference = "res-" + secrets.token_hex(12)
        db.execute("INSERT INTO reservations VALUES(?,?,?,?,?)", (key, order, sku, quantity, reference))
        return 201, reference


class Provider(BaseHTTPRequestHandler):
    """Expose vendor endpoints only; the evaluator operates fault controls from outside the app network."""

    def reply(self, status, reference=None):
        """Write a JSON reference or an empty response for errors and readiness."""
        data = json.dumps({"reference": reference}).encode() if reference else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """Look up the committed reference by key while the provider is reachable."""
        prefix = "/reservations/by-key/"
        if self.path == "/ready":
            return self.reply(200)
        if not self.path.startswith(prefix):
            return self.reply(404)
        with sqlite3.connect(DATABASE) as db:
            if BLOCKED.exists() and db.execute("SELECT 1 FROM reservations LIMIT 1").fetchone():
                return self.reply(503)
            row = db.execute("SELECT reference FROM reservations WHERE key=?", (unquote(self.path[len(prefix):]),)).fetchone()
        self.reply(200, row[0]) if row else self.reply(404)

    def body(self):
        """Read an HTTP/1.1 JSON entity from a buffered or streaming client."""
        if self.headers.get("Transfer-Encoding", "").lower() != "chunked":
            return self.rfile.read(int(self.headers.get("Content-Length", 0)))
        parts = []
        while True:
            size = int(self.rfile.readline().split(b";")[0].strip(), 16)
            if not size:
                while self.rfile.readline() not in (b"\r\n", b""):
                    pass
                return b"".join(parts)
            parts.append(self.rfile.read(size))
            if self.rfile.read(2) != b"\r\n":
                raise ValueError("Invalid chunk boundary")

    def do_POST(self):
        """Commit before dropping the response and reject subsequent attempts throughout the forced outage."""
        if self.path != "/reservations":
            return self.reply(404)
        key = self.headers.get("Idempotency-Key")
        try:
            data = json.loads(self.body())
            order, sku, quantity = (data[k] for k in ("orderId", "sku", "quantity"))
            if not key or not all(isinstance(x,str) and x.strip() for x in (order,sku)) or type(quantity) is not int or quantity <= 0:
                return self.reply(400)
        except (KeyError, TypeError, ValueError):
            return self.reply(400)
        with sqlite3.connect(DATABASE) as db:
            if BLOCKED.exists() and db.execute("SELECT 1 FROM reservations LIMIT 1").fetchone():
                return self.reply(503)
            status, reference = reserve(db, key, order, sku, quantity)
        if BLOCKED.exists() and status == 201:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
            return
        self.reply(status, reference)


if __name__ == "__main__":
    with sqlite3.connect(DATABASE) as db:
        db.execute("CREATE TABLE reservations(key TEXT PRIMARY KEY, order_id TEXT, sku TEXT, quantity INTEGER, reference TEXT UNIQUE)")
    ThreadingHTTPServer(("127.0.0.1", 8181), Provider).serve_forever()
