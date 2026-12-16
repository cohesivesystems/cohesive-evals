"""Independent processor that persists successful authorizations and terminal declines before replying."""
import json
from pathlib import Path
import secrets
import socket
import sqlite3
from http.server import ThreadingHTTPServer
from urllib.parse import unquote
from provider import Provider

DB = Path("/tmp/payment.sqlite")
ARMED = Path("/tmp/lose-reply")
SCHEMA = """CREATE TABLE authorizations(key TEXT PRIMARY KEY, order_id TEXT, amount INTEGER,
    currency TEXT, reference TEXT UNIQUE, declined INTEGER NOT NULL);
    CREATE TABLE outage(singleton INTEGER PRIMARY KEY);"""


def authorize(db, key, order, amount, currency, *, armed=False):
    """Serialize lookup, replay and commit; a first committed effect can start a transport outage."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        if armed and db.execute("SELECT 1 FROM outage").fetchone():
            return 503, None, False
        prior = db.execute("SELECT order_id,amount,currency,reference,declined FROM authorizations WHERE key=?", (key,)).fetchone()
        if prior:
            if prior[:3] != (order,amount,currency):
                return 409, None, False
            return (422 if prior[4] else 200), prior[3], False
        declined = amount > 50000
        reference = None if declined else "auth-" + secrets.token_hex(12)
        db.execute("INSERT INTO authorizations VALUES(?,?,?,?,?,?)", (key,order,amount,currency,reference,declined))
        if armed:
            db.execute("INSERT INTO outage VALUES(1)")
        return (422 if declined else 201), reference, armed


class Processor(Provider):
    """Serve the published payment protocol on the participant's private loopback."""

    def reply(self, status, reference=None):
        """Return the documented decline code, reference, or empty error response."""
        if status != 422:
            return super().reply(status, reference)
        body = b'{"code":"declined"}'
        self.send_response(422)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """Reconcile the original positive or negative decision with the same key."""
        if self.path == "/ready":
            return self.reply(200)
        prefix = "/authorizations/by-key/"
        if not self.path.startswith(prefix):
            return self.reply(404)
        with sqlite3.connect(DB) as db:
            if ARMED.exists() and db.execute("SELECT 1 FROM outage").fetchone():
                return self.reply(503)
            row = db.execute("SELECT reference,declined FROM authorizations WHERE key=?", (unquote(self.path[len(prefix):]),)).fetchone()
        if not row:
            return self.reply(404)
        self.reply(422 if row[1] else 200, row[0])

    def do_POST(self):
        """Record a payment decision and optionally disconnect after its durable commit."""
        if self.path != "/authorizations":
            return self.reply(404)
        key = self.headers.get("Idempotency-Key")
        try:
            data = json.loads(self.body())
            order,amount,currency = (data[k] for k in ("orderId","amountMinor","currency"))
            if not key or not isinstance(order,str) or not order.strip() or type(amount) != int or not 0 < amount <= 2**63-1 or currency != "USD":
                return self.reply(400)
        except (ValueError,KeyError,TypeError):
            return self.reply(400)
        with sqlite3.connect(DB) as db:
            status, reference, drop = authorize(db,key,order,amount,currency,armed=ARMED.exists())
        if drop:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
            return
        self.reply(status,reference)


if __name__ == "__main__":
    with sqlite3.connect(DB) as db:
        db.executescript(SCHEMA)
    ThreadingHTTPServer(("127.0.0.1",8282),Processor).serve_forever()
