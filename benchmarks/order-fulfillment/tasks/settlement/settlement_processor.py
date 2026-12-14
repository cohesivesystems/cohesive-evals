"""Extend the authorization fixture with keyed full captures and compensating refunds."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import socket
import sqlite3
from urllib.parse import unquote

from processor import DB, SCHEMA, Processor

MOVES = """CREATE TABLE movements(
    operation TEXT, key TEXT, source TEXT NOT NULL, reference TEXT UNIQUE NOT NULL,
    PRIMARY KEY(operation,key));
    CREATE TABLE attempts(method TEXT NOT NULL, operation TEXT NOT NULL);
    CREATE TABLE interruptions(operation TEXT PRIMARY KEY);"""
SOURCES = {"captures": "authorizationReference", "refunds": "captureReference"}
ARM = Path("/tmp/interrupt")


def record_attempt(db, method, operation):
    """Count every settlement request at ingress, even malformed, blocked or deduplicated attempts."""
    with db:
        db.execute("INSERT INTO attempts VALUES(?,?)", (method, operation))


def interrupted(db, armed):
    """A committed lost reply blocks both routes until the grader moves to the next fault."""
    return armed and db.execute("SELECT 1 FROM interruptions WHERE operation=?", (armed,)).fetchone()


def transfer(db, operation, key, source, armed=None):
    """Commit once per key, deliberately allowing a second key to duplicate an effect."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        if interrupted(db, armed):
            return 503, None, False
        prior = db.execute("SELECT source,reference FROM movements WHERE operation=? AND key=?",
                           (operation, key)).fetchone()
        if prior:
            if prior[0] != source:
                return 409, None, False
            return 200, prior[1], False
        if operation == "captures":
            exists = db.execute("SELECT 1 FROM authorizations WHERE reference=? AND declined=0", (source,))
        else:
            exists = db.execute("SELECT 1 FROM movements WHERE operation='captures' AND reference=?", (source,))
        if not exists.fetchone():
            return 404, None, False
        reference = secrets.token_hex(16)
        db.execute("INSERT INTO movements VALUES(?,?,?,?)", (operation, key, source, reference))
        if armed == operation:
            db.execute("INSERT INTO interruptions VALUES(?)", (operation,))
        return 201, reference, armed == operation


def fault_target():
    """Read a test-only switch from the processor's private filesystem."""
    return ARM.read_text() if ARM.exists() else None


class SettlementProcessor(Processor):
    """Preserve authorization routes and expose only the two published settlement operations."""

    def do_GET(self):
        """Reconcile by operation and key, including during a controlled outage."""
        for operation in SOURCES:
            prefix = f"/{operation}/by-key/"
            if self.path.startswith(prefix):
                with sqlite3.connect(DB) as db:
                    record_attempt(db, "GET", operation)
                    if interrupted(db, fault_target()):
                        return self.reply(503)
                    row = db.execute("SELECT reference FROM movements WHERE operation=? AND key=?",
                                     (operation, unquote(self.path[len(prefix):]))).fetchone()
                return self.reply(200, row[0]) if row else self.reply(404)
        return super().do_GET()

    def do_POST(self):
        """Accept one source receipt and a stable key, optionally losing the first committed reply."""
        operation = self.path[1:]
        if operation not in SOURCES:
            return super().do_POST()
        with sqlite3.connect(DB) as db:
            record_attempt(db, "POST", operation)
        key = self.headers.get("Idempotency-Key")
        try:
            source = json.loads(self.body())[SOURCES[operation]]
            if not key or not key.strip() or not isinstance(source, str) or not source:
                return self.reply(400)
        except (ValueError, KeyError, TypeError):
            return self.reply(400)
        with sqlite3.connect(DB) as db:
            status, reference, drop = transfer(db, operation, key, source, fault_target())
        if drop:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
        else:
            self.reply(status, reference)


if __name__ == "__main__":
    with sqlite3.connect(DB) as database:
        database.executescript(SCHEMA + MOVES)
    ThreadingHTTPServer(("127.0.0.1", 8282), SettlementProcessor).serve_forever()
