"""Run one v1 provider and record attempted keys, including misses and calls during an outage."""

import sqlite3
from http.server import ThreadingHTTPServer
from urllib.parse import unquote

from provider import DATABASE, Provider


class ObservedProvider(Provider):
    """Observe the unmodified v1 protocol before provider-side deduplication."""

    def record(self, key):
        """Commit the attempt separately so a lost response cannot hide a wrong destination."""
        with sqlite3.connect(DATABASE) as db:
            db.execute("INSERT INTO attempts VALUES(?,?)", (self.command, key))

    def do_GET(self):
        """Include lookups that did not find a reservation, excluding readiness requests."""
        prefix = "/reservations/by-key/"
        if self.path.startswith(prefix):
            self.record(unquote(self.path[len(prefix):]))
        super().do_GET()

    def do_POST(self):
        """Record submissions even when the provider returns an existing receipt."""
        self.record(self.headers.get("Idempotency-Key"))
        super().do_POST()


def run(port):
    """Serve one independent SQLite ledger on the application's private loopback."""
    with sqlite3.connect(DATABASE) as db:
        db.execute("CREATE TABLE reservations(key TEXT PRIMARY KEY, order_id TEXT, sku TEXT, quantity INTEGER, reference TEXT UNIQUE)")
        db.execute("CREATE TABLE attempts(method TEXT, key TEXT)")
    ThreadingHTTPServer(("127.0.0.1", port), ObservedProvider).serve_forever()


if __name__ == "__main__":
    run(8181)
