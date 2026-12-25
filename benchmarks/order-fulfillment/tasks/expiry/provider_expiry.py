"""Partner's replacement API with a private ledger and externally controlled expiry and outage."""
import json
from pathlib import Path
import secrets
import socket
import sqlite3
from http.server import ThreadingHTTPServer

from provider import DATABASE, Provider

LOST = Path("/tmp/lose-replacement")
SCHEMA = """
CREATE TABLE reservations(key TEXT PRIMARY KEY,order_id TEXT,sku TEXT,quantity INTEGER,reference TEXT UNIQUE);
CREATE TABLE expiries(reference TEXT PRIMARY KEY,available INTEGER NOT NULL);
CREATE TABLE replacements(key TEXT PRIMARY KEY,expired TEXT UNIQUE NOT NULL,replacement TEXT,status INTEGER NOT NULL);
"""


def replace(db, key, reference):
    """Recover the committed outcome or atomically reserve the same units under a fresh reference."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        seen = db.execute("SELECT expired,replacement,status FROM replacements WHERE key=?", (key,)).fetchone()
        if seen:
            previous, replacement, status = seen
            if previous != reference:
                return 409, None
            return (200 if status == 201 else status), replacement
        row = db.execute("SELECT r.order_id,r.sku,r.quantity,e.available FROM reservations r "
                         "JOIN expiries e USING(reference) WHERE r.reference=?", (reference,)).fetchone()
        if not row or db.execute("SELECT 1 FROM replacements WHERE expired=?", (reference,)).fetchone():
            return 409, None
        order, sku, quantity, available = row
        replacement = "res-" + secrets.token_hex(12) if available else None
        status = 201 if available else 422
        if available:
            db.execute("INSERT INTO reservations VALUES(?,?,?,?,?)", ("replacement/" + key, order, sku, quantity, replacement))
        db.execute("INSERT INTO replacements VALUES(?,?,?,?)", (key, reference, replacement, status))
        return status, replacement


class RecoveryPartner(Provider):
    """Serve the original reservation contract and independently observable replacement decisions."""

    def do_POST(self):
        """Drop the first committed replacement reply under the fault, then return 503 until recovery."""
        # Opt-in controller instrumentation. Record attempts separately from deduplicated outcomes.
        if Path("/tmp/observe").exists():
            with sqlite3.connect(DATABASE) as db:
                db.execute("INSERT INTO attempts VALUES(?,?,?)", (self.path, self.headers.get("Idempotency-Key"),
                                                                  "Authorization" in self.headers))
            if Path("/tmp/unavailable").exists():
                return self.reply(503)
        if self.path != "/replacements":
            return super().do_POST()
        key = self.headers.get("Idempotency-Key")
        try:
            reference = json.loads(self.body())["reference"]
            if not key or not isinstance(reference, str) or not reference.strip():
                return self.reply(400)
        except (KeyError, ValueError, TypeError):
            return self.reply(400)
        with sqlite3.connect(DATABASE) as db:
            if LOST.exists() and db.execute("SELECT 1 FROM replacements LIMIT 1").fetchone():
                return self.reply(503)
            status, receipt = replace(db, key, reference)
        if LOST.exists() and status == 201:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
            return
        self.reply(status, receipt)


if __name__ == "__main__":
    with sqlite3.connect(DATABASE) as db:
        db.executescript(SCHEMA)
    ThreadingHTTPServer(("127.0.0.1", 8181), RecoveryPartner).serve_forever()
